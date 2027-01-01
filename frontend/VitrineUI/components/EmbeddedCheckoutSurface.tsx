import React, { useEffect, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Fingerprint,
  Loader2,
  Play,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
  Lock,
} from "lucide-react";
import { api, PipelineStageEvent } from "../api";

const STAGE_ORDER: Array<{ id: string; defaultLabel: string }> = [
  { id: "INPUT_CAPTURED", defaultLabel: "Parse Moment Constraints" },
  { id: "TRUST_SCREENING", defaultLabel: "Buyer Trust Sentinel Screen" },
  { id: "UCP_DISCOVERY", defaultLabel: "UCP Catalog & Mandate Prep" },
  { id: "AGENT_EXECUTION", defaultLabel: "VITRINE Commerce Agents" },
  { id: "DETERMINISTIC_GATE", defaultLabel: "11+ Policy Gate Check" },
  { id: "UCP_PRICE_LOCK", defaultLabel: "Verified Lock · Ready to Sign" },
];

const EMBED_PRESETS = [
  {
    preset: "fashion_reel_screenshot",
    label: "Runway Silk Blouse",
    fullPrompt:
      "Find and purchase a 100% Mulberry silk blouse with French cuffs for delivery to pincode 98101 tomorrow before 4 PM, with a total budget under $150.",
    wardrobeTag: "Wardrobe applied: Size M · Ivory Mulberry Silk · Fit ≥ 65%",
    accent: "hover:bg-emerald-50 hover:border-[#15803D]",
    sparkle: true,
  },
  {
    preset: "laptop_desk_photo",
    label: "100W GaN Charger",
    fullPrompt:
      "Find a compact 100W+ GaN USB-C PD charger compatible with MacBook Pro 16 under $90, delivered to pincode 98101 within 48 hours with 12-month warranty.",
    wardrobeTag: "Device Profile: MacBook Pro 16 · USB-C PD ≥ 100W",
    accent: "hover:bg-indigo-50 hover:border-[#4338CA]",
    sparkle: false,
  },
  {
    preset: "recipe_reel_screenshot",
    label: "GF Truffle Pasta",
    fullPrompt:
      "Order a fresh gluten-free black truffle pasta kit for dinner tonight under $40 in a 2-hour cold-chain delivery slot to pincode 98101.",
    wardrobeTag: "Dietary Profile: Gluten-Free · Nut-Free · 2h Cold-Chain",
    accent: "hover:bg-emerald-50 hover:border-[#15803D]",
    sparkle: false,
  },
];

const EMBED_PRE_SEAL_CHIPS = ["Ask for 10% off", "Try 35% discount", "Fabric & care?", "Deliver to 94105"];
const EMBED_POST_SEAL_CHIPS = [
  "What are the fabric & care instructions?",
  "When is my delivery window & carrier?",
  "What is the return policy?",
];

/**
 * UCP `embedded` Transport Micro-Widget (/embed/checkout/:checkout_id) — Option 1 Light Editorial Theme.
 */
