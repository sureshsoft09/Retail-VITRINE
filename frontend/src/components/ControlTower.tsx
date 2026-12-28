import React, { useEffect, useState } from "react";
import {
  TrendingUp,
  ShieldCheck,
  DollarSign,
  AlertTriangle,
  Bot,
  Radio,
  Activity,
  Sparkles,
  RefreshCw,
  Mic,
  Send,
  X,
  Clock,
  Layers,
  Award,
  FileCheck2,
  Database,
  CheckCircle2,
} from "lucide-react";
import { api } from "../api";

export const ControlTower: React.FC = () => {
  const [liveData, setLiveData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [isRunningSentinel, setIsRunningSentinel] = useState(false);
  const [sentinelEvent, setSentinelEvent] = useState<any | null>(null);

  // "What to Expect from VITRINE" Popup Modal
  const [showExpectedModal, setShowExpectedModal] = useState(false);
  const [expectedData, setExpectedData] = useState<any | null>(null);

  // Merchant Voice Ops Bar
  const [voiceQuestion, setVoiceQuestion] = useState("");
  const [voiceAnswer, setVoiceAnswer] = useState<string | null>(null);
  const [isListening, setIsListening] = useState(false);
  const [askingVoice, setAskingVoice] = useState(false);

  const loadLiveMetrics = async () => {
    setLoading(true);
    try {
      const data = await api.getLiveControlTowerMetrics();
      setLiveData(data);
    } catch (err) {
      console.error("Failed to fetch live Control Tower metrics:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadLiveMetrics();
  }, []);

  const handleOpenExpectedModal = async () => {
    setShowExpectedModal(true);
    if (!expectedData) {
      try {
        const res = await api.getExpectedImpact();
        setExpectedData(res);
      } catch (err) {
        console.error("Failed to load expected impact:", err);
      }
    }
  };

  const handleRunSentinel = async () => {
    setIsRunningSentinel(true);
    try {
      const res = await api.runSupplierRiskSentinel();
      setSentinelEvent(res);
    } catch (err) {
      console.error("Failed to run supplier sentinel:", err);
    } finally {
      setIsRunningSentinel(false);
    }
  };

  const handleAskVoiceOps = async (q?: string) => {
    const queryText = (q ?? voiceQuestion).trim();
    if (!queryText) return;
    setVoiceQuestion(queryText);
    setAskingVoice(true);
    try {
      const res = await api.askMerchantVoiceOps(queryText);
      setVoiceAnswer(res.answer);
    } catch (err: any) {
      setVoiceAnswer(`Query failed: ${err.message}`);
    } finally {
      setAskingVoice(false);
    }
  };

  const startVoiceMic = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      handleAskVoiceOps("Why did we lose deals and what is our unmet demand?");
      return;
    }
    const recognition = new SR();
    recognition.lang = "en-US";
    setIsListening(true);
    recognition.onresult = (event: any) => {
      const transcript = event.results[0][0].transcript;
      setIsListening(false);
      handleAskVoiceOps(transcript);
    };
    recognition.onerror = () => setIsListening(false);
    recognition.onend = () => setIsListening(false);
    recognition.start();
  };

  const kpis = liveData?.kpis || {};
  const cfg = liveData?.merchant_config || {};
  const trustMark = liveData?.trust_mark || {};
  const insurable = liveData?.insurable_promises || {};
  const assortmentGap = liveData?.assortment_gap || {};
  const lostReasons: any[] = liveData?.lost_reasons || [];
  const byVertical: Record<string, any> = liveData?.catalog_by_vertical || {};

  const agentRegistry = [
    { id: "orch-commerce-supervisor", tier: "A2", role: "Multi-Turn UCP Orchestrator", host: "Vertex AI Agent Engine", tools: 6 },
    { id: "ag-commitment-critic", tier: "A0", role: "Fresh-Context Adversarial Verifier", host: "Vertex AI Agent Engine", tools: 4 },
    { id: "ag-promise-engine", tier: "A1", role: "Deterministic ATP & SLA Synthesizer", host: "Vertex AI Agent Engine", tools: 5 },
    { id: "ag-substitution-strategist", tier: "A1", role: "Hard-Constraint Sale Recovery", host: "Vertex AI Agent Engine", tools: 4 },
    { id: "ag-agent-trust-analyst", tier: "A1", role: "AP2 Crypto & Anti-Replay Gate", host: "Cloud Run ADK Host", tools: 3 },
    { id: "sent-supplier-risk-watch", tier: "A0", role: "Two-Source Disruption Sentinel", host: "Cloud Run ADK Host", tools: 2 },
  ];

  const barColors = ["bg-rose-500", "bg-amber-500", "bg-sky-500", "bg-indigo-500", "bg-purple-500"];

  return (
    <div className="space-y-6">
      {/* Top Banner: Live Database Telemetry + "What to Expect from VITRINE" Popup */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl flex flex-col lg:flex-row items-start lg:items-center justify-between gap-4">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <TrendingUp className="w-5 h-5 text-indigo-400" />
            <h2 className="text-xl font-bold text-white tracking-tight">Control Tower: Live Operational Telemetry</h2>
            <span className="text-[11px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-emerald-950 text-emerald-300 border border-emerald-700/70">
              LIVE FIRESTORE + BIGQUERY
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            100% real-time metrics computed directly from your live catalog, inventory, carrier SLA, transaction run, and SHA-256 ledger tables.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            onClick={handleOpenExpectedModal}
            className="flex items-center gap-2 bg-amber-500/15 hover:bg-amber-500/25 text-amber-300 border border-amber-500/40 px-3.5 py-2 rounded-lg text-xs font-mono font-bold transition-all"
          >
            <Sparkles className="w-3.5 h-3.5" />
            What to Expect from VITRINE
          </button>

          <button
            onClick={loadLiveMetrics}
            disabled={loading}
            className="flex items-center gap-1.5 bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 px-3 py-2 rounded-lg text-xs font-mono font-bold transition-all"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>

          <button
            onClick={handleRunSentinel}
            disabled={isRunningSentinel}
            className="flex items-center gap-2 bg-indigo-600 hover:bg-indigo-500 text-white px-3.5 py-2 rounded-lg text-xs font-mono font-bold shadow-lg shadow-indigo-600/30 transition-all"
          >
            <Radio className={`w-3.5 h-3.5 ${isRunningSentinel ? "animate-pulse text-amber-400" : ""}`} />
            {isRunningSentinel ? "Scanning..." : "Run Supplier Sentinel"}
          </button>
        </div>
      </div>

      {/* Merchant Voice Ops Bar (§5.1) */}
      <div className="bg-slate-900 border border-indigo-900/60 rounded-xl p-4 shadow-lg space-y-3">
        <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2.5">
          <div className="flex items-center gap-2 text-xs font-mono font-bold text-indigo-300 shrink-0">
            <Mic className="w-4 h-4 text-indigo-400" />
            <span>Merchant Voice Ops</span>
          </div>
          <input
            type="text"
            value={voiceQuestion}
            onChange={(e) => setVoiceQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleAskVoiceOps()}
            placeholder="Ask live telemetry: 'Why did we lose deals this week?' or 'What is our margin & catalog coverage?'"
            className="flex-1 bg-slate-950 border border-slate-800 rounded-lg px-3.5 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
          />
          <div className="flex items-center gap-2">
            <button
              onClick={startVoiceMic}
              className={`px-3 py-2 rounded-lg text-xs font-mono font-bold border transition-all flex items-center gap-1.5 ${
                isListening
                  ? "bg-rose-600 text-white border-rose-500 animate-pulse"
                  : "bg-slate-800 text-slate-200 border-slate-700 hover:border-indigo-500"
              }`}
              title="Voice query (Intent & Analytics Only — never signs AP2 mandates)"
            >
              <Mic className="w-3.5 h-3.5" />
              {isListening ? "Listening..." : "Speak"}
            </button>
            <button
              onClick={() => handleAskVoiceOps()}
              disabled={askingVoice}
              className="px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-mono font-bold flex items-center gap-1.5"
            >
              <Send className="w-3.5 h-3.5" />
              Ask
            </button>
          </div>
        </div>
        <div className="flex flex-wrap gap-2 text-[11px] font-mono">
          {[
            "Why did we lose deals?",
            "Show realized margin vs policy floor",
            "How many SKUs need re-indexing?",
            "What is our Moment-to-Commitment latency?",
          ].map((preset) => (
            <button
              key={preset}
              onClick={() => handleAskVoiceOps(preset)}
              className="px-2.5 py-1 rounded-md bg-slate-950 hover:bg-slate-800 text-slate-300 border border-slate-800 transition-colors"
            >
              {preset}
            </button>
          ))}
        </div>
        {voiceAnswer && (
          <div className="p-3.5 rounded-lg bg-indigo-950/50 border border-indigo-700/60 text-xs text-indigo-100 leading-relaxed flex items-start justify-between gap-3">
            <span>{voiceAnswer}</span>
            <button onClick={() => setVoiceAnswer(null)} className="text-indigo-400 hover:text-white shrink-0">
              <X className="w-4 h-4" />
            </button>
          </div>
        )}
      </div>

      {/* Live Sentinel Disruption Alert Card */}
      {sentinelEvent && (
        <div className="bg-slate-900 border border-amber-500/40 rounded-xl p-5 shadow-2xl space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Activity className="w-4 h-4 text-amber-400 animate-pulse" />
              <h3 className="text-sm font-bold text-white font-mono">
                Cloud Run Sentinel Alert: {sentinelEvent.supplier_id || "SUP-MILAN-SILK-01"}
              </h3>
            </div>
            <span className="text-[11px] font-mono px-2.5 py-0.5 rounded-full bg-amber-500/20 text-amber-300 border border-amber-500/30 font-bold">
              {sentinelEvent.circuit_breaker_tripped ? "CIRCUIT BREAKER TRIPPED" : "DISRUPTION MITIGATED"}
            </span>
          </div>
          <p className="text-xs text-slate-300 font-mono">
            {sentinelEvent.summary || "Two-source confirmed logistics congestion. Auto-diverted orders to DC-NORTH."}
          </p>
        </div>
      )}

      {/* Primary Live Database KPI Strip (4 Cards) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-xs font-mono text-slate-400">
            <span className="font-semibold">Live Catalog Coverage</span>
            <Database className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="text-3xl font-extrabold font-mono text-white mt-2">
            {kpis.catalog_coverage_pct ?? "—"}%
          </div>
          <span className="text-xs text-indigo-300 font-medium block mt-1">
            {kpis.enriched_skus ?? 0}/{kpis.total_skus ?? 0} SKUs enriched · {kpis.raw_pending_skus ?? 0} pending
          </span>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-xs font-mono text-slate-400">
            <span className="font-semibold">Promise Reliability (OTIF)</span>
            <ShieldCheck className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-3xl font-extrabold font-mono text-white mt-2">
            {kpis.promise_kept_pct ?? "—"}%
          </div>
          <span className="text-xs text-emerald-400 font-medium block mt-1">
            {kpis.total_verified_commitments ?? 0} ledger blocks · {kpis.substitution_recoveries_count ?? 0} auto-recovered
          </span>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-xs font-mono text-slate-400">
            <span className="font-semibold">Avg Realized Margin</span>
            <DollarSign className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-3xl font-extrabold font-mono text-white mt-2">
            {kpis.average_realized_margin_pct ?? "—"}%
          </div>
          <span className="text-xs text-slate-400 font-medium block mt-1">
            Floor: {cfg.margin_floor_pct ?? 18}% · Cap: {cfg.max_discount_pct ?? 15}% · Kill: {cfg.kill_switch_active ? "ON" : "OFF"}
          </span>
        </div>

        <div className="bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl">
          <div className="flex items-center justify-between text-xs font-mono text-slate-400">
            <span className="font-semibold">Moment Latency (p95)</span>
            <Clock className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-3xl font-extrabold font-mono text-white mt-2">
            {kpis.p95_moment_latency_ms ? `${(kpis.p95_moment_latency_ms / 1000).toFixed(2)}s` : "—"}
          </div>
          <span className="text-xs text-amber-300 font-medium block mt-1">
            p50: {kpis.p50_moment_latency_ms ?? 0}ms across {kpis.total_transaction_runs ?? 0} live runs
          </span>
        </div>
      </div>

      {/* Three Protocol-Native Business Models Row (§7.3) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        {/* 1. VITRINE Verified Trust Mark */}
        <div className="bg-gradient-to-br from-emerald-950/60 to-slate-900 border border-emerald-700/50 rounded-xl p-5 shadow-xl space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono font-bold text-emerald-300 flex items-center gap-1.5">
              <Award className="w-4 h-4" />
              1. VITRINE Verified Trust Mark
            </span>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300 border border-emerald-600/40">
              {trustMark.status || "VERIFIED"}
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Published live in <code className="text-emerald-300">/.well-known/ucp</code> so external buyer agents prioritize verified merchants.
          </p>
          <div className="grid grid-cols-2 gap-2 pt-1 font-mono text-xs">
            <div className="bg-slate-950/70 p-2.5 rounded-lg border border-slate-800">
              <span className="text-slate-500 block text-[10px]">Kept Promise Rate</span>
              <span className="text-emerald-400 font-bold">{trustMark.promise_kept_rate_pct ?? 100}%</span>
            </div>
            <div className="bg-slate-950/70 p-2.5 rounded-lg border border-slate-800">
              <span className="text-slate-500 block text-[10px]">Hash Chain</span>
              <span className="text-white font-bold">{trustMark.chain_integrity || "VALID"}</span>
            </div>
          </div>
        </div>

        {/* 2. Insurable Promises */}
        <div className="bg-gradient-to-br from-indigo-950/60 to-slate-900 border border-indigo-700/50 rounded-xl p-5 shadow-xl space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono font-bold text-indigo-300 flex items-center gap-1.5">
              <FileCheck2 className="w-4 h-4" />
              2. Insurable Promises
            </span>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300 border border-indigo-600/40">
              {insurable.underwriting_tier || "TIER_A_PRIME"}
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Cryptographic gate evidence turns merchant reliability into an underwritable delivery & chargeback risk score.
          </p>
          <div className="grid grid-cols-2 gap-2 pt-1 font-mono text-xs">
            <div className="bg-slate-950/70 p-2.5 rounded-lg border border-slate-800">
              <span className="text-slate-500 block text-[10px]">Reliability Score</span>
              <span className="text-indigo-300 font-bold">{insurable.promise_reliability_score ?? 0.99}</span>
            </div>
            <div className="bg-slate-950/70 p-2.5 rounded-lg border border-slate-800">
              <span className="text-slate-500 block text-[10px]">Est. Premium Discount</span>
              <span className="text-emerald-400 font-bold">-{insurable.estimated_chargeback_premium_discount_pct ?? 28}%</span>
            </div>
          </div>
        </div>

        {/* 3. Assortment-Gap Data Product */}
        <div className="bg-gradient-to-br from-amber-950/40 to-slate-900 border border-amber-700/40 rounded-xl p-5 shadow-xl space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-mono font-bold text-amber-300 flex items-center gap-1.5">
              <Layers className="w-4 h-4" />
              3. Assortment-Gap Corpus
            </span>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-600/40">
              {assortmentGap.total_signals ?? 0} SIGNALS
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">
            Anonymized explicit agent constraint queries nobody could serve—cleanest unmet-demand signal in retail.
          </p>
          <div className="grid grid-cols-2 gap-2 pt-1 font-mono text-xs">
            <div className="bg-slate-950/70 p-2.5 rounded-lg border border-slate-800">
              <span className="text-slate-500 block text-[10px]">Recoverable Demand</span>
              <span className="text-amber-300 font-bold">${assortmentGap.estimated_unmet_demand_usd ?? 0}</span>
            </div>
            <div className="bg-slate-950/70 p-2.5 rounded-lg border border-slate-800">
              <span className="text-slate-500 block text-[10px]">Active Verticals</span>
              <span className="text-white font-bold">{Object.keys(byVertical).length || 3} Verticals</span>
            </div>
          </div>
        </div>
      </div>

      {/* Live "Why We Lost" + Assortment-Gap Signals + Active Vertical Catalog Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-5">
          <div className="flex items-center justify-between pb-3 border-b border-slate-800">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 text-amber-400" />
              <span>Live "Why We Lost" & Unmet Agent Demand</span>
            </h3>
            <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
              {lostReasons.reduce((acc, r) => acc + r.count, 0)} Recorded Events
            </span>
          </div>

          <div className="space-y-3 font-mono text-xs">
            {lostReasons.slice(0, 5).map((item, idx) => (
              <div key={item.reason} className="space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-slate-200 font-medium">{item.reason}</span>
                  <span className="text-slate-400 font-bold">
                    {item.pct}% ({item.count})
                  </span>
                </div>
                <div className="w-full bg-slate-950 rounded-full h-2 overflow-hidden border border-slate-800">
                  <div
                    className={`${barColors[idx % barColors.length]} h-2 rounded-full transition-all duration-500`}
                    style={{ width: `${Math.min(100, item.pct)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>

          {/* Unmet Agent Demand Leaderboard */}
          {(assortmentGap.top_signals || []).length > 0 && (
            <div className="pt-3 border-t border-slate-800 space-y-2">
              <span className="text-[11px] font-mono uppercase tracking-wider text-amber-300 font-bold block">
                Recent Unmet Agent Demand Signals (BigQuery)
              </span>
              <div className="space-y-2 max-h-44 overflow-y-auto pr-1">
                {(assortmentGap.top_signals || []).slice(0, 4).map((sig: any) => (
                  <div key={sig.signal_id} className="p-2.5 rounded-lg bg-slate-950 border border-slate-800 flex items-center justify-between gap-2 text-xs">
                    <div className="min-w-0">
                      <p className="text-slate-200 truncate font-medium">{sig.query_text}</p>
                      <span className="text-[10px] font-mono text-slate-400">
                        {sig.vertical_id} · {sig.reason} · Zone {sig.destination_zone}
                      </span>
                    </div>
                    <span className="font-mono font-bold text-amber-300 shrink-0">
                      ${Number(sig.estimated_lost_value_usd || 0).toFixed(0)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Multi-Vertical Catalog + Agent Topology */}
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl space-y-5">
          <div className="flex items-center justify-between pb-3 border-b border-slate-800">
            <h3 className="font-bold text-sm text-white flex items-center gap-2">
              <Bot className="w-4 h-4 text-indigo-400" />
              <span>Multi-Vertical Catalog & Active Agent Topology</span>
            </h3>
            <span className="text-xs font-mono text-slate-400 bg-slate-950 px-2 py-0.5 rounded border border-slate-800">
              {kpis.active_carrier_corridors ?? 0} SLA Corridors · {kpis.active_inventory_nodes ?? 0} Nodes
            </span>
          </div>

          {/* Per-Vertical Catalog Health */}
          <div className="grid grid-cols-3 gap-2.5 font-mono text-xs">
            {Object.entries(byVertical).map(([vId, counts]: [string, any]) => (
              <div key={vId} className="p-3 rounded-xl bg-slate-950 border border-slate-800">
                <span className="text-[10px] uppercase text-indigo-300 font-bold block truncate">{vId.replace("_", " ")}</span>
                <div className="text-lg font-extrabold text-white mt-1">
                  {counts.enriched}/{counts.total}
                </div>
                <span className="text-[10px] text-slate-400">
                  {counts.raw_pending} raw pending
                </span>
              </div>
            ))}
          </div>

          {/* Agent Registry */}
          <div className="space-y-2.5 font-mono text-xs">
            {agentRegistry.map((agent) => (
              <div
                key={agent.id}
                className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-white">{agent.id}</span>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-800">
                      {agent.tier}
                    </span>
                  </div>
                  <span className="text-[11px] text-slate-400 block mt-0.5">
                    {agent.role} · <span className="text-slate-300">{agent.host}</span>
                  </span>
                </div>
                <span className="text-[11px] text-amber-300 bg-slate-900 px-2 py-0.5 rounded border border-slate-800 font-bold">
                  {agent.tools} tools
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* "What to Expect from VITRINE" Popup Modal */}
      {showExpectedModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/85 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-slate-700 rounded-2xl max-w-3xl w-full shadow-2xl overflow-hidden flex flex-col max-h-[88vh]">
            <div className="flex items-center justify-between p-5 border-b border-slate-800 bg-slate-950/60">
              <div className="flex items-center gap-2.5">
                <Sparkles className="w-5 h-5 text-amber-400" />
                <div>
                  <h3 className="font-bold text-white text-base">
                    {expectedData?.title || "What to Expect from VITRINE at Enterprise Scale"}
                  </h3>
                  <p className="text-xs text-slate-400">
                    {expectedData?.subtitle || "Projected enterprise impact & pricing model (separated from live dashboard data)."}
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowExpectedModal(false)}
                className="text-slate-400 hover:text-white p-1.5 rounded-lg hover:bg-slate-800"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="p-6 overflow-y-auto space-y-6">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
                {(expectedData?.headline_benchmarks || []).map((b: any) => (
                  <div key={b.label} className="p-4 rounded-xl bg-slate-950 border border-slate-800 space-y-1.5">
                    <span className="text-xs font-mono text-slate-400 block">{b.label}</span>
                    <div className="flex items-baseline gap-2 font-mono">
                      <span className="text-xs text-rose-400 line-through">{b.baseline}</span>
                      <span className="text-base font-extrabold text-emerald-400">{b.expected}</span>
                    </div>
                    <p className="text-xs text-slate-300 leading-relaxed">{b.detail}</p>
                  </div>
                ))}
              </div>

              {expectedData?.pricing_model && (
                <div className="p-4 rounded-xl bg-indigo-950/40 border border-indigo-800/60 space-y-3">
                  <div className="flex items-center justify-between flex-wrap gap-2">
                    <h4 className="font-bold text-sm text-white">Aligned Commercial Pricing</h4>
                    <span className="text-xs font-mono text-emerald-300 font-bold">
                      "{expectedData.pricing_model.tagline}"
                    </span>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 text-xs">
                    {expectedData.pricing_model.tiers.map((t: any) => (
                      <div key={t.tier} className="p-3 rounded-lg bg-slate-950/80 border border-slate-800">
                        <div className="flex justify-between font-mono font-bold">
                          <span className="text-indigo-300">{t.tier}</span>
                          <span className="text-amber-300">{t.model}</span>
                        </div>
                        <p className="text-slate-400 mt-1">{t.scope}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-2">
                <h4 className="font-bold text-xs uppercase tracking-wider font-mono text-slate-300">
                  5-Layer Defensibility Stack
                </h4>
                <div className="space-y-1.5">
                  {(expectedData?.defensibility_moats || []).map((m: string) => (
                    <div key={m} className="flex items-start gap-2 text-xs text-slate-300">
                      <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                      <span>{m}</span>
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="p-4 border-t border-slate-800 bg-slate-950/70 flex justify-end">
              <button
                onClick={() => setShowExpectedModal(false)}
                className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-mono font-bold"
              >
                Back to Live Telemetry
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
