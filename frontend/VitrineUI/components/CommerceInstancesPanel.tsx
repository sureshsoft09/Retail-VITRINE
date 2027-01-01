import React, { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Clock,
  ExternalLink,
  Eye,
  Lock,
  MessageSquare,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Terminal,
  Truck,
  X,
  ArrowRight,
  Layers,
} from "lucide-react";
import { api } from "../api";

interface CommerceInstancesPanelProps {
  refreshTrigger?: number;
  onNavigate?: (tab: any) => void;
}

export const CommerceInstancesPanel: React.FC<CommerceInstancesPanelProps> = ({
  refreshTrigger = 0,
  onNavigate,
}) => {
  const [instances, setInstances] = useState<any[]>([]);
  const [counts, setCounts] = useState({
    total: 0,
    committed: 0,
    awaiting_sign: 0,
    blocked: 0,
    quarantined: 0,
  });
  const [channelFilter, setChannelFilter] = useState<"ALL" | "SHOPPER" | "EMBEDDED" | "CONSOLE">("ALL");
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [loading, setLoading] = useState(false);
  const [selectedInstance, setSelectedInstance] = useState<any | null>(null);

  const loadInstances = async () => {
    setLoading(true);
    try {
      const res = await api.listCommerceInstances({
        channel: channelFilter,
        status: statusFilter,
        limit: 50,
      });
      setInstances(res.instances || []);
      if (res.counts) setCounts(res.counts);
    } catch (err) {
      console.warn("Failed to load commerce instances:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadInstances();
  }, [channelFilter, statusFilter, refreshTrigger]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSelectedInstance(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const getStatusMeta = (status: string) => {
    switch (status) {
      case "COMMITTED":
        return {
          label: "Sealed & Committed",
          style: "bg-[#ECFDF5] text-[#15803D] border-[#BBF7D0]",
        };
      case "AWAITING_AP2_SIGN":
        return {
          label: "Awaiting Buyer Sign",
          style: "bg-[#EEF2FF] text-[#4338CA] border-[#C7D2FE]",
        };
      case "QUARANTINED":
        return {
          label: "Quarantined",
          style: "bg-[#FEF2F2] text-[#B91C1C] border-[#FECACA]",
        };
      default:
        return {
          label: "Blocked by Gate",
          style: "bg-[#FFFBEB] text-[#B45309] border-[#FDE68A]",
        };
    }
  };

  const getChannelMeta = (ch: string) => {
    const u = (ch || "").toUpperCase();
    if (u === "SHOPPER") {
      return { label: "Mobile Shopper", icon: Smartphone, style: "bg-emerald-50 text-[#15803D] border-emerald-200" };
    }
    if (u === "EMBEDDED") {
      return { label: "Embedded Checkout", icon: Layers, style: "bg-indigo-50 text-[#4338CA] border-indigo-200" };
    }
    return { label: "Console Simulator", icon: Terminal, style: "bg-[#F5F3EE] text-[#4A463F] border-[#E6E2D8]" };
  };

  return (
    <div className="bg-white rounded-2xl border border-[#E6E2D8] p-5 shadow-xs space-y-4">
      {/* Header & Refresh */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-[#F0ECE3] pb-3.5">
        <div>
          <div className="flex items-center gap-2 flex-wrap">
            <Activity className="w-4 h-4 text-[#4338CA]" />
            <h3 className="font-serif font-bold text-base text-[#141413]">
              Live Commerce Execution Log
            </h3>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#F8F7F4] text-[#4A463F] border border-[#E6E2D8]">
              {counts.total} {counts.total === 1 ? "Instance" : "Instances"} Recorded
            </span>
          </div>
          <p className="text-xs text-[#6B665E] mt-0.5">
            Every transaction executed across Mobile Shopper, Embedded Checkout, and Console Simulator—select any instance to inspect full turns, VITRINE agent reasoning, policy gates, and sealed receipts.
          </p>
        </div>

        <button
          onClick={loadInstances}
          disabled={loading}
          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#F8F7F4] hover:bg-[#EFECE4] text-[#141413] border border-[#E6E2D8] text-xs font-semibold transition-all cursor-pointer shrink-0 disabled:opacity-60"
        >
          <RefreshCw className={`w-3.5 h-3.5 text-[#15803D] ${loading ? "animate-spin" : ""}`} />
          <span>{loading ? "Refreshing..." : "Refresh"}</span>
        </button>
      </div>

      {/* Compact Counts Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
        <button
          onClick={() => setStatusFilter("ALL")}
          className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
            statusFilter === "ALL" ? "bg-[#141413] text-white border-[#141413]" : "bg-[#F8F7F4] text-[#141413] border-[#E6E2D8]"
          }`}
        >
          <div className="text-[10px] font-bold uppercase tracking-wider opacity-75">Total Executed</div>
          <div className="text-lg font-serif font-bold mt-0.5">{counts.total}</div>
        </button>
        <button
          onClick={() => setStatusFilter("COMMITTED")}
          className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
            statusFilter === "COMMITTED" ? "bg-[#ECFDF5] border-[#15803D]" : "bg-[#F8F7F4] border-[#E6E2D8]"
          }`}
        >
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Sealed & Committed</div>
          <div className="text-lg font-serif font-bold text-[#15803D] mt-0.5">{counts.committed}</div>
        </button>
        <button
          onClick={() => setStatusFilter("AWAITING_AP2_SIGN")}
          className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
            statusFilter === "AWAITING_AP2_SIGN" ? "bg-[#EEF2FF] border-[#4338CA]" : "bg-[#F8F7F4] border-[#E6E2D8]"
          }`}
        >
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Awaiting Buyer Sign</div>
          <div className="text-lg font-serif font-bold text-[#4338CA] mt-0.5">{counts.awaiting_sign}</div>
        </button>
        <button
          onClick={() => setStatusFilter("BLOCKED_GATE")}
          className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer ${
            statusFilter === "BLOCKED_GATE" ? "bg-[#FFFBEB] border-[#B45309]" : "bg-[#F8F7F4] border-[#E6E2D8]"
          }`}
        >
          <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Blocked / Quarantined</div>
          <div className="text-lg font-serif font-bold text-[#B91C1C] mt-0.5">{counts.blocked + counts.quarantined}</div>
        </button>
      </div>

      {/* Channel Filter Pills */}
      <div className="flex flex-wrap items-center gap-1.5">
        {(
          [
            { id: "ALL", label: "All Channels" },
            { id: "SHOPPER", label: "Mobile Shopper" },
            { id: "EMBEDDED", label: "Embedded Checkout" },
            { id: "CONSOLE", label: "Console Simulator" },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            onClick={() => setChannelFilter(tab.id)}
            className={`px-3 py-1 rounded-full text-xs font-semibold border transition-all cursor-pointer ${
              channelFilter === tab.id
                ? "bg-[#141413] text-white border-[#141413]"
                : "bg-white text-[#4A463F] border-[#E6E2D8] hover:bg-[#F8F7F4]"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Execution Instance List */}
      {instances.length === 0 ? (
        <div className="p-8 rounded-xl bg-[#F8F7F4] border border-dashed border-[#D6D0C4] text-center space-y-1.5">
          <div className="text-xs font-semibold text-[#141413]">No execution instances match this filter yet</div>
          <p className="text-[11px] text-[#6B665E]">
            Run a query from Mobile Shopper (`/shopper`), Embedded Checkout (`/embed-demo`), or the Console Simulator above—every multi-turn run is automatically archived here.
          </p>
        </div>
      ) : (
        <div className="divide-y divide-[#F0ECE3] border border-[#E6E2D8] rounded-xl overflow-hidden">
          {instances.map((inst) => {
            const st = getStatusMeta(inst.status);
            const ch = getChannelMeta(inst.channel);
            const ChIcon = ch.icon;
            const turns = inst.turns || [];
            const firstPrompt = turns[0]?.user_prompt || inst.product_title || inst.sku;
            const totalAmt = inst.total_amount != null ? Number(inst.total_amount) : null;
            return (
              <div
                key={inst.instance_id}
                onClick={() => setSelectedInstance(inst)}
                className="p-3.5 bg-white hover:bg-[#FAF9F6] transition-colors cursor-pointer flex flex-col md:flex-row md:items-center justify-between gap-3"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center flex-wrap gap-1.5">
                    <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-bold border ${ch.style}`}>
                      <ChIcon className="w-3 h-3" />
                      {ch.label}
                    </span>
                    <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${st.style}`}>
                      {inst.commitment_id ? `${st.label} · ${inst.commitment_id}` : st.label}
                    </span>
                    <span className="text-[10px] font-mono text-[#6B665E]">
                      {turns.length} {turns.length === 1 ? "turn" : "turns"}
                    </span>
                    {inst.updated_at && (
                      <span className="text-[10px] text-[#8C857B]">
                        · {new Date(inst.updated_at).toLocaleString()}
                      </span>
                    )}
                  </div>

                  <div className="text-xs font-semibold text-[#141413] truncate">
                    "{firstPrompt}"
                  </div>

                  <div className="flex items-center flex-wrap gap-2 text-[11px] text-[#6B665E]">
                    <span className="font-mono font-semibold text-[#141413]">{inst.sku || "N/A"}</span>
                    {inst.product_title && <span className="truncate max-w-xs">· {inst.product_title}</span>}
                    {inst.fulfilment_node_id && (
                      <span className="font-mono text-[10px]">
                        · {inst.fulfilment_node_id} ({inst.carrier_id || "Express"})
                      </span>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between md:justify-end gap-3 shrink-0">
                  {totalAmt != null && totalAmt > 0 && (
                    <div className="text-right">
                      <div className="text-sm font-serif font-bold text-[#15803D]">
                        ${totalAmt.toFixed(2)}
                      </div>
                      <div className="text-[9px] font-mono text-[#6B665E]">
                        ${Number(inst.unit_price || 0).toFixed(2)} + ${Number(inst.shipping_cost || 0).toFixed(2)} ship + ${Number(inst.tax_amount || 0).toFixed(2)} tax
                      </div>
                    </div>
                  )}

                  <span className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[#141413] text-white text-[11px] font-semibold">
                    <Eye className="w-3.5 h-3.5" />
                    <span>Inspect</span>
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* FULL MULTI-STAGE EXECUTION REPLAY MODAL */}
      {selectedInstance && (
        <div className="fixed inset-0 z-50 bg-black/55 backdrop-blur-xs flex items-center justify-center p-3 sm:p-6">
          <div className="bg-white rounded-2xl max-w-4xl w-full max-h-[90vh] border border-[#E6E2D8] shadow-2xl flex flex-col overflow-hidden">
            {/* Modal Header */}
            <div className="px-5 py-4 border-b border-[#E6E2D8] bg-[#FAF9F6] flex flex-col sm:flex-row sm:items-center justify-between gap-3 shrink-0">
              <div className="space-y-1">
                <div className="flex items-center flex-wrap gap-2">
                  {(() => {
                    const ch = getChannelMeta(selectedInstance.channel);
                    const st = getStatusMeta(selectedInstance.status);
                    return (
                      <>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${ch.style}`}>
                          {ch.label}
                        </span>
                        <span className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${st.style}`}>
                          {selectedInstance.commitment_id ? `${st.label} · ${selectedInstance.commitment_id}` : st.label}
                        </span>
                      </>
                    );
                  })()}
                  <span className="text-[10px] font-mono text-[#6B665E]">
                    ID: {selectedInstance.instance_id}
                  </span>
                </div>
                <h3 className="font-serif font-bold text-lg text-[#141413]">
                  {selectedInstance.product_title || selectedInstance.sku || "Commerce Execution Trace"}
                </h3>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {/* Protocol-pure buyer-key boundary: ONLY "Open Buyer Checkout" for external pending locks */}
                {selectedInstance.status === "AWAITING_AP2_SIGN" && selectedInstance.checkout_id && (
                  <a
                    href={`/embed-demo?checkout_id=${encodeURIComponent(selectedInstance.checkout_id)}`}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#15803D] hover:bg-[#166534] text-white text-xs font-bold transition-all"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    <span>Open Buyer Checkout</span>
                  </a>
                )}
                <button
                  onClick={() => setSelectedInstance(null)}
                  className="p-1.5 rounded-xl hover:bg-[#EFECE4] text-[#6B665E] hover:text-[#141413] cursor-pointer"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Modal Scrollable Body */}
            <div className="flex-1 overflow-y-auto p-5 space-y-5">
              {/* Itemized Commercial & Fulfillment Bar */}
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                <div className="p-3 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-[10px] font-bold uppercase text-[#6B665E]">Total Settled / Quoted</div>
                  <div className="text-base font-serif font-bold text-[#15803D] mt-0.5">
                    ${Number(selectedInstance.total_amount || 0).toFixed(2)}
                  </div>
                  <div className="text-[10px] font-mono text-[#6B665E] mt-0.5">
                    Item ${Number(selectedInstance.unit_price || 0).toFixed(2)} · Ship ${Number(selectedInstance.shipping_cost || 0).toFixed(2)} · Tax ${Number(selectedInstance.tax_amount || 0).toFixed(2)}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-[10px] font-bold uppercase text-[#6B665E]">Margin & Discount</div>
                  <div className="text-base font-serif font-bold text-[#141413] mt-0.5">
                    {Number(selectedInstance.realized_margin_pct || 0).toFixed(1)}% Margin
                  </div>
                  <div className="text-[10px] font-mono text-[#6B665E] mt-0.5">
                    Discount: {Number(selectedInstance.discount_pct || 0).toFixed(1)}%
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-[10px] font-bold uppercase text-[#6B665E]">Fulfillment</div>
                  <div className="text-xs font-bold text-[#141413] mt-1 flex items-center gap-1">
                    <Truck className="w-3.5 h-3.5 text-[#15803D]" />
                    <span>{selectedInstance.fulfilment_node_id || "DC-NORTH"}</span>
                  </div>
                  <div className="text-[10px] text-[#6B665E] mt-0.5">
                    {selectedInstance.carrier_id || "FedEx-Express"}
                  </div>
                </div>
                <div className="p-3 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
                  <div className="text-[10px] font-bold uppercase text-[#6B665E]">Buyer Trust</div>
                  <div className="text-xs font-bold text-[#141413] mt-1">
                    {selectedInstance.trust_verdict?.trust_tier || selectedInstance.trust_verdict?.reputation_tier || "VERIFIED"}
                  </div>
                  <div className="text-[10px] font-mono text-[#6B665E] mt-0.5">
                    Verdict: {selectedInstance.trust_verdict?.verdict || "ALLOW"}
                  </div>
                </div>
              </div>

              {/* Section 1: Turn-by-Turn Prompts & Stage Replay */}
              <div className="space-y-2.5">
                <div className="text-[11px] font-bold uppercase tracking-wider text-[#6B665E] flex items-center gap-1.5">
                  <MessageSquare className="w-3.5 h-3.5 text-[#4338CA]" />
                  <span>Conversation Turns & Stage Execution ({(selectedInstance.turns || []).length})</span>
                </div>
                <div className="space-y-3">
                  {(selectedInstance.turns || []).map((t: any, idx: number) => (
                    <div key={idx} className="p-3.5 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8] space-y-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <div className="text-xs font-bold text-[#141413]">
                          Turn {t.turn_index || idx + 1}: "{t.user_prompt}"
                        </div>
                        <span className="text-[10px] font-mono text-[#6B665E] shrink-0 flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {t.latency_ms ? `${(t.latency_ms / 1000).toFixed(1)}s` : t.status}
                        </span>
                      </div>

                      {t.qa_reply && (
                        <div className="p-2.5 rounded-lg bg-white border border-[#E6E2D8] text-xs text-[#292524]">
                          <span className="text-[10px] font-bold uppercase text-[#4338CA] block mb-0.5">
                            VITRINE Concierge Reply
                          </span>
                          {t.qa_reply}
                        </div>
                      )}

                      {Array.isArray(t.stages) && t.stages.length > 0 && (
                        <div className="space-y-1.5 pt-1 border-t border-[#EFECE6]">
                          {t.stages.map((st: any, sIdx: number) => (
                            <div key={sIdx} className="flex items-start gap-2 text-[11px]">
                              {st.status === "blocked" ? (
                                <ShieldAlert className="w-3.5 h-3.5 text-rose-600 shrink-0 mt-0.5" />
                              ) : (
                                <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D] shrink-0 mt-0.5" />
                              )}
                              <div className="min-w-0">
                                <span className={`font-semibold ${st.status === "blocked" ? "text-rose-700" : "text-[#141413]"}`}>
                                  {st.label}
                                </span>
                                {st.detail && (
                                  <span className="text-[#6B665E] ml-1.5">— {st.detail}</span>
                                )}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              {/* Section 2: 4 VITRINE Commerce Sub-Agent Outputs */}
              {selectedInstance.agents && (
                <div className="space-y-2.5">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-[#6B665E]">
                    VITRINE Sub-Agent Reasoning Outputs
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                    {Object.entries(selectedInstance.agents).map(([k, val]: [string, any]) => (
                      <div key={k} className="p-3 rounded-xl bg-white border border-[#E6E2D8] space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-[10px] font-mono font-bold uppercase text-[#4338CA]">
                            {k.replace(/_/g, " ")}
                          </span>
                          <span className="text-[10px] font-bold text-[#15803D]">{val?.status}</span>
                        </div>
                        <p className="text-xs text-[#4A463F] leading-relaxed">{val?.summary}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Section 3: 11+/12-Gate Deterministic Verification Breakdown */}
              {selectedInstance.gate_result?.conditions && (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-[#6B665E] flex items-center gap-1.5">
                      <ShieldCheck className="w-3.5 h-3.5 text-[#15803D]" />
                      Deterministic Policy Gate Audit ({selectedInstance.gate_result.passed_count}/{selectedInstance.gate_result.total_conditions} Passed)
                    </span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 font-mono text-[11px]">
                    {selectedInstance.gate_result.conditions.map((c: any) => (
                      <div
                        key={c.condition_id || c.id}
                        className={`px-3 py-2 rounded-lg border flex items-center justify-between gap-2 ${
                          c.passed
                            ? "bg-[#FAF9F6] border-[#E6E2D8] text-[#141413]"
                            : "bg-rose-50 border-rose-200 text-rose-800 font-bold"
                        }`}
                      >
                        <span className="truncate">
                          {c.passed ? "✓" : "✗"} {c.name || c.description}
                        </span>
                        <span className="text-[#6B665E] shrink-0">{String(c.observed_value ?? c.observed ?? "")}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Section 4: Sealed BigQuery Cryptographic Proof */}
              {selectedInstance.status === "COMMITTED" && (
                <div className="p-4 rounded-xl bg-[#ECFDF5] border border-[#BBF7D0] space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-[#14532D] flex items-center gap-1.5">
                      <Lock className="w-4 h-4 text-[#15803D]" />
                      Cryptographically Sealed in BigQuery Immutable Ledger · {selectedInstance.commitment_id}
                    </span>
                    {onNavigate && (
                      <button
                        onClick={() => {
                          setSelectedInstance(null);
                          onNavigate("ledger");
                        }}
                        className="inline-flex items-center gap-1 text-xs font-bold text-[#15803D] hover:underline cursor-pointer"
                      >
                        <span>Open Audit Ledger</span>
                        <ArrowRight className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                  {selectedInstance.ledger_hash && (
                    <div className="font-mono text-[11px] text-[#14532D] break-all bg-white/80 p-2 rounded-lg border border-[#BBF7D0]">
                      SHA-256 Block Hash: {selectedInstance.ledger_hash}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