export const EmbeddedCheckoutWidget: React.FC<{ checkoutId: string }> = ({ checkoutId }) => {
  const [data, setData] = useState<any | null>(null);
  const [signing, setSigning] = useState(false);
  const [settled, setSettled] = useState<any | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api
      .getUCPCheckout(checkoutId)
      .then((res) => {
        setData(res);
        window.parent?.postMessage({ type: "ucp.embedded.ready", checkout_id: checkoutId }, "*");
      })
      .catch((e) => setErr(e.message));
  }, [checkoutId]);

  const handleConfirm = async () => {
    setSigning(true);
    setErr(null);
    try {
      const res = await api.signAndCompleteUCPCheckout(checkoutId, {
        authorization_channel: "device_biometric",
        attack_mode: "none",
      });
      setSettled(res);
      window.parent?.postMessage(
        {
          type: "ucp.embedded.completed",
          checkout_id: checkoutId,
          order_id: res.checkout?.order?.id,
          total_usd: res.ledger_record?.total_amount,
          ledger_hash: res.ledger_record?.current_hash,
        },
        "*"
      );
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setSigning(false);
    }
  };

  if (err) {
    return (
      <div className="min-h-screen bg-[#FAF9F6] text-rose-700 p-4 font-mono text-xs flex items-center justify-center">
        UCP Embedded Error: {err}
      </div>
    );
  }
  if (!data) {
    return (
      <div className="min-h-screen bg-[#FAF9F6] text-[#6B655D] p-4 font-mono text-xs flex items-center justify-center gap-2">
        <Loader2 className="w-4 h-4 animate-spin text-[#4338CA]" /> Loading UCP Embedded Checkout…
      </div>
    );
  }

  const checkout = data.checkout;
  const fp = data.vitrine_context?.final_promise || {};
  const gate = data.vitrine_context?.gate_result || {};
  const runtime = data.vitrine_context?.orchestration_runtime;
  const sku = fp.sku || checkout?.line_items?.[0]?.item?.id;
  const totalMinor = checkout?.totals?.find((t: any) => t.type === "total")?.amount || 0;

  return (
    <div className="min-h-screen bg-[#FAF9F6] text-[#141413] p-4 flex flex-col justify-between font-sans">
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-indigo-50 text-[#4338CA] border border-indigo-200">
            UCP EMBEDDED · {runtime === "vertex_ai_agent_engine" ? "VITRINE MULTI-AGENT" : "INSTANT"}
          </span>
          <span className="text-[10px] font-mono text-[#15803D] font-bold flex items-center gap-1">
            <ShieldCheck className="w-3.5 h-3.5" /> {gate.passed_count || 12}/{gate.total_conditions || 12} Gates
          </span>
        </div>

        <div className="rounded-2xl bg-white border border-[#E6E2D8] overflow-hidden shadow-xs">
          {sku && (
            <div className="h-32 bg-[#F7F5F0] border-b border-[#EFECE6] flex items-center justify-center">
              <img
                src={api.getProductImageUrl(undefined, sku)}
                alt={fp.product_title || sku}
                className="h-full w-full object-contain p-2"
              />
            </div>
          )}
          <div className="p-3.5 space-y-1.5">
            <div className="flex items-start justify-between gap-2">
              <div>
                <span className="text-[10px] font-mono text-[#6B655D]">{sku}</span>
                <h2 className="font-serif text-sm font-bold text-[#141413]">
                  {fp.product_title || checkout?.line_items?.[0]?.item?.title}
                </h2>
              </div>
              <span className="text-lg font-bold font-mono text-[#15803D]">
                ${(totalMinor / 100).toFixed(2)}
              </span>
            </div>
            <div className="text-[11px] font-mono text-[#57534E]">
              {fp.fulfilment_node_id || "DC-NORTH"} · {fp.carrier_id || "FedEx-Express"} · Margin {fp.realized_margin_pct ?? "—"}%
            </div>
            <div className="text-[10px] font-mono text-[#4338CA] truncate">
              ES256 Lock: {checkout?.ap2?.merchant_authorization}
            </div>
          </div>
        </div>

        {settled?.ok && (
          <div className="p-3 rounded-xl bg-emerald-50 border border-emerald-300 font-mono text-[11px] space-y-0.5">
            <div className="text-[#15803D] font-bold flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4" /> Settled · {settled.checkout?.order?.id}
            </div>
            <div className="text-[#44403C] truncate">SHA-256: {settled.ledger_record?.current_hash}</div>
          </div>
        )}
      </div>

      <button
        onClick={handleConfirm}
        disabled={signing || Boolean(settled?.ok)}
        className="w-full py-3 rounded-xl bg-[#15803D] hover:bg-[#166534] disabled:opacity-50 text-white font-bold text-xs flex items-center justify-center gap-2 shadow-xs mt-3"
      >
        <Fingerprint className="w-4 h-4" />
        {settled?.ok ? "Committed Inside Host Surface" : signing ? "Signing AP2 Mandates…" : "1-Tap AP2 Confirm (Stay in App)"}
      </button>
    </div>
  );
};

