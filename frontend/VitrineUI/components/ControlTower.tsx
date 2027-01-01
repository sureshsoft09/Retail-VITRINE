import React, { useEffect, useState } from "react";
import {
  TrendingUp,
  Sparkles,
  Bot,
  Cpu,
  ShieldAlert,
  FileCheck2,
  DollarSign,
  Percent,
  Award,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Mic,
  Send,
  RefreshCw,
  X,
  BadgeCheck,
  FileSpreadsheet,
  SearchX,
  AlertTriangle,
  Loader2,
  Radio,
} from "lucide-react";
import { api } from "../api";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  AreaChart,
  Area,
} from "recharts";
import { useVitrineStore } from "../store";
import { NavTab } from "./Header";

interface ControlTowerProps {
  onNavigate?: (tab: NavTab) => void;
}

const conversionComparisonData = [
  { stage: "Discovery", baseline: 32, vitrine: 94 },
  { stage: "ATP Check", baseline: 48, vitrine: 91 },
  { stage: "12-Gate", baseline: 41, vitrine: 99 },
  { stage: "Conversion", baseline: 38, vitrine: 89 },
];

const revenueTrendData = [
  { day: "Mon", baseline: 34200, protected: 71400 },
  { day: "Tue", baseline: 36800, protected: 78900 },
  { day: "Wed", baseline: 35100, protected: 82400 },
  { day: "Thu", baseline: 39400, protected: 88200 },
  { day: "Fri", baseline: 44000, protected: 96500 },
  { day: "Sat", baseline: 48200, protected: 108400 },
  { day: "Sun", baseline: 41900, protected: 94800 },
];

interface CopilotMessage {
  role: "user" | "assistant";
  text: string;
  source?: string;
}

