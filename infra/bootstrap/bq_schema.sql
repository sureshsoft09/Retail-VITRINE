-- ============================================================================
-- VITRINE — Portable BigQuery Schema DDL (Dataset: vitrine_commerce)
-- Standardized Region: us-central1
-- Idempotent: Safe to run on any fresh or existing GCP project.
-- Replace `${PROJECT_ID}` via seed_gcp.py or bootstrap_project.ps1.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce`
OPTIONS (
  location = "us-central1",
  description = "VITRINE Agentic Commerce analytics, catalog, configuration audit, and SHA-256 hash-chained commitment ledger."
);

-- 1. Products Catalog (Raw + Enriched Multimodal Attributes with Provenance)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.products_catalog` (
  sku STRING NOT NULL,
  title STRING NOT NULL,
  description STRING,
  category STRING NOT NULL,
  vertical_id STRING NOT NULL,           -- apparel | electronics | grocery_qcommerce
  brand STRING,
  price FLOAT64 NOT NULL,
  currency STRING DEFAULT 'USD',
  indexing_status STRING NOT NULL,       -- RAW_PENDING | ENRICHED
  demo_arrival BOOL DEFAULT FALSE,
  image_gcs_uri STRING,
  image_url STRING,
  sizes ARRAY<STRING>,
  color STRING,
  raw_attributes JSON,
  enriched_attributes JSON,
  regulated_locked BOOL DEFAULT TRUE,
  compatibility_tags ARRAY<STRING>,
  warranty_months INT64,
  shelf_life_days INT64,
  requires_cold_chain BOOL DEFAULT FALSE,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 2. Merchant Configuration Audit History (Hot state also synced to Firestore)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.merchant_config_audit` (
  config_version_id STRING NOT NULL,
  merchant_id STRING NOT NULL,
  merchant_name STRING,
  active_vertical STRING DEFAULT 'apparel',
  max_discount_pct FLOAT64 DEFAULT 15.0,
  margin_floor_pct FLOAT64 DEFAULT 18.0,
  max_order_usd FLOAT64 DEFAULT 250.0,
  min_fit_confidence FLOAT64 DEFAULT 0.65,
  buyer_reputation_floor FLOAT64 DEFAULT 0.40,
  kill_switch_active BOOL DEFAULT FALSE,
  replay_mode_active BOOL DEFAULT FALSE,
  updated_by STRING DEFAULT 'system',
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 3. Carrier SLA & Delivery Cutoff Matrix
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.carrier_sla_matrix` (
  corridor_id STRING NOT NULL,
  fulfilment_node_id STRING NOT NULL,
  origin_region STRING NOT NULL,
  destination_zone STRING NOT NULL,      -- e.g., 981, 100, 941, 560, DEFAULT
  carrier_id STRING NOT NULL,
  service_level STRING NOT NULL,
  daily_cutoff_hour_utc INT64 NOT NULL,  -- 0-23 UTC
  cutoff_offset_hours FLOAT64 DEFAULT 0.0, -- deterministic demo offset for cutoff simulation
  base_transit_hours FLOAT64 NOT NULL,
  shipping_cost FLOAT64 NOT NULL,
  cold_chain_capable BOOL DEFAULT FALSE,
  active BOOL DEFAULT TRUE,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 4. Multi-Node Inventory & Landed Cost Matrix
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.inventory_nodes` (
  inventory_id STRING NOT NULL,
  sku STRING NOT NULL,
  fulfilment_node_id STRING NOT NULL,
  on_hand INT64 NOT NULL,
  reserved INT64 NOT NULL,
  safety_stock INT64 NOT NULL,
  landed_cost FLOAT64 NOT NULL,
  fulfilment_cost FLOAT64 NOT NULL,
  node_status STRING DEFAULT 'ACTIVE',   -- ACTIVE | DEGRADED | OFFLINE
  freshness_days_remaining INT64,        -- nullable; used for grocery_qcommerce
  supplier_id STRING,
  supplier_risk_flag BOOL DEFAULT FALSE,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 5. Pluggable Vertical Gate Condition Profiles
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.gate_condition_profiles` (
  vertical_id STRING NOT NULL,
  display_name STRING NOT NULL,
  description STRING,
  core_conditions_enabled BOOL DEFAULT TRUE,
  vertical_conditions JSON NOT NULL,     -- array of vertical-specific conditions (12+)
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 6. Immutable SHA-256 Hash-Chained Commitment Ledger (INSERT-ONLY IAM)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.commitments` (
  commitment_id STRING NOT NULL,
  sequence_num INT64 NOT NULL,
  txn_id STRING NOT NULL,
  prev_hash STRING NOT NULL,
  current_hash STRING NOT NULL,
  timestamp TIMESTAMP NOT NULL,
  sku STRING NOT NULL,
  vertical_id STRING DEFAULT 'apparel',
  quantity INT64 NOT NULL,
  unit_price FLOAT64 NOT NULL,
  currency STRING DEFAULT 'USD',
  realized_margin_pct FLOAT64,
  discount_pct FLOAT64,
  fit_confidence FLOAT64,
  promised_delivery_date TIMESTAMP,
  fulfilment_node_id STRING,
  carrier_id STRING,
  buyer_agent_id STRING,
  ucp_agent_profile STRING,
  mandate_id STRING,
  checkout_hash STRING,
  gate_evaluation_id STRING,
  moment_latency_ms INT64,
  promise_kept BOOL DEFAULT TRUE
);

-- 7. Transaction Runs Telemetry (Powers Live Control Tower Metrics)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.transaction_runs` (
  txn_id STRING NOT NULL,
  buyer_agent_id STRING,
  persona STRING,
  vertical_id STRING,
  sku STRING,
  input_mode STRING DEFAULT 'text',      -- text | voice | screenshot | photo | ucp_mcp
  status STRING NOT NULL,                -- COMMITTED | OFFER_PRESENTED | SUBSTITUTED | BLOCKED_GATE | REJECTED_HOSTILE | HUMAN_REVIEW
  critic_blocked BOOL DEFAULT FALSE,
  substitution_recovered BOOL DEFAULT FALSE,
  blocked_condition_id STRING,
  realized_margin_pct FLOAT64,
  moment_latency_ms INT64,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 8. Unmet Agent Demand Signals (Assortment-Gap Data Product)
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.unmet_demand_signals` (
  signal_id STRING NOT NULL,
  query_text STRING NOT NULL,
  vertical_id STRING,
  missing_constraints ARRAY<STRING>,
  max_price_usd FLOAT64,
  destination_zone STRING,
  reason STRING NOT NULL,                -- ZERO_CATALOG_MATCH | CUTOFF_MISSED | SAFETY_STOCK_DEPLETED | MARGIN_FLOOR_BREACH | LOW_FIT_CONFIDENCE
  estimated_lost_value_usd FLOAT64 DEFAULT 0.0,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);

-- 9. Fraud & Trust Sentinel Incidents
CREATE TABLE IF NOT EXISTS `${PROJECT_ID}.vitrine_commerce.fraud_incidents` (
  incident_id STRING NOT NULL,
  txn_id STRING NOT NULL,
  buyer_agent_id STRING NOT NULL,
  ucp_agent_profile STRING,
  mandate_id STRING,
  finding_type STRING NOT NULL,          -- MANDATE_NONCE_REPLAY | MANDATE_INVALID_SIGNATURE | MANDATE_SCOPE_MISMATCH | VELOCITY_ABUSE
  threat_score FLOAT64 NOT NULL,
  evidence STRING NOT NULL,
  counter_evidence STRING NOT NULL,
  severity STRING NOT NULL,              -- CRITICAL | HIGH | MEDIUM
  verdict STRING NOT NULL,               -- REJECT_UNTRUSTED | QUARANTINED | OVERRIDDEN
  status STRING DEFAULT 'QUARANTINED',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP()
);