interface EmbedTurn {
  id: string;
  userPrompt: string;
  wardrobeBadge?: string | null;
  isFollowup: boolean;
  stages: Record<string, PipelineStageEvent>;
  running: boolean;
  elapsedSec: number;
  startedAt: number;
  result?: any | null;
  errorMsg?: string | null;
  showStages: boolean;
}

/**
 * Host Moment Simulator (/embed-demo) — Option 1 Light Editorial Theme.
 * Full parity with /shopper: full natural-language prompts + wardrobe context, live 6-stage SSE pipeline,
 * same-session multi-turn negotiation, post-order read-only concierge Q&A, and live embedded UCP checkout.
 */
export const HostMomentSimulator: React.FC = () => {
  const [checkoutId, setCheckoutId] = useState<string | null>(() => {
    const p = new URLSearchParams(window.location.search);
    return p.get("checkout_id");
  });
  const [executionMode, setExecutionMode] = useState<"live_multi_agent" | "fast_deterministic">("live_multi_agent");
  const [isRunning, setIsRunning] = useState(false);
  const [promptInput, setPromptInput] = useState("");
  const [turns, setTurns] = useState<EmbedTurn[]>([]);
  const [agentSessionId, setAgentSessionId] = useState<string | null>(null);
  const [activeSku, setActiveSku] = useState<string | null>(null);
  const [sealedOrder, setSealedOrder] = useState<{ orderId: string; totalUsd?: number } | null>(null);
  const [events, setEvents] = useState<any[]>([]);
  const [showLog, setShowLog] = useState(true);
  const fileRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onMsg = (ev: MessageEvent) => {
      if (ev.data && typeof ev.data === "object" && String(ev.data.type || "").startsWith("ucp.embedded.")) {
        setEvents((prev) => [{ ts: new Date().toLocaleTimeString(), ...ev.data }, ...prev]);
        if (ev.data.type === "ucp.embedded.completed") {
          setSealedOrder({
            orderId: ev.data.order_id || "SEALED",
            totalUsd: ev.data.total_usd,
          });
        }
      }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, []);

  useEffect(() => {
    if (!isRunning) return;
    const id = window.setInterval(() => {
      setTurns((prev) =>
        prev.map((t) => (t.running ? { ...t, elapsedSec: Math.max(1, Math.round((Date.now() - t.startedAt) / 1000)) } : t))
      );
    }, 500);
    return () => window.clearInterval(id);
  }, [isRunning]);

  const isOrderSealed = Boolean(sealedOrder);

  const runEmbedTurn = async (opts: { preset?: string; prompt?: string; wardrobeBadge?: string | null; forceNew?: boolean }) => {
    const presetMeta = EMBED_PRESETS.find((p) => p.preset === opts.preset);
    const text = (opts.prompt ?? promptInput).trim();
    const label = text || presetMeta?.fullPrompt || "";
    if (!label) return;

    const startingFresh = Boolean(opts.forceNew);
    if (startingFresh) {
      setSealedOrder(null);
      setCheckoutId(null);
      setAgentSessionId(null);
      setActiveSku(null);
    }

    const sealedNow = !startingFresh && isOrderSealed;
    const isFollowup = Boolean(!startingFresh && turns.length > 0 && (agentSessionId || activeSku));
    const turnId = `emb-${Date.now()}`;
    const newTurn: EmbedTurn = {
      id: turnId,
      userPrompt: label,
      wardrobeBadge: opts.wardrobeBadge ?? presetMeta?.wardrobeTag ?? null,
      isFollowup,
      stages: {},
      running: true,
      elapsedSec: 0,
      startedAt: Date.now(),
      showStages: true,
    };

    setTurns((prev) => (startingFresh ? [newTurn] : [...prev, newTurn]));
    setPromptInput("");
    setIsRunning(true);

    try {
      const res = await api.executeMomentStream(
        {
          prompt: label,
          preset_moment: opts.preset,
          apply_wardrobe: true,
          execution_mode: executionMode,
          channel: "EMBEDDED",
          agent_session_id: isFollowup ? agentSessionId || undefined : undefined,
          active_sku: isFollowup ? activeSku || undefined : undefined,
          active_checkout_id: isFollowup ? checkoutId || undefined : undefined,
          is_followup: isFollowup,
          is_order_sealed: sealedNow,
          sealed_commitment_id: sealedNow ? sealedOrder?.orderId : undefined,
          sealed_total_amount: sealedNow ? sealedOrder?.totalUsd : undefined,
        },
        (ev) => {
          if (ev.agent_session_id) setAgentSessionId(ev.agent_session_id);
          setTurns((prev) =>
            prev.map((t) => (t.id === turnId ? { ...t, stages: { ...t.stages, [ev.stage_id]: ev } } : t))
          );
        }
      );

      if (res.agent_session_id) setAgentSessionId(res.agent_session_id);
      const rSku = res.vitrine_context?.final_promise?.sku || res.chosen_sku;
      if (rSku && !sealedNow) setActiveSku(rSku);

      if (res.ok && res.checkout?.id && !res.is_qa_only && !sealedNow) {
        setCheckoutId(res.checkout.id);
        setEvents((prev) => [
          {
            ts: new Date().toLocaleTimeString(),
            type: isFollowup ? "host.session.renegotiated" : "host.moment.triggered",
            runtime: res.orchestration_runtime,
            session_id: res.agent_session_id,
            checkout_id: res.checkout.id,
            latency_ms: res.moment_latency_ms,
          },
          ...prev,
        ]);
      } else if (res.error) {
        setEvents((prev) => [
          { ts: new Date().toLocaleTimeString(), type: "vitrine.gate.blocked", error: res.error.message },
          ...prev,
        ]);
      }

      setTurns((prev) =>
        prev.map((t) =>
          t.id === turnId
            ? {
                ...t,
                running: false,
                elapsedSec: Math.max(1, Math.round((res.moment_latency_ms || Date.now() - t.startedAt) / 1000)),
                result: res,
                errorMsg: !res.ok ? res.error?.message : null,
                showStages: !res.ok,
              }
            : t
        )
      );
    } catch (e: any) {
      setTurns((prev) =>
        prev.map((t) => (t.id === turnId ? { ...t, running: false, errorMsg: e.message } : t))
      );
    } finally {
      setIsRunning(false);
    }
  };

  const handlePhotoUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsRunning(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("prompt", promptInput || "Match this product photo");
      fd.append("input_mode", "photo");
      const parsed = await api.parseMomentImage(fd);
      await runEmbedTurn({ prompt: parsed?.parsed_constraints?.search_query || file.name, forceNew: true });
    } finally {
      setIsRunning(false);
      e.target.value = "";
    }
  };

  const resetAll = () => {
    setTurns([]);
    setCheckoutId(null);
    setAgentSessionId(null);
    setActiveSku(null);
    setSealedOrder(null);
    setEvents([]);
  };

  return (
    <div className="min-h-screen bg-[#F8F7F4] text-[#141413] p-4 sm:p-6 font-sans antialiased">
      <div className="max-w-6xl mx-auto space-y-5">
        {/* Clean Editorial Top Bar */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 bg-white border border-[#E6E2D8] rounded-2xl px-5 py-3.5 shadow-xs">
          <div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-indigo-50 text-[#4338CA] border border-indigo-200 uppercase">
                UCP Embedded Transport
              </span>
              {agentSessionId && (
                <span className="text-[10px] font-mono text-[#6B655D]">
                  Session: {agentSessionId.slice(0, 12)}…
                </span>
              )}
            </div>
            <h1 className="font-serif text-lg font-bold text-[#141413] mt-0.5">
              Embedded Commerce Surface Simulator
            </h1>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg bg-[#F5F3EE] border border-[#E2DDD2] p-0.5 text-xs font-semibold">
              <button
                onClick={() => setExecutionMode("live_multi_agent")}
                disabled={isRunning}
                className={`px-2.5 py-1 rounded-md transition-all ${
                  executionMode === "live_multi_agent" ? "bg-[#4338CA] text-white shadow-xs" : "text-[#57534E]"
                }`}
              >
                VITRINE Multi-Agent
              </button>
              <button
                onClick={() => setExecutionMode("fast_deterministic")}
                disabled={isRunning}
                className={`px-2.5 py-1 rounded-md transition-all ${
                  executionMode === "fast_deterministic" ? "bg-[#15803D] text-white shadow-xs" : "text-[#57534E]"
                }`}
              >
                Instant Mode
              </button>
            </div>
            {turns.length > 0 && (
              <button
                onClick={resetAll}
                className="p-2 rounded-lg bg-[#F5F3EE] hover:bg-[#EAE5DC] text-[#57534E] border border-[#E2DDD2]"
                title="Reset Session"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            )}
            <a href="/shopper" className="px-3 py-1.5 rounded-lg bg-white border border-[#DDD7CB] text-xs font-semibold text-[#141413] hover:bg-[#F5F3EE]">
              Shopper View
            </a>
            <a href="/" className="px-3 py-1.5 rounded-lg bg-[#141413] text-white text-xs font-semibold hover:bg-black">
              Console
            </a>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
          {/* Left: Simulated Host App + Live Multi-Turn Pipeline Feed */}
          <div className="lg:col-span-7 space-y-4">
            {/* Host Moment Trigger Card */}
            <div className="bg-white border border-[#E6E2D8] rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-xl bg-[#F5F3EE] border border-[#E6E2D8] flex items-center justify-center">
                    <Play className="w-4 h-4 text-[#15803D] ml-0.5" />
                  </div>
                  <div>
                    <h2 className="font-serif font-bold text-sm text-[#141413]">Host Moment Trigger (YouTube · Gemini · Search)</h2>
                    <p className="text-[11px] text-[#6B655D]">Launch a preset, type a query, or upload a photo — then negotiate in the same session.</p>
                  </div>
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                {EMBED_PRESETS.map((p) => (
                  <button
                    key={p.preset}
                    onClick={() =>
                      runEmbedTurn({
                        preset: p.preset,
                        prompt: p.fullPrompt,
                        wardrobeBadge: p.wardrobeTag,
                        forceNew: true,
                      })
                    }
                    disabled={isRunning}
                    className={`px-3 py-2 rounded-xl bg-[#FAF9F6] border border-[#DDD7CB] text-xs font-semibold text-[#141413] flex items-center gap-1.5 cursor-pointer ${p.accent}`}
                  >
                    {p.sparkle && <Sparkles className="w-3.5 h-3.5 text-[#15803D]" />}
                    {p.label}
                  </button>
                ))}
                {isOrderSealed && (
                  <button
                    onClick={resetAll}
                    className="px-3 py-2 rounded-xl bg-[#141413] hover:bg-black text-white text-xs font-semibold cursor-pointer"
                  >
                    + Start New Order
                  </button>
                )}
              </div>

              {isOrderSealed && (
                <div className="px-3 py-2 rounded-xl bg-emerald-50 border border-emerald-200 text-[#15803D] text-xs font-semibold flex items-center justify-between">
                  <span className="flex items-center gap-1.5">
                    <CheckCircle2 className="w-4 h-4 shrink-0" />
                    Order {sealedOrder?.orderId} Sealed — Commercial Terms Locked (Post-Order Q&A Open)
                  </span>
                </div>
              )}

              {/* Prompt / Follow-up Negotiate Input */}
              <div className="space-y-2">
                {turns.length > 0 && !isRunning && (
                  <div className="flex flex-wrap gap-1.5">
                    {(isOrderSealed ? EMBED_POST_SEAL_CHIPS : EMBED_PRE_SEAL_CHIPS).map((q) => (
                      <button
                        key={q}
                        onClick={() => runEmbedTurn({ prompt: q })}
                        className="text-[10px] font-semibold px-2.5 py-1 rounded-full bg-[#F5F3EE] hover:bg-[#EAE5DC] text-[#292524] border border-[#E2DDD2] cursor-pointer"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                )}
                <div className="flex items-center gap-1.5 bg-[#FAF9F6] border border-[#DDD7CB] focus-within:border-[#15803D] rounded-xl p-1">
                  <input ref={fileRef} type="file" accept="image/*" onChange={handlePhotoUpload} className="hidden" />
                  {!isOrderSealed && (
                    <button
                      onClick={() => fileRef.current?.click()}
                      disabled={isRunning}
                      className="p-2 rounded-lg text-[#57534E] hover:bg-white hover:text-[#141413]"
                      title="Upload product photo"
                    >
                      <Camera className="w-4 h-4" />
                    </button>
                  )}
                  <input
                    type="text"
                    value={promptInput}
                    onChange={(e) => setPromptInput(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && !isRunning && runEmbedTurn({})}
                    placeholder={
                      isOrderSealed
                        ? "Ask post-order care, delivery, or return questions..."
                        : turns.length > 0
                        ? "Follow up in same session (e.g., 'Can I get 10% off?')"
                        : "Enter a shopper moment prompt..."
                    }
                    className="flex-1 bg-transparent text-xs text-[#141413] placeholder-[#8C857B] focus:outline-none px-1.5"
                  />
                  <button
                    onClick={() => runEmbedTurn({})}
                    disabled={isRunning || !promptInput.trim()}
                    className="px-3 py-2 rounded-lg bg-[#141413] hover:bg-black text-white text-xs font-semibold disabled:opacity-40 flex items-center gap-1"
                  >
                    <Send className="w-3.5 h-3.5" /> {turns.length > 0 ? "Ask" : "Run"}
                  </button>
                </div>
              </div>
            </div>

            {/* Live Pipeline & Session Thread */}
            {turns.length > 0 && (
              <div className="bg-white border border-[#E6E2D8] rounded-2xl p-4 shadow-xs space-y-3 max-h-[340px] overflow-y-auto">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#78716C]">
                  Live Session Thread ({turns.length} {turns.length === 1 ? "Turn" : "Turns"})
                </div>
                {turns.map((turn, idx) => (
                  <div key={turn.id} className="p-3 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8] space-y-2">
                    <div className="flex items-start justify-between gap-2 text-[11px]">
                      <div className="space-y-1">
                        <span className="font-bold text-[#141413] leading-snug block">
                          #{idx + 1}: "{turn.userPrompt}"
                        </span>
                        {turn.wardrobeBadge && (
                          <span className="inline-block text-[10px] font-mono text-[#15803D] bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-md">
                            ✦ {turn.wardrobeBadge}
                          </span>
                        )}
                      </div>
                      <button
                        onClick={() =>
                          setTurns((prev) =>
                            prev.map((t) => (t.id === turn.id ? { ...t, showStages: !t.showStages } : t))
                          )
                        }
                        className="text-[10px] font-mono text-[#6B655D] flex items-center gap-1 shrink-0"
                      >
                        <Clock className="w-3 h-3" /> {turn.elapsedSec}s
                        {turn.showStages ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                      </button>
                    </div>

                    {turn.showStages && (
                      <div className="space-y-1.5 pt-1 border-t border-[#EFECE6]">
                        {STAGE_ORDER.map((st) => {
                          const ev = turn.stages[st.id];
                          const status = ev?.status || (turn.running ? "pending" : "skipped");
                          return (
                            <div key={st.id} className="flex items-center gap-2 text-[10px]">
                              {status === "running" ? (
                                <Loader2 className="w-3 h-3 text-[#4338CA] animate-spin shrink-0" />
                              ) : status === "done" || status === "awaiting_sign" ? (
                                <CheckCircle2 className="w-3 h-3 text-[#15803D] shrink-0" />
                              ) : status === "blocked" ? (
                                <ShieldAlert className="w-3 h-3 text-rose-600 shrink-0" />
                              ) : (
                                <span className="w-2.5 h-2.5 rounded-full border border-[#D6D0C4] shrink-0" />
                              )}
                              <span className={status === "blocked" ? "text-rose-700 font-semibold" : "text-[#292524]"}>
                                {ev?.label || st.defaultLabel}
                              </span>
                              {ev?.detail && <span className="text-[#78716C] truncate">— {ev.detail}</span>}
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {turn.result?.qa_reply && (
                      <div className="text-[11px] text-[#292524] bg-white p-2 rounded-lg border border-[#E6E2D8]">
                        {turn.result.qa_reply}
                      </div>
                    )}
                    {turn.errorMsg && (
                      <div className="text-[11px] text-rose-700 bg-rose-50 p-2 rounded-lg border border-rose-200">
                        {turn.errorMsg}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Collapsible postMessage Log */}
            <div className="bg-white border border-[#E6E2D8] rounded-2xl p-4 shadow-xs space-y-2">
              <button
                onClick={() => setShowLog(!showLog)}
                className="w-full flex items-center justify-between text-xs font-semibold text-[#141413]"
              >
                <span className="flex items-center gap-2">
                  <Terminal className="w-4 h-4 text-[#15803D]" />
                  Host ↔ VITRINE Embedded postMessage Log ({events.length})
                </span>
                {showLog ? <ChevronUp className="w-4 h-4 text-[#6B655D]" /> : <ChevronDown className="w-4 h-4 text-[#6B655D]" />}
              </button>
              {showLog && (
                <div className="space-y-1.5 max-h-32 overflow-y-auto font-mono text-[10px]">
                  {events.length === 0 ? (
                    <span className="text-[#8C857B]">Trigger a moment to stream real UCP embedded lifecycle events…</span>
                  ) : (
                    events.map((e, i) => (
                      <div key={i} className="text-[#15803D] bg-[#FAF9F6] px-2.5 py-1.5 rounded-lg border border-[#EFECE6] truncate">
                        [{e.ts}] {JSON.stringify(e)}
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          </div>

          {/* Right: Live Embedded VITRINE Checkout Frame */}
          <div className="lg:col-span-5 bg-white border border-[#E6E2D8] rounded-2xl p-4 shadow-xs flex flex-col">
            <div className="flex items-center justify-between mb-2.5">
              <span className="text-[11px] font-mono text-[#4338CA] font-bold flex items-center gap-1.5">
                <Lock className="w-3.5 h-3.5" /> /embed/checkout/{checkoutId || "awaiting-moment"}
              </span>
              {isRunning && <Loader2 className="w-3.5 h-3.5 text-[#4338CA] animate-spin" />}
            </div>
            {checkoutId ? (
              <iframe
                key={checkoutId}
                src={`/embed/checkout/${checkoutId}`}
                title="VITRINE Embedded UCP Checkout"
                className="w-full h-[460px] rounded-xl border border-[#E6E2D8] bg-[#FAF9F6]"
              />
            ) : (
              <div className="flex-1 min-h-[460px] rounded-xl border border-dashed border-[#D6D0C4] bg-[#FAF9F6] flex flex-col items-center justify-center text-xs text-[#6B655D] text-center p-6 gap-2">
                <ShieldCheck className="w-8 h-8 text-[#A8A29E]" />
                <span>Select or enter a Host Moment on the left to mount VITRINE's ES256-locked Embedded Checkout here.</span>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
