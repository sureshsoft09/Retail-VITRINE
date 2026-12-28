import React, { useEffect, useState } from "react";
import {
  Sliders,
  Power,
  AlertTriangle,
  Save,
  CheckCircle2,
  Layers,
  Truck,
  Package,
  RefreshCw,
} from "lucide-react";
import { api } from "../api";

export const GovernanceConsole: React.FC = () => {
  const [maxOrderUSD, setMaxOrderUSD] = useState(250);
  const [discountCapPct, setDiscountCapPct] = useState(15);
  const [marginFloorPct, setMarginFloorPct] = useState(18);
  const [minFitConfidence, setMinFitConfidence] = useState(0.65);
  const [activeVertical, setActiveVertical] = useState("apparel");
  const [killSwitchActive, setKillSwitchActive] = useState(false);

  const [gateProfiles, setGateProfiles] = useState<any[]>([]);
  const [carrierSlas, setCarrierSlas] = useState<any[]>([]);
  const [inventoryNodes, setInventoryNodes] = useState<any[]>([]);

  const [saving, setSaving] = useState(false);
  const [savedSuccess, setSavedSuccess] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadAll = async () => {
    setLoading(true);
    try {
      const [policy, profilesRes, slasRes, invRes] = await Promise.all([
        api.getAutonomyPolicy(),
        api.listGateProfiles(),
        api.listCarrierSlas(),
        api.listInventoryNodes(),
      ]);
      if (policy) {
        setMaxOrderUSD(Number(policy.max_order_usd ?? 250));
        setDiscountCapPct(Number(policy.max_discount_pct ?? 15));
        setMarginFloorPct(Number(policy.margin_floor_pct ?? 18));
        setMinFitConfidence(Number(policy.min_fit_confidence ?? 0.65));
        setActiveVertical(policy.active_vertical || "apparel");
        setKillSwitchActive(Boolean(policy.kill_switch_active));
      }
      setGateProfiles(profilesRes?.profiles || []);
      setCarrierSlas(slasRes?.corridors || []);
      setInventoryNodes(invRes?.inventory || []);
    } catch (err) {
      console.error("Failed to load Firestore governance tables:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const handleSavePolicy = async () => {
    setSaving(true);
    try {
      await api.updateAutonomyPolicy({
        max_order_usd: maxOrderUSD,
        max_discount_pct: discountCapPct,
        margin_floor_pct: marginFloorPct,
        min_fit_confidence: minFitConfidence,
        active_vertical: activeVertical,
      });
      setSavedSuccess(true);
      setTimeout(() => setSavedSuccess(false), 2500);
    } finally {
      setSaving(false);
    }
  };

  const handleToggleKillSwitch = async () => {
    const next = !killSwitchActive;
    setKillSwitchActive(next);
    try {
      await api.toggleKillSwitch(next);
    } catch (err) {
      console.error("Kill switch toggle failed:", err);
    }
  };

  const selectedProfile = gateProfiles.find((p) => p.vertical_id === activeVertical);

  return (
    <div className="space-y-6">
      {/* Top Banner: Live Firestore Merchant Config & Instant Kill Switch */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl flex flex-col md:flex-row items-start md:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <Sliders className="w-5 h-5 text-indigo-400" />
            <h2 className="text-xl font-bold text-white tracking-tight">
              Governance Guardrails & Vertical Gate Configurator
            </h2>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60">
              FIRESTORE + BIGQUERY SYNCED
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            Live commercial policy, Fit Assurance #12 threshold, pluggable vertical gate packs, and carrier SLA tables persisted in Firestore (&lt;50ms) and audited in BigQuery.
          </p>
        </div>

        <div className="flex items-center gap-2.5 shrink-0">
          <button
            onClick={loadAll}
            disabled={loading}
            className="px-3 py-2.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 font-mono text-xs font-bold flex items-center gap-1.5"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Sync
          </button>
          <button
            onClick={handleToggleKillSwitch}
            className={`flex items-center gap-2 px-4 py-2.5 rounded-lg font-mono text-xs font-bold transition-all border shadow-md ${
              killSwitchActive
                ? "bg-rose-600 text-white border-rose-500 shadow-rose-900/50 animate-pulse"
                : "bg-slate-800 text-rose-300 border-rose-900/60 hover:bg-rose-950/40 hover:border-rose-700"
            }`}
          >
            <Power className="w-4 h-4" />
            {killSwitchActive ? "KILL SWITCH: ENGAGED" : "KILL SWITCH: ARMED"}
          </button>
        </div>
      </div>

      {killSwitchActive && (
        <div className="bg-rose-950/80 border border-rose-600 p-4 rounded-xl flex items-center gap-3 text-rose-200 font-mono text-xs shadow-xl">
          <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0" />
          <span>
            GLOBAL KILL SWITCH ENGAGED (Firestore Active): All autonomous UCP checkouts and agent commitments are suspended immediately across Cloud Run instances.
          </span>
        </div>
      )}

      {/* Autonomy Dials + Pluggable Vertical Gate Pack */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-5">
          <h3 className="font-bold text-sm text-white pb-3 border-b border-slate-800">
            Live Merchant Policy Bounds (`merchant_config`)
          </h3>

          {/* Max Order Ceiling */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono text-xs">
              <span className="text-slate-300">Max Autonomous Order Ceiling</span>
              <span className="text-emerald-400 font-extrabold">${maxOrderUSD}.00 USD</span>
            </div>
            <input
              type="range"
              min="50"
              max="1000"
              step="25"
              value={maxOrderUSD}
              onChange={(e) => setMaxOrderUSD(Number(e.target.value))}
              className="w-full accent-emerald-500 cursor-pointer"
            />
          </div>

          {/* Discount Cap */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono text-xs">
              <span className="text-slate-300">Autonomous Discount Cap</span>
              <span className="text-amber-400 font-extrabold">{discountCapPct}%</span>
            </div>
            <input
              type="range"
              min="0"
              max="30"
              step="1"
              value={discountCapPct}
              onChange={(e) => setDiscountCapPct(Number(e.target.value))}
              className="w-full accent-amber-500 cursor-pointer"
            />
          </div>

          {/* Margin Floor */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono text-xs">
              <span className="text-slate-300">Minimum Net Profit Margin Floor</span>
              <span className="text-indigo-400 font-extrabold">{marginFloorPct}%</span>
            </div>
            <input
              type="range"
              min="5"
              max="45"
              step="1"
              value={marginFloorPct}
              onChange={(e) => setMarginFloorPct(Number(e.target.value))}
              className="w-full accent-indigo-500 cursor-pointer"
            />
          </div>

          {/* Fit Assurance #12 Threshold */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono text-xs">
              <span className="text-slate-300">Condition #12 Fit Assurance Threshold (Apparel)</span>
              <span className="text-purple-300 font-extrabold">{Math.round(minFitConfidence * 100)}%</span>
            </div>
            <input
              type="range"
              min="0.40"
              max="0.95"
              step="0.05"
              value={minFitConfidence}
              onChange={(e) => setMinFitConfidence(Number(e.target.value))}
              className="w-full accent-purple-500 cursor-pointer"
            />
            <span className="text-[11px] text-slate-400 block">
              Scores below 85% add dynamic return-risk pricing to the margin floor; below {Math.round(minFitConfidence * 100)}% blocks autonomous checkout.
            </span>
          </div>

          <div className="pt-2 flex items-center gap-3">
            <button
              onClick={handleSavePolicy}
              disabled={saving}
              className="px-4 py-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-mono text-xs font-bold flex items-center gap-2 shadow-lg"
            >
              <Save className="w-4 h-4" />
              {saving ? "Persisting..." : "Persist to Firestore + BigQuery"}
            </button>
            {savedSuccess && (
              <span className="text-xs font-mono text-emerald-400 flex items-center gap-1 font-bold">
                <CheckCircle2 className="w-4 h-4" /> Saved live!
              </span>
            )}
          </div>
        </div>

        {/* Configurable Vertical Gate Strategy (§6.4) */}
        <div className="lg:col-span-5 bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-4">
          <div className="flex items-center gap-2 pb-3 border-b border-slate-800">
            <Layers className="w-4 h-4 text-indigo-400" />
            <h3 className="font-bold text-sm text-white">Vertical Gate Adapter (`gate_condition_profiles`)</h3>
          </div>
          <p className="text-xs text-slate-400">
            Conditions 1–11 are universal commerce invariants; Conditions 12+ adapt VITRINE across verticals without forking the codebase.
          </p>

          <div className="flex gap-2 font-mono text-xs">
            {(["apparel", "electronics", "grocery_qcommerce"] as const).map((vid) => (
              <button
                key={vid}
                onClick={() => setActiveVertical(vid)}
                className={`flex-1 py-2 px-2 rounded-lg border font-bold capitalize transition-all ${
                  activeVertical === vid
                    ? "bg-indigo-600 text-white border-indigo-500"
                    : "bg-slate-950 text-slate-300 border-slate-800 hover:border-slate-600"
                }`}
              >
                {vid.replace("_qcommerce", "")}
              </button>
            ))}
          </div>

          {selectedProfile && (
            <div className="space-y-2.5">
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 text-xs text-slate-300">
                <strong className="text-white block mb-0.5">{selectedProfile.display_name}</strong>
                {selectedProfile.description}
              </div>
              {(selectedProfile.vertical_conditions || []).map((vc: any) => (
                <div key={vc.condition_id} className="p-3 rounded-xl bg-indigo-950/30 border border-indigo-800/50 font-mono text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-indigo-200">{vc.condition_id}</span>
                    <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60">
                      {vc.operator} {String(vc.threshold)}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300 font-sans">{vc.description}</p>
                  <span className="text-[10px] text-indigo-400 block">UCP Ext: {vc.ucp_extension}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Live Firestore + BigQuery Tables: Carrier SLA Matrix & Inventory Nodes */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl space-y-3">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <Truck className="w-4 h-4 text-sky-400" />
              Carrier SLA & Cutoff Matrix (`carrier_sla_matrix`)
            </h3>
            <span className="text-xs font-mono text-slate-400">{carrierSlas.length} corridors</span>
          </div>
          <div className="overflow-x-auto max-h-60 overflow-y-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-1.5 pr-2">Node</th>
                  <th className="py-1.5 pr-2">Zone</th>
                  <th className="py-1.5 pr-2">Carrier</th>
                  <th className="py-1.5 pr-2">Cutoff Δ</th>
                  <th className="py-1.5 pr-2">Transit</th>
                  <th className="py-1.5">Cold</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-200">
                {carrierSlas.map((s) => (
                  <tr key={s.corridor_id}>
                    <td className="py-1.5 pr-2 font-bold text-white">{s.fulfilment_node_id}</td>
                    <td className="py-1.5 pr-2">{s.destination_zone}</td>
                    <td className="py-1.5 pr-2 text-sky-300">{s.carrier_id}</td>
                    <td className={`py-1.5 pr-2 font-bold ${s.cutoff_offset_hours < 0 ? "text-rose-400" : "text-emerald-400"}`}>
                      {s.cutoff_offset_hours > 0 ? `+${s.cutoff_offset_hours}h` : `${s.cutoff_offset_hours}h`}
                    </td>
                    <td className="py-1.5 pr-2">{s.base_transit_hours}h</td>
                    <td className="py-1.5">{s.cold_chain_capable ? "❄️" : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl space-y-3">
          <div className="flex items-center justify-between border-b border-slate-800 pb-2.5">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <Package className="w-4 h-4 text-emerald-400" />
              Multi-Node Inventory & Landed Cost (`inventory_nodes`)
            </h3>
            <span className="text-xs font-mono text-slate-400">{inventoryNodes.length} rows</span>
          </div>
          <div className="overflow-x-auto max-h-60 overflow-y-auto">
            <table className="w-full text-left font-mono text-[11px]">
              <thead className="text-slate-400 border-b border-slate-800">
                <tr>
                  <th className="py-1.5 pr-2">SKU</th>
                  <th className="py-1.5 pr-2">Node</th>
                  <th className="py-1.5 pr-2">ATP</th>
                  <th className="py-1.5 pr-2">Landed</th>
                  <th className="py-1.5">Freshness</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70 text-slate-200">
                {inventoryNodes.slice(0, 14).map((r) => {
                  const atp = Math.max(0, Number(r.on_hand) - Number(r.reserved) - Number(r.safety_stock));
                  return (
                    <tr key={r.inventory_id}>
                      <td className="py-1.5 pr-2 font-bold text-white">{r.sku}</td>
                      <td className="py-1.5 pr-2 text-indigo-300">{r.fulfilment_node_id}</td>
                      <td className={`py-1.5 pr-2 font-bold ${atp === 0 ? "text-rose-400" : "text-emerald-400"}`}>
                        {atp} <span className="text-slate-500">({r.on_hand}/{r.safety_stock})</span>
                      </td>
                      <td className="py-1.5 pr-2">${Number(r.landed_cost).toFixed(2)}</td>
                      <td className="py-1.5">{r.freshness_days_remaining != null ? `${r.freshness_days_remaining}d` : "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
  );
};
