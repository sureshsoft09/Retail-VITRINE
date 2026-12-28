"""VITRINE Portable GCP Seeder (BigQuery + Firestore + GCS).

Idempotently creates BigQuery schema (vitrine_commerce) and seeds Firestore
collections + BigQuery mirror tables from Src/infra/bootstrap/seed_data/*.json.

Usage:
    python seed_gcp.py --project gcp-aibuildercup-project --region us-central1
    python seed_gcp.py --project my-new-project --reset
"""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

BOOTSTRAP_DIR = Path(__file__).resolve().parent
SEED_DIR = BOOTSTRAP_DIR / "seed_data"
SCHEMA_SQL_PATH = BOOTSTRAP_DIR / "bq_schema.sql"


def load_json(filename: str) -> Any:
    with open(SEED_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)


def apply_bigquery_ddl(project_id: str, region: str) -> None:
    from google.cloud import bigquery

    client = bigquery.Client(project=project_id, location=region)
    sql_template = SCHEMA_SQL_PATH.read_text(encoding="utf-8")
    sql = sql_template.replace("${PROJECT_ID}", project_id)

    # Strip full-line and inline SQL `--` comments before splitting on `;`
    cleaned_lines: List[str] = []
    for line in sql.splitlines():
        if "--" in line:
            line = line.split("--", 1)[0]
        if line.strip():
            cleaned_lines.append(line)
    cleaned_sql = "\n".join(cleaned_lines)

    statements = [s.strip() for s in cleaned_sql.split(";") if s.strip()]
    for idx, stmt in enumerate(statements, start=1):
        print(f"[BigQuery DDL {idx}/{len(statements)}] Executing statement...")
        client.query(stmt).result()
    print(f"[BigQuery] Schema `vitrine_commerce` ready in project `{project_id}` ({region}).")


def _rewrite_gcs_project(obj: Any, project_id: str) -> Any:
    """Rewrites template bucket prefixes to the target GCP project ID."""
    if isinstance(obj, str):
        return obj.replace("gcp-aibuildercup-project-retail-", f"{project_id}-retail-")
    if isinstance(obj, list):
        return [_rewrite_gcs_project(item, project_id) for item in obj]
    if isinstance(obj, dict):
        return {k: _rewrite_gcs_project(v, project_id) for k, v in obj.items()}
    return obj


def seed_firestore(project_id: str, database: str = "(default)") -> None:
    from google.cloud import firestore

    db = firestore.Client(project=project_id, database=database)

    # 1. Merchant Config
    mc = load_json("merchant_config.json")
    db.collection("merchant_config").document(mc["merchant_id"]).set(mc)
    print("[Firestore] Seeded merchant_config/merchant_vitrine_default")

    # 2. Carrier SLA Matrix
    slas = load_json("carrier_sla_matrix.json")
    for row in slas:
        db.collection("carrier_sla_matrix").document(row["corridor_id"]).set(row)
    print(f"[Firestore] Seeded {len(slas)} carrier_sla_matrix corridors")

    # 3. Inventory Nodes
    inv_rows = load_json("inventory_nodes.json")
    for row in inv_rows:
        db.collection("inventory_nodes").document(row["inventory_id"]).set(row)
    print(f"[Firestore] Seeded {len(inv_rows)} inventory_nodes records")

    # 4. Gate Condition Profiles
    profiles = load_json("gate_condition_profiles.json")
    for prof in profiles:
        db.collection("gate_condition_profiles").document(prof["vertical_id"]).set(prof)
    print(f"[Firestore] Seeded {len(profiles)} vertical gate_condition_profiles")

    # 5. Multi-Category Products Catalog
    products = _rewrite_gcs_project(load_json("products_catalog.json"), project_id)
    for prod in products:
        db.collection("products_catalog").document(prod["sku"]).set(prod)
    print(f"[Firestore] Seeded {len(products)} multi-category products_catalog SKUs")

    # 6. Telemetry (transaction_runs, unmet_demand_signals, fraud_incidents, shopper_wardrobe)
    telem = load_json("sample_telemetry.json")
    for run in telem.get("transaction_runs", []):
        db.collection("transaction_runs").document(run["txn_id"]).set(run)
    for sig in telem.get("unmet_demand_signals", []):
        db.collection("unmet_demand_signals").document(sig["signal_id"]).set(sig)
    for inc in telem.get("fraud_incidents", []):
        db.collection("fraud_incidents").document(inc["incident_id"]).set(inc)
    for uid, wardrobe in telem.get("shopper_wardrobe", {}).items():
        db.collection("shopper_wardrobe").document(uid).set(wardrobe)
    print("[Firestore] Seeded transaction_runs, unmet_demand_signals, fraud_incidents, shopper_wardrobe")