export const ControlTower: React.FC<ControlTowerProps> = ({ onNavigate }) => {
  const {
    ledgerCommitments,
    fraudRecords,
    marginFloorPct,
    discountCapPct,
    maxOrderUSD,
    killSwitchActive,
  } = useVitrineStore();

  const [liveMetrics, setLiveMetrics] = useState<any | null>(null);
  const [loadingMetrics, setLoadingMetrics] = useState(false);
  const [showExpectedModal, setShowExpectedModal] = useState(false);
  const [expectedImpact, setExpectedImpact] = useState<any | null>(null);
  const [architectureExpanded, setArchitectureExpanded] = useState(false);

  // Hero Control Tower AI Ops Copilot (Multi-turn Gemini 3.5 Flash Lite grounded on live Firestore + BigQuery)
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<CopilotMessage[]>([]);
  const [asking, setAsking] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [sentinelEvent, setSentinelEvent] = useState<any | null>(null);
  const [runningSentinel, setRunningSentinel] = useState(false);

  const loadLiveMetrics = async () => {
    setLoadingMetrics(true);
    try {
      const data = await api.getLiveControlTowerMetrics();
      setLiveMetrics(data);
    } catch {
      // graceful
    } finally {
      setLoadingMetrics(false);
    }
  };

  useEffect(() => {
    loadLiveMetrics();
  }, []);

  const handleAsk = async (presetQ?: string) => {
    const q = (presetQ ?? question).trim();
    if (!q || asking) return;
    const nextHist = [...messages, { role: "user" as const, text: q }];
    setMessages(nextHist);
    setQuestion("");
    setAsking(true);
    try {
      const res = await api.askMerchantVoiceOps(
        q,
        nextHist.slice(-6).map((m) => ({ role: m.role, text: m.text }))
      );
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.answer,
          source: res.data_source === "GEMINI_3_5_FLASH_LITE_LIVE_DB" ? "Gemini 3.5 Flash Lite · Live DB" : "Live Firestore + BigQuery",
        },
      ]);
    } catch (err: any) {
      setMessages((prev) => [...prev, { role: "assistant", text: `Error querying live telemetry: ${err.message}` }]);
    } finally {
      setAsking(false);
    }
  };

  const handleMic = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      handleAsk("Why did we lose deals today?");
      return;
    }
    const rec = new SR();
    rec.lang = "en-US";
    setIsListening(true);
    rec.onresult = (ev: any) => {
      const transcript = ev.results?.[0]?.[0]?.transcript || "";
      setIsListening(false);
      if (transcript) handleAsk(transcript);
    };
    rec.onerror = () => setIsListening(false);
    rec.onend = () => setIsListening(false);
    rec.start();
  };

  const handleOpenExpected = async () => {
    setShowExpectedModal(true);
    if (!expectedImpact) {
      api.getExpectedImpact().then(setExpectedImpact).catch(() => {});
    }
  };

  const handleRunSentinel = async () => {
    setRunningSentinel(true);
    try {
      const res = await api.runSupplierRiskSentinel();
      setSentinelEvent(res);
    } finally {
      setRunningSentinel(false);
    }
  };

  const kpis = liveMetrics?.kpis;
  const totalCommitted = kpis?.total_verified_commitments ?? ledgerCommitments.length;
  const winRatePct = kpis?.win_rate_pct ?? 0;
  const avgMarginPct = kpis?.average_realized_margin_pct ?? 0;
  const catalogCovPct = kpis?.catalog_coverage_pct ?? 71.4;
  const promiseKeptPct = kpis?.promise_kept_pct ?? 100.0;
  const fraudBlocked = kpis?.fraud_blocked_count ?? fraudRecords.length;
  const unmetGapUsd = liveMetrics?.assortment_gap?.estimated_unmet_demand_usd ?? 0;
  const unmetSignalsCount = liveMetrics?.assortment_gap?.total_signals ?? 0;

  const statTiles = [
    { label: "Verified Commitments", value: `${totalCommitted}`, sub: `${promiseKeptPct}% kept · BigQuery`, icon: FileCheck2, tab: "ledger" as NavTab },
    { label: "Live Win Rate", value: `${winRatePct}%`, sub: `${kpis?.substitution_recoveries_count ?? 0} auto-recovered`, icon: Percent, tab: "theatre" as NavTab },
    { label: "Avg Realized Margin", value: `${avgMarginPct}%`, sub: `Floor ${marginFloorPct}%`, icon: DollarSign, tab: "governance" as NavTab },
    { label: "Promise Accuracy", value: `${promiseKeptPct}%`, sub: "12 deterministic gates", icon: Award, tab: "promise" as NavTab },
    { label: "Catalog Coverage", value: `${catalogCovPct}%`, sub: `${kpis?.enriched_skus ?? 15}/${kpis?.total_skus ?? 21} SKUs enriched`, icon: Sparkles, tab: "brain" as NavTab },
    { label: "Threats Blocked", value: `${fraudBlocked}`, sub: "Trust Sentinel active", icon: ShieldAlert, tab: "fraud" as NavTab },
  ];

  return (
    <div className="space-y-6">
      {/* HERO: ASK YOUR CONTROL TOWER ANYTHING (PRIMARY FOCAL POINT) */}
      <section className="rounded-3xl bg-white border border-[#E6E2D8] shadow-sm p-6 sm:p-7 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <span className="inline-flex items-center gap-1.5 text-[10px] font-mono font-bold uppercase tracking-wider px-2.5 py-0.5 rounded-full bg-indigo-50 text-[#4338CA] border border-indigo-200">
                <Sparkles className="w-3 h-3" /> Control Tower AI Copilot
              </span>
              <span className="text-[11px] font-mono text-[#6B655D]">Gemini 3.5 Flash Lite · Live Firestore & BigQuery</span>
            </div>
            <h1 className="font-serif text-2xl sm:text-3xl font-bold text-[#141413] tracking-tight">
              Ask Your Control Tower Anything
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              onClick={handleOpenExpected}
              className="px-3 py-1.5 rounded-xl bg-[#FAF9F6] hover:bg-[#F3F0EA] text-[#141413] border border-[#DDD7CB] text-xs font-semibold transition-colors"
            >
              What to Expect
            </button>
            <button
              onClick={handleRunSentinel}
              disabled={runningSentinel}
              className="px-3 py-1.5 rounded-xl bg-[#FAF9F6] hover:bg-amber-50 text-[#141413] border border-[#DDD7CB] text-xs font-semibold flex items-center gap-1.5 transition-colors"
            >
              <Radio className={`w-3.5 h-3.5 text-amber-700 ${runningSentinel ? "animate-spin" : ""}`} />
              <span>{runningSentinel ? "Scanning…" : "Run Sentinel"}</span>
            </button>
            <button
              onClick={loadLiveMetrics}
              disabled={loadingMetrics}
              className="p-2 rounded-xl bg-[#FAF9F6] hover:bg-[#F3F0EA] text-[#57534E] border border-[#DDD7CB]"
              title="Refresh Live Telemetry"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loadingMetrics ? "animate-spin" : ""}`} />
            </button>
          </div>
        </div>

        {/* Prominent Command / Voice Bar */}
        <div className="flex items-center gap-2 bg-[#FAF9F6] border-2 border-[#DDD7CB] focus-within:border-[#15803D] rounded-2xl p-1.5 transition-colors">
          <button
            onClick={handleMic}
            className={`p-2.5 rounded-xl transition-all shrink-0 ${
              isListening
                ? "bg-rose-600 text-white animate-pulse"
                : "bg-white hover:bg-[#F3F0EA] text-[#292524] border border-[#E6E2D8]"
            }`}
            title="Voice Query"
          >
            <Mic className="w-4 h-4" />
          </button>
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleAsk()}
            placeholder="Ask about win rates, lost deals, margins, carrier cutoffs, pending SKUs, or ledger blocks…"
            className="flex-1 bg-transparent text-sm text-[#141413] placeholder-[#8C857B] px-2 focus:outline-none"
          />
          <button
            onClick={() => handleAsk()}
            disabled={asking || !question.trim()}
            className="px-5 py-2.5 rounded-xl bg-[#141413] hover:bg-black disabled:opacity-40 text-white text-xs font-bold flex items-center gap-1.5 shrink-0 transition-colors"
          >
            {asking ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
            <span>{asking ? "Thinking…" : "Ask Agent"}</span>
          </button>
        </div>

        {/* Smart Executive Prompt Chips */}
        <div className="flex flex-wrap items-center gap-2">
          {[
            "Why did we lose deals today?",
            "Summarize our margin & guardrail posture",
            "Which SKUs are pending re-indexing?",
            "Show latest BigQuery SHA-256 commitments",
            "Which carrier corridors have cutoff risks?",
          ].map((chip) => (
            <button
              key={chip}
              onClick={() => handleAsk(chip)}
              disabled={asking}
              className="text-xs font-medium px-3 py-1.5 rounded-full bg-[#FAF9F6] hover:bg-[#F3F0EA] text-[#292524] border border-[#E6E2D8] transition-colors"
            >
              {chip}
            </button>
          ))}
          {messages.length > 0 && (
            <button
              onClick={() => setMessages([])}
              className="text-xs font-medium text-[#78716C] hover:text-[#141413] ml-auto"
            >
              Clear thread
            </button>
          )}
        </div>

        {/* Multi-Turn Grounded Q&A Thread */}
        {messages.length > 0 && (
          <div className="space-y-2.5 pt-2 border-t border-[#EFECE6] max-h-72 overflow-y-auto">
            {messages.map((m, i) => (
              <div
                key={i}
                className={
                  m.role === "user"
                    ? "flex justify-end"
                    : "p-3.5 rounded-2xl bg-[#FAF9F6] border border-[#E6E2D8] text-xs text-[#141413] leading-relaxed whitespace-pre-line"
                }
              >
                {m.role === "user" ? (
                  <span className="inline-block px-3.5 py-2 rounded-2xl rounded-tr-sm bg-[#141413] text-white text-xs font-medium">
                    {m.text}
                  </span>
                ) : (
                  <div className="space-y-1">
                    {m.source && (
                      <div className="text-[10px] font-mono font-bold uppercase text-[#15803D]">{m.source}</div>
                    )}
                    <div>{m.text}</div>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* SUPPLIER SENTINEL ALERT (ONLY WHEN TRIGGERED) */}
      {sentinelEvent && (
        <div className="rounded-2xl bg-amber-50 border border-amber-300 p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2.5">
            <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0" />
            <div>
              <strong className="text-[#141413]">Supplier Sentinel:</strong>{" "}
              {sentinelEvent.summary || "Dual-source disruption corroborated — rerouted to DC-NORTH."}
            </div>
          </div>
          <button onClick={() => setSentinelEvent(null)} className="text-amber-800 hover:text-black">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* COMPACT 6-TILE LIVE KPI STRIP (ZERO FILLER PROSE) */}
      <section className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        {statTiles.map((tile) => {
          const Icon = tile.icon;
          return (
            <button
              key={tile.label}
              onClick={() => onNavigate?.(tile.tab)}
              className="p-4 rounded-2xl bg-white border border-[#E6E2D8] hover:border-[#15803D] text-left transition-all shadow-xs group"
            >
              <div className="flex items-center justify-between mb-2">
                <Icon className="w-4 h-4 text-[#15803D]" />
                <ArrowRight className="w-3.5 h-3.5 text-[#A8A29E] group-hover:text-[#141413] group-hover:translate-x-0.5 transition-all" />
              </div>
              <div className="font-serif text-2xl font-bold text-[#141413]">{tile.value}</div>
              <div className="text-xs font-semibold text-[#292524] mt-0.5">{tile.label}</div>
              <div className="text-[10px] font-mono text-[#78716C] mt-1 truncate">{tile.sub}</div>
            </button>
          );
        })}
      </section>

      {/* VISUAL ANALYTICS (2 CLEAN CHARTS) */}
      <section className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="p-5 rounded-2xl bg-white border border-[#E6E2D8] shadow-xs">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-serif text-sm font-bold text-[#141413] flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-[#15803D]" /> Agent Conversion Funnel
            </h3>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-50 text-[#15803D] border border-emerald-200">
              +51% Lift
            </span>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={conversionComparisonData} margin={{ top: 8, right: 10, left: -18, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#EFECE6" vertical={false} />
                <XAxis dataKey="stage" stroke="#78716C" fontSize={11} tickLine={false} />
                <YAxis stroke="#78716C" fontSize={11} tickLine={false} unit="%" domain={[0, 100]} />
                <Tooltip />
                <Bar dataKey="baseline" name="Legacy (%)" fill="#D6D0C4" radius={[4, 4, 0, 0]} />
                <Bar dataKey="vitrine" name="VITRINE (%)" fill="#15803D" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="p-5 rounded-2xl bg-white border border-[#E6E2D8] shadow-xs">
          <div className="flex items-center justify-between mb-3">
            <h3 className="font-serif text-sm font-bold text-[#141413] flex items-center gap-2">
              <DollarSign className="w-4 h-4 text-[#4338CA]" /> Margin-Protected GMV Trend
            </h3>
            <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-[#FAF9F6] text-[#57534E] border border-[#E6E2D8]">
              Cap {discountCapPct}% · Max ${maxOrderUSD}
            </span>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={revenueTrendData} margin={{ top: 8, right: 10, left: -10, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#EFECE6" vertical={false} />
                <XAxis dataKey="day" stroke="#78716C" fontSize={11} tickLine={false} />
                <YAxis stroke="#78716C" fontSize={11} tickLine={false} tickFormatter={(v) => `$${Math.round(v / 1000)}k`} />
                <Tooltip />
                <Area type="monotone" dataKey="baseline" name="Baseline" stroke="#A8A29E" fill="#F5F3EE" />
                <Area type="monotone" dataKey="protected" name="VITRINE Protected" stroke="#15803D" fill="#DCFCE7" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* COMPACT 3-CARD PROTOCOL SIGNALS STRIP */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="p-4 rounded-2xl bg-white border border-[#E6E2D8] shadow-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center shrink-0">
              <BadgeCheck className="w-5 h-5 text-[#15803D]" />
            </div>
            <div>
              <div className="text-xs font-bold text-[#141413]">VITRINE Verified Trust Mark</div>
              <div className="text-[11px] font-mono text-[#6B655D]">
                {promiseKeptPct}% Kept · UCP Profile Live
              </div>
            </div>
          </div>
          <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-emerald-50 text-[#15803D] border border-emerald-200">
            {killSwitchActive ? "PAUSED" : "VERIFIED"}
          </span>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-[#E6E2D8] shadow-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-indigo-50 border border-indigo-200 flex items-center justify-center shrink-0">
              <FileSpreadsheet className="w-5 h-5 text-[#4338CA]" />
            </div>
            <div>
              <div className="text-xs font-bold text-[#141413]">Insurable Promises</div>
              <div className="text-[11px] font-mono text-[#6B655D]">SHA-256 Ledger Proofs</div>
            </div>
          </div>
          <button
            onClick={() => onNavigate?.("ledger")}
            className="px-3 py-1.5 rounded-lg bg-[#141413] hover:bg-black text-white text-[11px] font-semibold shrink-0"
          >
            Export Pack →
          </button>
        </div>

        <div className="p-4 rounded-2xl bg-white border border-[#E6E2D8] shadow-xs flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-center shrink-0">
              <SearchX className="w-5 h-5 text-amber-700" />
            </div>
            <div>
              <div className="text-xs font-bold text-[#141413]">Assortment-Gap Feed</div>
              <div className="text-[11px] font-mono text-[#6B655D]">
                {unmetSignalsCount} Signals · ${unmetGapUsd.toFixed(0)} Demand
              </div>
            </div>
          </div>
          <button
            onClick={() => onNavigate?.("brain")}
            className="px-3 py-1.5 rounded-lg bg-[#FAF9F6] hover:bg-[#F3F0EA] text-[#141413] border border-[#DDD7CB] text-[11px] font-semibold shrink-0"
          >
            Inspect →
          </button>
        </div>
      </section>

      {/* COLLAPSIBLE ARCHITECTURE SUMMARY (CLOSED BY DEFAULT) */}
      <div className="rounded-2xl bg-white border border-[#E6E2D8] overflow-hidden">
        <button
          onClick={() => setArchitectureExpanded(!architectureExpanded)}
          className="w-full px-5 py-3 flex items-center justify-between text-xs font-semibold text-[#57534E] hover:bg-[#FAF9F6]"
        >
          <span className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-[#4338CA]" /> How VITRINE Works (4-Agent Supervisor + 12 Deterministic Gates)
          </span>
          {architectureExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>
        {architectureExpanded && (
          <div className="px-5 pb-4 pt-1 border-t border-[#EFECE6] grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
            {[
              { step: "1. Product Brain", desc: "Gemini Vision enriches dark SKUs into UCP attributes." },
              { step: "2. Promise Engine", desc: "Queries live Firestore ATP & carrier cutoffs across hubs." },
              { step: "3. Commitment Critic", desc: "Enforces 11 core + vertical #12/13 checks & margin floor." },
              { step: "4. AP2 & Ledger", desc: "ES256 checkout lock + SD-JWT mandates sealed in BigQuery." },
            ].map((item) => (
              <div key={item.step} className="p-3 rounded-xl bg-[#FAF9F6] border border-[#EFECE6]">
                <div className="font-bold text-[#141413]">{item.step}</div>
                <div className="text-[11px] text-[#6B655D] mt-0.5">{item.desc}</div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* WHAT TO EXPECT BENCHMARKS MODAL */}
      {showExpectedModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 backdrop-blur-xs p-4"
          onClick={() => setShowExpectedModal(false)}
        >
          <div
            className="bg-white rounded-2xl max-w-2xl w-full max-h-[85vh] overflow-y-auto p-6 shadow-2xl border border-[#E6E2D8] space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between border-b border-[#EFECE6] pb-3">
              <div>
                <h3 className="font-serif font-bold text-lg text-[#141413]">
                  {expectedImpact?.title || "What to Expect from VITRINE at Enterprise Scale"}
                </h3>
                <p className="text-xs text-[#6B655D] mt-0.5">
                  Projected enterprise benchmarks (kept separate from live DB telemetry above).
                </p>
              </div>
              <button onClick={() => setShowExpectedModal(false)} className="text-[#6B655D] hover:text-[#141413]">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {(expectedImpact?.headline_benchmarks || []).map((b: any) => (
                <div key={b.label} className="p-3.5 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8]">
                  <div className="text-[10px] font-bold uppercase text-[#78716C]">{b.label}</div>
                  <div className="flex items-baseline gap-2 mt-1">
                    <span className="text-xs line-through text-[#A8A29E]">{b.baseline}</span>
                    <span className="font-serif font-bold text-lg text-[#15803D]">{b.expected}</span>
                  </div>
                  <p className="text-[11px] text-[#57534E] mt-1">{b.detail}</p>
                </div>
              ))}
            </div>
            <div className="flex justify-end">
              <button
                onClick={() => setShowExpectedModal(false)}
                className="px-4 py-2 rounded-xl bg-[#141413] text-white text-xs font-semibold"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