def seed_bigquery_tables(project_id: str, region: str, reset: bool = False) -> None:
    from google.cloud import bigquery

    client = bigquery.Client(project=project_id, location=region)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def _load_table(table_name: str, rows: List[Dict[str, Any]]) -> None:
        table_id = f"{project_id}.vitrine_commerce.{table_name}"
        if not rows:
            return
        if reset:
            client.query(f"TRUNCATE TABLE `{table_id}`").result()
        else:
            existing = list(client.query(f"SELECT COUNT(1) AS cnt FROM `{table_id}`").result())
            if existing and existing[0]["cnt"] > 0:
                print(f"[BigQuery] Skipping {table_name} (already has {existing[0]['cnt']} rows; pass --reset to overwrite)")
                return
        job_config = bigquery.LoadJobConfig(
            source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
            write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        )
        load_job = client.load_table_from_json(rows, table_id, job_config=job_config)
        load_job.result()
        print(f"[BigQuery] Loaded {len(rows)} rows into {table_name}")

    # Merchant Config Audit
    mc = load_json("merchant_config.json")
    _load_table("merchant_config_audit", [{
        "config_version_id": "cfg-seed-001",
        "merchant_id": mc["merchant_id"],
        "merchant_name": mc["merchant_name"],
        "active_vertical": mc["active_vertical"],
        "max_discount_pct": mc["max_discount_pct"],
        "margin_floor_pct": mc["margin_floor_pct"],
        "max_order_usd": mc["max_order_usd"],
        "min_fit_confidence": mc["min_fit_confidence"],
        "buyer_reputation_floor": mc["buyer_reputation_floor"],
        "kill_switch_active": mc["kill_switch_active"],
        "replay_mode_active": mc["replay_mode_active"],
        "updated_by": "seed_gcp",
        "updated_at": now_iso,
    }])

    # Carrier SLAs
    slas = [{**r, "updated_at": now_iso} for r in load_json("carrier_sla_matrix.json")]
    _load_table("carrier_sla_matrix", slas)

    # Inventory Nodes
    inv = [{**r, "updated_at": now_iso} for r in load_json("inventory_nodes.json")]
    _load_table("inventory_nodes", inv)

    # Gate Condition Profiles
    profiles = []
    for p in load_json("gate_condition_profiles.json"):
        profiles.append({
            "vertical_id": p["vertical_id"],
            "display_name": p["display_name"],
            "description": p["description"],
            "core_conditions_enabled": p["core_conditions_enabled"],
            "vertical_conditions": p["vertical_conditions"],
            "updated_at": now_iso,
        })
    _load_table("gate_condition_profiles", profiles)

    # Products Catalog
    prods = []
    for p in _rewrite_gcs_project(load_json("products_catalog.json"), project_id):
        prods.append({
            "sku": p["sku"],
            "title": p["title"],
            "description": p.get("description", ""),
            "category": p["category"],
            "vertical_id": p["vertical_id"],
            "brand": p.get("brand", ""),
            "price": float(p["price"]),
            "currency": p.get("currency", "USD"),
            "indexing_status": p["indexing_status"],
            "demo_arrival": bool(p.get("demo_arrival", False)),
            "image_gcs_uri": p.get("image_gcs_uri", ""),
            "image_url": p.get("image_url", ""),
            "sizes": p.get("sizes", []),
            "color": p.get("color", ""),
            "raw_attributes": p.get("raw_attributes", {}),
            "enriched_attributes": p.get("enriched_attributes", {}),
            "regulated_locked": True,
            "compatibility_tags": p.get("compatibility_tags", []),
            "warranty_months": int(p.get("warranty_months") or 0),
            "shelf_life_days": p.get("shelf_life_days"),
            "requires_cold_chain": bool(p.get("requires_cold_chain", False)),
            "updated_at": now_iso,
        })
    _load_table("products_catalog", prods)

    # Telemetry tables
    telem = load_json("sample_telemetry.json")
    _load_table("transaction_runs", telem.get("transaction_runs", []))
    _load_table("unmet_demand_signals", telem.get("unmet_demand_signals", []))
    _load_table("fraud_incidents", telem.get("fraud_incidents", []))

    # Initial SHA-256 Hash-Chained Commitments (one per vertical: Apparel, Electronics, Grocery)
    import hashlib
    seed_commits_spec = [
        ("CMT-2026-000001", "txn-seed-001", "SKU-4830-SILK-SHIRT", "apparel", 1, 128.25, 33.4, 5.0, 0.94, "DC-NORTH", "FedEx-Express", "buyer-gemini-moment-01", "ap2-seed-001", 4210, "2026-12-17T10:15:00Z", "2026-12-18T16:00:00Z"),
        ("CMT-2026-000002", "txn-seed-002", "ELEC-1001", "electronics", 1, 84.55, 36.4, 5.0, 1.0, "DC-TECH-01", "UPS-NextDayAir", "buyer-shopper-mobile-02", "ap2-seed-002", 3480, "2026-12-17T11:40:00Z", "2026-12-18T14:00:00Z"),
        ("CMT-2026-000003", "txn-seed-003", "GROC-2004", "grocery_qcommerce", 1, 20.90, 31.8, 5.0, 1.0, "COLD-HUB-01", "FreshCold-2Hr", "buyer-recipe-agent-03", "ap2-seed-003", 3890, "2026-12-17T14:05:00Z", "2026-12-17T16:05:00Z"),
    ]
    commit_rows: List[Dict[str, Any]] = []
    prev_h = "0" * 64
    for seq, (cid, tid, sku, vid, qty, price, margin, disc, fit_c, node, carrier, buyer, mid, lat, ts, deliv) in enumerate(seed_commits_spec, start=1):
        curr_h = hashlib.sha256(f"{prev_h}{tid}{sku}{float(price)}{ts}".encode("utf-8")).hexdigest()
        commit_rows.append({
            "commitment_id": cid,
            "sequence_num": seq,
            "txn_id": tid,
            "prev_hash": prev_h,
            "current_hash": curr_h,
            "timestamp": ts,
            "sku": sku,
            "vertical_id": vid,
            "quantity": qty,
            "unit_price": float(price),
            "currency": "USD",
            "realized_margin_pct": margin,
            "discount_pct": disc,
            "fit_confidence": fit_c,
            "promised_delivery_date": deliv,
            "fulfilment_node_id": node,
            "carrier_id": carrier,
            "buyer_agent_id": buyer,
            "ucp_agent_profile": "https://vitrine-shopper.example/.well-known/ucp",
            "mandate_id": mid,
            "checkout_hash": curr_h[:32],
            "gate_evaluation_id": f"gate-seed-{seq:03d}",
            "moment_latency_ms": lat,
            "promise_kept": True,
        })
        prev_h = curr_h
    _load_table("commitments", commit_rows)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed VITRINE Firestore & BigQuery data into any GCP project.")
    parser.add_argument("--project", default=os.getenv("GCP_PROJECT_ID", "gcp-aibuildercup-project"))
    parser.add_argument("--region", default=os.getenv("GCP_REGION", "us-central1"))
    parser.add_argument("--firestore-db", default=os.getenv("FIRESTORE_DATABASE", "(default)"))
    parser.add_argument("--reset", action="store_true", help="Truncate and re-seed BigQuery tables.")
    parser.add_argument("--skip-bq", action="store_true")
    parser.add_argument("--skip-firestore", action="store_true")
    args = parser.parse_args()

    print(f"=== Seeding VITRINE into project `{args.project}` ({args.region}) ===")
    if not args.skip_bq:
        apply_bigquery_ddl(args.project, args.region)
        seed_bigquery_tables(args.project, args.region, reset=args.reset)
    if not args.skip_firestore:
        seed_firestore(args.project, database=args.firestore_db)
    print("=== VITRINE Seeding Complete ===")


if __name__ == "__main__":
    main()
