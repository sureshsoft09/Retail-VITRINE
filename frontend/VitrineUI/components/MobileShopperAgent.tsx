import React, { useEffect, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Fingerprint,
  Image as ImageIcon,
  Loader2,
  Mic,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  ExternalLink,
  RefreshCw,
  Cpu,
  MessageSquare,
  Lock,
} from "lucide-react";
import { api, PipelineStageEvent } from "../api";

interface ThreadTurn {
  id: string;
  userPrompt: string;
  inputMode: "text" | "voice" | "screenshot" | "photo";
  imagePreview?: string | null;
  presetLabel?: string;
  wardrobeBadge?: string | null;
  isFollowup: boolean;
  executionMode: "live_multi_agent" | "fast_deterministic";
  stages: Record<string, PipelineStageEvent>;
  running: boolean;
  startedAt: number;
  elapsedSec: number;
  result?: any | null;
  errorMsg?: string | null;
  showStages: boolean;
  showAgents: boolean;
  showGates: boolean;
}

const STAGE_ORDER: Array<{ id: string; defaultLabel: string }> = [
  { id: "INPUT_CAPTURED", defaultLabel: "Parse Input & Wardrobe Constraints" },
  { id: "TRUST_SCREENING", defaultLabel: "Buyer Trust Sentinel Screen" },
  { id: "UCP_DISCOVERY", defaultLabel: "UCP 2026-08-25 Catalog & Mandate Prep" },
  { id: "AGENT_EXECUTION", defaultLabel: "VITRINE Commerce Agents (4 Sub-Agents)" },
  { id: "DETERMINISTIC_GATE", defaultLabel: "11+ Deterministic Policy Gate Verification" },
  { id: "UCP_PRICE_LOCK", defaultLabel: "Verified Price Lock · Waiting for AP2 Sign" },
];

const QUICK_FOLLOWUPS = [
  "Can you give me 10% off?",
  "Can I get 35% discount?",
  "What is the fabric & care?",
  "Deliver to 94105 instead",
];

const POST_ORDER_FOLLOWUPS = [
  "What are the fabric & care instructions?",
  "When is my delivery window & carrier?",
  "What is the return policy?",
];

const SHOPPER_PRESETS = [
  {
    preset: "fashion_reel_screenshot",
    mode: "screenshot" as const,
    title: "Runway Ivory Silk Blouse",
    sub: "Apparel · 100% Mulberry Silk · Fit Assurance #12",
    badge: "Apparel",
    fullPrompt:
      "Find and purchase a 100% Mulberry silk blouse with French cuffs for delivery to pincode 98101 tomorrow before 4 PM, with a total budget under $150.",
    wardrobeTag: "Wardrobe applied: Size M · Prefers Ivory & Mulberry Silk · Fit ≥ 65%",
    icon: ImageIcon,
  },
  {
    preset: "laptop_desk_photo",
    mode: "photo" as const,
    title: "100W GaN Charger for MacBook Pro",
    sub: "Electronics · Hardware Compatibility & Warranty #12–13",
    badge: "Electronics",
    fullPrompt:
      "Find a compact 100W+ GaN USB-C PD charger compatible with MacBook Pro 16 under $90, delivered to pincode 98101 within 48 hours with 12-month warranty.",
    wardrobeTag: "Device Profile: MacBook Pro 16 · USB-C PD ≥ 100W · 12m+ Warranty",
    icon: Camera,
  },
  {
    preset: "recipe_reel_screenshot",
    mode: "screenshot" as const,
    title: "Gluten-Free Truffle Pasta Kit",
    sub: "Q-Commerce · Freshness Block → Auto-Substitute",
    badge: "Grocery",
    fullPrompt:
      "Order a fresh gluten-free black truffle pasta kit for dinner tonight under $40 in a 2-hour cold-chain delivery slot to pincode 98101.",
    wardrobeTag: "Dietary Profile: Gluten-Free · Nut-Free · 2h Cold-Chain",
    icon: Sparkles,
  },
];

/**
 * Standalone Mobile Shopper Agent (/shopper) — Option 1 Modern Light Editorial Theme.
 * - Full conversational thread keeping every user input, photo thumbnail, and agent response visible.
 * - Real-time SSE 6-stage pipeline tracker (Trust -> UCP -> Agent Engine -> 12-Gate -> Waiting for Sign).
 * - True multi-turn same-session follow-up negotiation (`agent_session_id` reused on Vertex AI Agent Engine).
 */
export const MobileShopperAgent: React.FC = () => {
  const [prompt, setPrompt] = useState("");
  const [inputMode, setInputMode] = useState<"text" | "voice" | "screenshot" | "photo">("text");
  const [executionMode, setExecutionMode] = useState<"live_multi_agent" | "fast_deterministic">("live_multi_agent");
  const [applyWardrobe, setApplyWardrobe] = useState(true);
  const [wardrobe, setWardrobe] = useState<any | null>(null);
  const [showWardrobeModal, setShowWardrobeModal] = useState(false);

  const [isListening, setIsListening] = useState(false);
  const [isRunning, setIsRunning] = useState(false);
  const [turns, setTurns] = useState<ThreadTurn[]>([]);
  const [agentSessionId, setAgentSessionId] = useState<string | null>(null);
  const [activeSku, setActiveSku] = useState<string | null>(null);
  const [activeCheckout, setActiveCheckout] = useState<any | null>(null);
  const [activeVitrineCtx, setActiveVitrineCtx] = useState<any | null>(null);

  // Biometric AP2 Confirm Sheet
  const [showSignSheet, setShowSignSheet] = useState(false);
  const [attackMode, setAttackMode] = useState<"none" | "tamper" | "forged" | "replay">("none");
  const [authChannel, setAuthChannel] = useState<"device_biometric" | "voice">("device_biometric");
  const [signing, setSigning] = useState(false);
  const [settlementResult, setSettlementResult] = useState<any | null>(null);
  const [signError, setSignError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    api.getShopperWardrobe("demo-shopper").then(setWardrobe).catch(() => {});
  }, []);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [turns, settlementResult]);

  // Live 1-second timer for whichever turn is currently running
  useEffect(() => {
    if (!isRunning) return;
    const id = window.setInterval(() => {
      setTurns((prev) =>
        prev.map((t) => (t.running ? { ...t, elapsedSec: Math.max(1, Math.round((Date.now() - t.startedAt) / 1000)) } : t))
      );
    }, 500);
    return () => window.clearInterval(id);
  }, [isRunning]);

  const updateTurn = (turnId: string, updater: (t: ThreadTurn) => ThreadTurn) => {
    setTurns((prev) => prev.map((t) => (t.id === turnId ? updater(t) : t)));
  };

  const buildConversationSummary = () =>
    turns
      .slice(-4)
      .map((t) => {
        const fp = t.result?.vitrine_context?.final_promise;
        const ans = t.result?.qa_reply || t.result?.vitrine_context?.message || t.errorMsg || "";
        return `User: "${t.userPrompt}" -> SKU: ${fp?.sku || t.result?.chosen_sku || "n/a"}, Total: $${fp?.order_total ?? "?"}, Result: ${ans.slice(0, 140)}`;
      })
      .join(" | ");

  const isOrderSealed = Boolean(settlementResult?.ok);
  const sealedCommitmentId =
    settlementResult?.ledger_record?.commitment_id || settlementResult?.checkout?.order?.id || undefined;
  const sealedTotalUsd =
    settlementResult?.ledger_record?.total_amount ??
    (activeCheckout?.totals?.find((t: any) => t.type === "total")?.amount
      ? Number(activeCheckout.totals.find((t: any) => t.type === "total").amount) / 100
      : undefined);

  const runMomentTurn = async (opts: {
    overridePrompt?: string;
    mode?: "text" | "voice" | "screenshot" | "photo";
    preset?: string;
    presetLabel?: string;
    wardrobeBadge?: string | null;
    imagePreview?: string | null;
    forceNewSession?: boolean;
  }) => {
    const presetMeta = SHOPPER_PRESETS.find((p) => p.preset === opts.preset);
    const rawPrompt = (opts.overridePrompt ?? prompt).trim();
    const displayPrompt = rawPrompt || presetMeta?.fullPrompt || opts.presetLabel || "";
    if (!displayPrompt && !opts.preset) return;

    const effectiveWardrobeBadge =
      opts.wardrobeBadge !== undefined
        ? opts.wardrobeBadge
        : applyWardrobe && presetMeta
        ? presetMeta.wardrobeTag
        : applyWardrobe && wardrobe?.preferred_size && turns.length === 0
        ? `Wardrobe applied: Size ${wardrobe.preferred_size}`
        : null;

    const isFollowup = Boolean(!opts.forceNewSession && turns.length > 0 && (agentSessionId || activeSku));
    const turnId = `turn-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
    const usedMode = opts.mode ?? inputMode;

    const newTurn: ThreadTurn = {
      id: turnId,
      userPrompt: displayPrompt,
      inputMode: usedMode,
      imagePreview: opts.imagePreview || null,
      presetLabel: opts.presetLabel,
      wardrobeBadge: effectiveWardrobeBadge,
      isFollowup,
      executionMode,
      stages: {},
      running: true,
      startedAt: Date.now(),
      elapsedSec: 0,
      showStages: true,
      showAgents: false,
      showGates: false,
    };

    setTurns((prev) => (opts.forceNewSession ? [newTurn] : [...prev, newTurn]));
    setPrompt("");
    setIsRunning(true);
    setSignError(null);
    if (!isFollowup && !isOrderSealed) {
      setSettlementResult(null);
      setActiveCheckout(null);
      setActiveVitrineCtx(null);
    }

    try {
      const res = await api.executeMomentStream(
        {
          prompt: rawPrompt || displayPrompt,
          input_mode: usedMode,
          preset_moment: opts.preset,
          apply_wardrobe: applyWardrobe,
          user_id: "demo-shopper",
          execution_mode: executionMode,
          channel: "SHOPPER",
          agent_session_id: isFollowup ? agentSessionId || undefined : undefined,
          active_sku: isFollowup ? activeSku || undefined : undefined,
          active_checkout_id: isFollowup ? activeCheckout?.id || undefined : undefined,
          is_followup: isFollowup,
          is_order_sealed: isOrderSealed && !opts.forceNewSession,
          sealed_commitment_id: isOrderSealed ? sealedCommitmentId : undefined,
          sealed_total_amount: isOrderSealed ? sealedTotalUsd : undefined,
          conversation_summary: isFollowup ? buildConversationSummary() : undefined,
        },
        (stageEv) => {
          if (stageEv.agent_session_id) setAgentSessionId(stageEv.agent_session_id);
          updateTurn(turnId, (t) => ({
            ...t,
            stages: { ...t.stages, [stageEv.stage_id]: stageEv },
          }));
        }
      );

      if (res.agent_session_id) setAgentSessionId(res.agent_session_id);
      const resolvedSku = res.vitrine_context?.final_promise?.sku || res.chosen_sku;
      if (resolvedSku && !isOrderSealed) setActiveSku(resolvedSku);
      // Only update active checkout when it's a real commercial turn AND the order is not already sealed!
      if (res.ok && res.checkout && !res.is_qa_only && !isOrderSealed) {
        setActiveCheckout(res.checkout);
        setActiveVitrineCtx(res.vitrine_context || null);
        setSettlementResult(null);
      }

      updateTurn(turnId, (t) => ({
        ...t,
        running: false,
        elapsedSec: Math.max(1, Math.round((res.moment_latency_ms || Date.now() - t.startedAt) / 1000)),
        result: res,
        errorMsg: !res.ok ? res.error?.message || "Blocked by VITRINE deterministic gate" : null,
        showStages: !res.ok, // auto-collapse stepper on success, keep open on block
      }));
    } catch (err: any) {
      updateTurn(turnId, (t) => ({
        ...t,
        running: false,
        errorMsg: err.message || "Execution failed",
        showStages: true,
      }));
    } finally {
      setIsRunning(false);
    }
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const previewUrl = URL.createObjectURL(file);
    const mode = inputMode === "photo" ? "photo" : "screenshot";
    setIsRunning(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("prompt", prompt || `Match this ${mode}`);
      fd.append("input_mode", mode);
      fd.append("apply_wardrobe", String(applyWardrobe));
      fd.append("user_id", "demo-shopper");
      const parsed = await api.parseMomentImage(fd);
      const sq = parsed?.parsed_constraints?.search_query || prompt || `Uploaded ${mode}`;
      await runMomentTurn({
        overridePrompt: sq,
        mode,
        imagePreview: previewUrl,
        presetLabel: `${mode === "photo" ? "Photo" : "Screenshot"}: ${file.name}`,
      });
    } catch (err: any) {
      setIsRunning(false);
      setSignError(err.message);
    } finally {
      e.target.value = "";
    }
  };

  const handleVoiceCapture = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      const demo = "Ivory 100% mulberry silk blouse with French cuffs under $150 delivered before 4 PM";
      runMomentTurn({ overridePrompt: demo, mode: "voice" });
      return;
    }
    const rec = new SR();
    rec.lang = "en-US";
    setIsListening(true);
    setInputMode("voice");
    rec.onresult = (ev: any) => {
      const spoken = ev.results[0][0].transcript;
      setIsListening(false);
      runMomentTurn({ overridePrompt: spoken, mode: "voice" });
    };
    rec.onerror = () => setIsListening(false);
    rec.onend = () => setIsListening(false);
    rec.start();
  };

  const handleBiometricSign = async () => {
    if (!activeCheckout?.id) return;
    setSigning(true);
    setSignError(null);
    try {
      const res = await api.signAndCompleteUCPCheckout(activeCheckout.id, {
        authorization_channel: authChannel,
        attack_mode: attackMode,
      });
      setSettlementResult(res);
      if (!res.ok) {
        setSignError(res.error?.message || "Cryptographic AP2 verification rejected");
      } else {
        setShowSignSheet(false);
      }
    } catch (err: any) {
      setSignError(err.message || "AP2 Signing Blocked");
    } finally {
      setSigning(false);
    }
  };

  const resetSession = () => {
    setTurns([]);
    setAgentSessionId(null);
    setActiveSku(null);
    setActiveCheckout(null);
    setActiveVitrineCtx(null);
    setSettlementResult(null);
    setSignError(null);
    setPrompt("");
  };

  const activeTotalMinor = activeCheckout?.totals?.find((t: any) => t.type === "total")?.amount;
  const activeDisplayTotal = activeTotalMinor
    ? `$${(activeTotalMinor / 100).toFixed(2)}`
    : activeVitrineCtx?.final_promise?.order_total
    ? `$${Number(activeVitrineCtx.final_promise.order_total).toFixed(2)}`
    : "";

  return (
    <div className="min-h-screen bg-[#F3F0EA] text-[#141413] flex items-center justify-center p-2 sm:p-5 font-sans antialiased">
      {/* Mobile-First Editorial Viewport Shell */}
      <div className="w-full max-w-[460px] h-[92vh] max-h-[880px] bg-[#FAF9F6] border border-[#E2DDD2] rounded-[28px] shadow-[0_24px_60px_-20px_rgba(20,20,19,0.18)] overflow-hidden flex flex-col relative">
        {/* Clean Light Header */}
        <header className="px-4 py-3 bg-white border-b border-[#E6E2D8] flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-[#15803D] flex items-center justify-center font-serif font-bold text-sm text-white shadow-xs">
              V
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <span className="font-serif font-bold text-sm text-[#141413] tracking-tight">VITRINE Shopper</span>
                <span className="text-[9px] font-mono px-1.5 py-0.5 rounded-full bg-emerald-50 text-[#15803D] border border-emerald-200 font-bold">
                  UCP 2026
                </span>
              </div>
              <span className="text-[10px] text-[#6B655D] block">
                {agentSessionId ? `Session · ${agentSessionId.slice(0, 12)}…` : "Verified Moment Commerce"}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setShowWardrobeModal(true)}
              className={`text-[10px] font-medium px-2 py-1 rounded-lg border transition-colors ${
                applyWardrobe
                  ? "bg-emerald-50 text-[#15803D] border-emerald-200 font-semibold"
                  : "bg-[#F5F3EE] text-[#6B655D] border-[#E2DDD2]"
              }`}
            >
              Wardrobe {applyWardrobe ? "ON" : "OFF"}
            </button>
            {turns.length > 0 && (
              <button
                onClick={resetSession}
                disabled={isRunning}
                className="p-1.5 rounded-lg bg-[#F5F3EE] hover:bg-[#EAE5DC] text-[#57534E] border border-[#E2DDD2]"
                title="Start New Session"
              >
                <RefreshCw className="w-3.5 h-3.5" />
              </button>
            )}
            <a
              href="/"
              className="text-[10px] font-semibold px-2.5 py-1 rounded-lg bg-[#141413] text-white hover:bg-black"
            >
              Console
            </a>
          </div>
        </header>

        {/* Orchestration Toggle Strip */}
        <div className="px-4 py-2 bg-[#F5F3EE] border-b border-[#E6E2D8] flex items-center justify-between gap-2 shrink-0">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold text-[#57534E]">
            <Cpu className="w-3.5 h-3.5 text-[#4338CA]" />
            <span>Runtime</span>
          </div>
          <div className="inline-flex rounded-lg bg-white border border-[#E2DDD2] p-0.5 text-[10px] font-semibold">
            <button
              onClick={() => setExecutionMode("live_multi_agent")}
              disabled={isRunning}
              className={`px-2.5 py-1 rounded-md transition-all ${
                executionMode === "live_multi_agent"
                  ? "bg-[#4338CA] text-white shadow-xs"
                  : "text-[#6B655D] hover:text-[#141413]"
              }`}
            >
              VITRINE Multi-Agent
            </button>
            <button
              onClick={() => setExecutionMode("fast_deterministic")}
              disabled={isRunning}
              className={`px-2.5 py-1 rounded-md transition-all ${
                executionMode === "fast_deterministic"
                  ? "bg-[#15803D] text-white shadow-xs"
                  : "text-[#6B655D] hover:text-[#141413]"
              }`}
            >
              Instant Mode
            </button>
          </div>
        </div>

        {/* Scrollable Conversation & Live Execution Feed */}
        <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
          {turns.length === 0 ? (
            /* Empty State: Clean Moment Triggers */
            <div className="space-y-4 pt-2">
              <div className="text-center space-y-1">
                <h1 className="font-serif text-lg font-bold text-[#141413]">
                  What are you shopping for?
                </h1>
                <p className="text-xs text-[#6B655D] max-w-xs mx-auto">
                  Type, speak, or upload a photo. Watch Trust, UCP, VITRINE Multi-Agent, and 12 policy gates verify every promise live.
                </p>
              </div>

              <div className="space-y-2">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#78716C]">
                  1-Tap Verified Moments
                </div>

                {SHOPPER_PRESETS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.preset}
                      onClick={() =>
                        runMomentTurn({
                          preset: item.preset,
                          overridePrompt: item.fullPrompt,
                          mode: item.mode,
                          presetLabel: item.title,
                          wardrobeBadge: applyWardrobe ? item.wardrobeTag : null,
                        })
                      }
                      disabled={isRunning}
                      className="w-full p-3 rounded-2xl bg-white hover:bg-[#FCFBF9] border border-[#E6E2D8] hover:border-[#15803D] text-left transition-all flex items-center justify-between gap-3 shadow-xs"
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <div className="w-8 h-8 rounded-xl bg-[#F5F3EE] border border-[#E6E2D8] flex items-center justify-center shrink-0 mt-0.5">
                          <Icon className="w-4 h-4 text-[#15803D]" />
                        </div>
                        <div className="min-w-0">
                          <div className="text-xs font-bold text-[#141413]">{item.title}</div>
                          <div className="text-[11px] text-[#6B655D] truncate">{item.sub}</div>
                        </div>
                      </div>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-[#F5F3EE] text-[#44403C] shrink-0">
                        {item.badge}
                      </span>
                    </button>
                  );
                })}
              </div>

              {/* Photo / Screenshot Upload Buttons */}
              <div className="grid grid-cols-2 gap-2">
                <button
                  onClick={() => {
                    setInputMode("screenshot");
                    fileInputRef.current?.click();
                  }}
                  className="py-2.5 px-3 rounded-xl bg-white border border-[#E6E2D8] hover:border-[#4338CA] text-xs font-semibold text-[#141413] flex items-center justify-center gap-1.5 shadow-xs"
                >
                  <ImageIcon className="w-3.5 h-3.5 text-[#4338CA]" /> Screenshot
                </button>
                <button
                  onClick={() => {
                    setInputMode("photo");
                    fileInputRef.current?.click();
                  }}
                  className="py-2.5 px-3 rounded-xl bg-white border border-[#E6E2D8] hover:border-[#15803D] text-xs font-semibold text-[#141413] flex items-center justify-center gap-1.5 shadow-xs"
                >
                  <Camera className="w-3.5 h-3.5 text-[#15803D]" /> Photo
                </button>
              </div>
            </div>
          ) : (
            /* Conversational Turn-by-Turn Thread */
            turns.map((turn, idx) => {
              const res = turn.result;
              const checkout = res?.checkout;
              const vctx = res?.vitrine_context || {};
              const fp = vctx?.final_promise || {};
              const gate = vctx?.gate_result || res?.error?.data?.gate_result;
              const totalMinor = checkout?.totals?.find((t: any) => t.type === "total")?.amount;
              const cardTotal = totalMinor
                ? `$${(totalMinor / 100).toFixed(2)}`
                : fp?.order_total
                ? `$${Number(fp.order_total).toFixed(2)}`
                : "";
              const skuForImg = fp?.sku || res?.chosen_sku;

              return (
                <div key={turn.id} className="space-y-2.5">
                  {/* 1. User Input Bubble (Always Visible!) */}
                  <div className="flex justify-end">
                    <div className="max-w-[88%] rounded-2xl rounded-tr-sm bg-[#141413] text-white px-3.5 py-2.5 shadow-xs space-y-1.5">
                      <div className="flex items-center justify-between gap-3 text-[9px] font-mono text-[#A8A29E] uppercase">
                        <span>
                          Turn {idx + 1} · {turn.inputMode}
                          {turn.isFollowup ? " · Same Session" : ""}
                        </span>
                        <span>{turn.executionMode === "live_multi_agent" ? "VITRINE Multi-Agent" : "Instant"}</span>
                      </div>
                      {turn.imagePreview && (
                        <img
                          src={turn.imagePreview}
                          alt="Uploaded input"
                          className="w-24 h-24 object-cover rounded-lg border border-white/15"
                        />
                      )}
                      <div className="text-xs leading-relaxed font-medium">{turn.userPrompt}</div>
                      {turn.wardrobeBadge && (
                        <div className="text-[10px] font-mono text-[#86EFAC] bg-white/10 px-2 py-1 rounded-lg border border-white/10">
                          ✦ {turn.wardrobeBadge}
                        </div>
                      )}
                    </div>
                  </div>

                  {/* 2. Live 6-Stage Pipeline Tracker */}
                  <div className="rounded-2xl bg-white border border-[#E6E2D8] overflow-hidden shadow-xs">
                    <button
                      onClick={() => updateTurn(turn.id, (t) => ({ ...t, showStages: !t.showStages }))}
                      className="w-full px-3.5 py-2.5 flex items-center justify-between gap-2 text-left bg-[#FAF9F6] hover:bg-[#F5F3EE] transition-colors"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        {turn.running ? (
                          <Loader2 className="w-3.5 h-3.5 text-[#4338CA] animate-spin shrink-0" />
                        ) : turn.errorMsg ? (
                          <ShieldAlert className="w-3.5 h-3.5 text-rose-600 shrink-0" />
                        ) : (
                          <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D] shrink-0" />
                        )}
                        <span className="text-[11px] font-semibold text-[#141413] truncate">
                          {turn.running
                            ? Object.values(turn.stages).slice(-1)[0]?.label || "Initializing Trust & UCP Pipeline…"
                            : turn.errorMsg
                            ? "Blocked by Merchant Guardrail"
                            : res?.is_qa_only
                            ? "Answered from Active Session"
                            : `Verified · ${gate?.passed_count || 12}/${gate?.total_conditions || 12} Gates · Waiting for Sign`}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0 text-[10px] font-mono text-[#6B655D]">
                        <Clock className="w-3 h-3" />
                        <span>{turn.elapsedSec}s</span>
                        {turn.showStages ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                      </div>
                    </button>

                    {turn.showStages && (
                      <div className="px-3.5 py-3 space-y-2 border-t border-[#EFECE6]">
                        {STAGE_ORDER.map((st, sIdx) => {
                          const ev = turn.stages[st.id];
                          const status = ev?.status || (turn.running ? "pending" : "skipped");
                          return (
                            <div key={st.id} className="flex items-start gap-2.5 text-[11px]">
                              <div className="mt-0.5 shrink-0">
                                {status === "running" ? (
                                  <Loader2 className="w-3.5 h-3.5 text-[#4338CA] animate-spin" />
                                ) : status === "done" || status === "awaiting_sign" ? (
                                  <CheckCircle2 className="w-3.5 h-3.5 text-[#15803D]" />
                                ) : status === "blocked" ? (
                                  <ShieldAlert className="w-3.5 h-3.5 text-rose-600" />
                                ) : (
                                  <span className="w-3.5 h-3.5 rounded-full border border-[#D6D0C4] inline-flex items-center justify-center text-[8px] font-mono text-[#A8A29E]">
                                    {sIdx + 1}
                                  </span>
                                )}
                              </div>
                              <div className="min-w-0 flex-1">
                                <div
                                  className={`font-semibold leading-tight ${
                                    status === "running"
                                      ? "text-[#4338CA]"
                                      : status === "blocked"
                                      ? "text-rose-700"
                                      : status === "done" || status === "awaiting_sign"
                                      ? "text-[#141413]"
                                      : "text-[#A8A29E]"
                                  }`}
                                >
                                  {ev?.label || st.defaultLabel}
                                </div>
                                {ev?.detail && (
                                  <div className="text-[10px] text-[#6B655D] leading-snug mt-0.5">{ev.detail}</div>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* 3A. Pure Q&A Answer Bubble */}
                  {res?.is_qa_only && res?.qa_reply && (
                    <div className="p-3.5 rounded-2xl bg-white border border-[#E6E2D8] shadow-xs text-xs text-[#292524] leading-relaxed space-y-1">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-[#4338CA] flex items-center gap-1">
                        <MessageSquare className="w-3 h-3" /> VITRINE Session Reply
                      </div>
                      <p>{res.qa_reply}</p>
                    </div>
                  )}

                  {/* 3B. Verified Offer Card (or Gate-Blocked Card) */}
                  {res && !res.is_qa_only && (
                    <div className="rounded-2xl bg-white border border-[#E6E2D8] overflow-hidden shadow-xs">
                      {/* Crisp Studio Product Photography */}
                      {skuForImg && (
                        <div className="relative h-44 bg-[#F7F5F0] flex items-center justify-center overflow-hidden border-b border-[#EFECE6]">
                          <img
                            src={api.getProductImageUrl(undefined, skuForImg)}
                            alt={fp?.product_title || skuForImg}
                            className="h-full w-full object-contain p-2"
                          />
                          {vctx?.substitution_applied && (
                            <span className="absolute top-2.5 left-2.5 text-[10px] font-semibold px-2.5 py-0.5 rounded-full bg-amber-100 text-amber-900 border border-amber-300">
                              Auto-Substituted
                            </span>
                          )}
                          <span className="absolute top-2.5 right-2.5 text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-white/95 text-[#15803D] border border-emerald-200 shadow-xs">
                            {res.orchestration_runtime === "vertex_ai_agent_engine"
                              ? "VITRINE Verified"
                              : "Instant Verified"}
                          </span>
                        </div>
                      )}

                      <div className="p-3.5 space-y-2.5">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <div className="text-[10px] font-mono uppercase text-[#6B655D] font-semibold">
                              {fp?.vertical_id || res.parsed_constraints?.vertical_id} · {skuForImg}
                            </div>
                            <h2 className="font-serif text-sm font-bold text-[#141413] leading-snug">
                              {fp?.product_title || checkout?.line_items?.[0]?.item?.title || "Blocked Commitment"}
                            </h2>
                          </div>
                          {cardTotal && (
                            <div className="text-right shrink-0">
                              <div className="text-lg font-mono font-bold text-[#15803D]">{cardTotal}</div>
                              {fp?.discount_pct > 0 && (
                                <span className="text-[10px] font-mono text-amber-700 font-semibold">
                                  -{fp.discount_pct}% applied
                                </span>
                              )}
                            </div>
                          )}
                        </div>

                        {/* Concise Agent Summary */}
                        {vctx?.message && (
                          <p className="text-[11px] text-[#57534E] leading-relaxed bg-[#FAF9F6] p-2.5 rounded-xl border border-[#EFECE6]">
                            {vctx.message}
                          </p>
                        )}

                        {/* Key Verified Chips */}
                        <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                          {fp?.fulfilment_node_id && (
                            <span className="px-2 py-0.5 rounded-md bg-[#F5F3EE] text-[#292524] border border-[#E6E2D8]">
                              {fp.fulfilment_node_id} · {fp.carrier_id} ({fp.transit_hours}h)
                            </span>
                          )}
                          {fp?.realized_margin_pct !== undefined && (
                            <span className="px-2 py-0.5 rounded-md bg-emerald-50 text-[#15803D] border border-emerald-200">
                              Margin {fp.realized_margin_pct}%
                            </span>
                          )}
                          {fp?.vertical_id === "apparel" && (
                            <span className="px-2 py-0.5 rounded-md bg-indigo-50 text-[#4338CA] border border-indigo-200">
                              Fit {Math.round((fp.fit_confidence_score || 0.91) * 100)}%
                            </span>
                          )}
                        </div>

                        {/* Expandable 4 Sub-Agent Cards */}
                        {vctx?.agents && (
                          <div>
                            <button
                              onClick={() => updateTurn(turn.id, (t) => ({ ...t, showAgents: !t.showAgents }))}
                              className="w-full py-1.5 px-2.5 rounded-xl bg-[#FAF9F6] hover:bg-[#F5F3EE] border border-[#E6E2D8] flex items-center justify-between text-[11px] font-semibold text-[#4338CA]"
                            >
                              <span>Inspect 4 Agent Responses (Session Memory)</span>
                              {turn.showAgents ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                            </button>
                            {turn.showAgents && (
                              <div className="grid grid-cols-2 gap-1.5 mt-2">
                                {Object.entries(vctx.agents).map(([k, val]: [string, any]) => (
                                  <div key={k} className="p-2 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8]">
                                    <div className="text-[9px] font-mono font-bold uppercase text-[#4338CA]">
                                      {k.replace(/_/g, " ")}
                                    </div>
                                    <div className="text-[10px] font-semibold text-[#15803D]">{val?.status}</div>
                                    <div className="text-[10px] text-[#57534E] leading-snug mt-0.5">{val?.summary}</div>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        )}

                        {/* Expandable 12-Gate + ES256 Price Lock Bar */}
                        {gate && (
                          <div>
                            <button
                              onClick={() => updateTurn(turn.id, (t) => ({ ...t, showGates: !t.showGates }))}
                              className={`w-full p-2.5 rounded-xl border flex items-center justify-between text-[11px] font-mono font-bold ${
                                gate.passed
                                  ? "bg-emerald-50 border-emerald-200 text-[#15803D]"
                                  : "bg-rose-50 border-rose-200 text-rose-700"
                              }`}
                            >
                              <span className="flex items-center gap-1.5">
                                {gate.passed ? <ShieldCheck className="w-4 h-4" /> : <ShieldAlert className="w-4 h-4" />}
                                {gate.passed
                                  ? `${gate.passed_count}/${gate.total_conditions} Gates Verified · ES256 Locked`
                                  : `Blocked · ${gate.failed_conditions?.[0] || "Policy Guardrail"}`}
                              </span>
                              {turn.showGates ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
                            </button>
                            {turn.showGates && (
                              <div className="mt-2 p-2.5 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8] max-h-40 overflow-y-auto space-y-1 font-mono text-[10px]">
                                {(gate.conditions || []).map((c: any) => (
                                  <div key={c.condition_id} className="flex items-center justify-between gap-2">
                                    <span className={c.passed ? "text-[#292524]" : "text-rose-700 font-bold"}>
                                      {c.passed ? "✓" : "✗"} {c.name}
                                    </span>
                                    <span className="text-[#78716C] shrink-0">{String(c.observed_value)}</span>
                                  </div>
                                ))}
                                {checkout?.ap2?.merchant_authorization && (
                                  <div className="pt-1.5 mt-1.5 border-t border-[#E6E2D8] text-[#4338CA] truncate">
                                    ES256 JWS: {checkout.ap2.merchant_authorization}
                                  </div>
                                )}
                              </div>
                            )}
                          </div>
                        )}

                        {turn.errorMsg && (
                          <div className="p-2.5 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-[11px] font-medium">
                            {turn.errorMsg}
                          </div>
                        )}

                        {checkout?.id && (
                          <div className="flex items-center justify-between pt-1 text-[10px] font-mono text-[#6B655D]">
                            <span className="flex items-center gap-1">
                              <Lock className="w-3 h-3 text-[#15803D]" /> {checkout.id}
                            </span>
                            <a
                              href={`/embed-demo?checkout_id=${checkout.id}`}
                              target="_blank"
                              rel="noreferrer"
                              className="text-[#4338CA] hover:underline font-semibold flex items-center gap-0.5"
                            >
                              Open Embedded <ExternalLink className="w-2.5 h-2.5" />
                            </a>
                          </div>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              );
            })
          )}

          {/* Settled Cryptographic Receipt Banner */}
          {settlementResult?.ok && (
            <div className="p-3.5 rounded-2xl bg-emerald-50 border border-emerald-300 space-y-1 font-mono text-[11px] shadow-xs">
              <div className="flex items-center gap-1.5 text-[#15803D] font-bold">
                <CheckCircle2 className="w-4 h-4" />
                SEALED IN BIGQUERY · {settlementResult.checkout?.order?.id}
              </div>
              <div className="text-[#44403C] truncate">
                AP2 Hash: {settlementResult.crypto_proof?.checkout_hash}
              </div>
              <div className="text-[#15803D] truncate">
                SHA-256: {settlementResult.ledger_record?.current_hash}
              </div>
            </div>
          )}

          {signError && (
            <div className="p-3 rounded-xl bg-rose-50 border border-rose-200 text-rose-800 text-xs font-medium">
              {signError}
            </div>
          )}
        </div>

        {/* Sticky Bottom Dock: Quick Follow-up Chips + Always-On Prompt Bar + Biometric Sign CTA */}
        <div className="p-3 bg-white border-t border-[#E6E2D8] space-y-2 shrink-0">
          {/* Same-session follow-up chips: Negotiation before seal, Read-Only Post-Order Concierge after seal */}
          {turns.length > 0 && !isRunning && (
            <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5 no-scrollbar">
              {(isOrderSealed ? POST_ORDER_FOLLOWUPS : QUICK_FOLLOWUPS).map((chip) => (
                <button
                  key={chip}
                  onClick={() => runMomentTurn({ overridePrompt: chip, mode: "text" })}
                  className="text-[10px] font-semibold px-2.5 py-1 rounded-full bg-[#F5F3EE] hover:bg-[#EAE5DC] text-[#292524] border border-[#E2DDD2] whitespace-nowrap shrink-0 transition-colors"
                >
                  {chip}
                </button>
              ))}
            </div>
          )}

          {/* Input Bar (Prompt / Voice / Photo — Read-only Post-Order Concierge once sealed) */}
          <div className="flex items-center gap-1.5 bg-[#F8F7F4] border border-[#DDD7CB] focus-within:border-[#15803D] rounded-xl p-1">
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              onChange={handleFileSelected}
              className="hidden"
            />
            {!isOrderSealed && (
              <>
                <button
                  onClick={handleVoiceCapture}
                  disabled={isRunning}
                  className={`p-2 rounded-lg transition-all ${
                    isListening ? "bg-rose-600 text-white animate-pulse" : "text-[#57534E] hover:bg-white hover:text-[#141413]"
                  }`}
                  title="Voice Intent Capture"
                >
                  <Mic className="w-4 h-4" />
                </button>
                <button
                  onClick={() => {
                    setInputMode("photo");
                    fileInputRef.current?.click();
                  }}
                  disabled={isRunning}
                  className="p-2 rounded-lg text-[#57534E] hover:bg-white hover:text-[#141413]"
                  title="Upload Photo or Screenshot"
                >
                  <Camera className="w-4 h-4" />
                </button>
              </>
            )}
            <input
              type="text"
              value={prompt}
              onChange={(e) => {
                setPrompt(e.target.value);
                setInputMode("text");
              }}
              onKeyDown={(e) => e.key === "Enter" && !isRunning && runMomentTurn({})}
              placeholder={
                isOrderSealed
                  ? "Ask post-order care, delivery, or return questions..."
                  : turns.length > 0
                  ? "Ask follow-up, request discount, or switch item..."
                  : "Describe what you need..."
              }
              className="flex-1 bg-transparent text-xs text-[#141413] placeholder-[#8C857B] focus:outline-none px-1.5"
            />
            <button
              onClick={() => runMomentTurn({})}
              disabled={isRunning || !prompt.trim()}
              className="p-2 rounded-lg bg-[#141413] hover:bg-black text-white disabled:opacity-40 transition-colors"
              title="Send to VITRINE"
            >
              <Send className="w-4 h-4" />
            </button>
          </div>

          {/* Primary Biometric AP2 Sign CTA (or Sealed Status + Start New Order CTA once committed) */}
          {activeCheckout && (
            isOrderSealed ? (
              <div className="flex items-center gap-2">
                <div className="flex-1 py-2.5 px-3 rounded-xl bg-emerald-50 border border-emerald-300 text-[#15803D] font-bold text-[11px] flex items-center gap-1.5 truncate">
                  <CheckCircle2 className="w-4 h-4 shrink-0" />
                  <span className="truncate">
                    Sealed · {sealedCommitmentId} ({activeDisplayTotal})
                  </span>
                </div>
                <button
                  onClick={resetSession}
                  className="py-2.5 px-3.5 rounded-xl bg-[#141413] hover:bg-black text-white font-bold text-[11px] shrink-0 transition-colors cursor-pointer"
                >
                  + Start New Order
                </button>
              </div>
            ) : (
              <button
                onClick={() => setShowSignSheet(true)}
                disabled={isRunning}
                className="w-full py-3 rounded-xl bg-[#15803D] hover:bg-[#166534] disabled:opacity-50 text-white font-bold text-xs shadow-sm flex items-center justify-center gap-2 transition-all cursor-pointer"
              >
                <Fingerprint className="w-4 h-4" />
                {`Approve & Biometric AP2 Sign (${activeDisplayTotal})`}
              </button>
            )
          )}
        </div>

        {/* Light Editorial Biometric AP2 Confirm Sheet */}
        {showSignSheet && activeCheckout && (
          <div className="absolute inset-0 z-40 bg-[#141413]/45 backdrop-blur-xs flex items-end">
            <div className="w-full bg-white border-t border-[#E6E2D8] rounded-t-3xl p-5 space-y-4 shadow-2xl">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="w-9 h-9 rounded-xl bg-emerald-50 border border-emerald-200 flex items-center justify-center">
                    <Fingerprint className="w-5 h-5 text-[#15803D]" />
                  </div>
                  <div>
                    <h3 className="font-serif font-bold text-sm text-[#141413]">Biometric AP2 Mandate Sign</h3>
                    <span className="text-[10px] font-mono text-[#6B655D]">
                      SD-JWT CheckoutMandate + PaymentMandate
                    </span>
                  </div>
                </div>
                <button onClick={() => setShowSignSheet(false)} className="text-[#6B655D] hover:text-[#141413]">
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="p-3 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8] flex items-center justify-between font-mono text-xs">
                <span className="text-[#57534E]">ES256 Locked Total ({activeCheckout.id})</span>
                <span className="text-[#15803D] font-bold text-base">{activeDisplayTotal}</span>
              </div>

              <div className="grid grid-cols-2 gap-2.5 text-[11px]">
                <label className="space-y-1">
                  <span className="text-[#57534E] font-semibold block">Auth Channel</span>
                  <select
                    value={authChannel}
                    onChange={(e) => setAuthChannel(e.target.value as any)}
                    className="w-full bg-[#FAF9F6] border border-[#DDD7CB] rounded-xl px-2.5 py-2 text-xs text-[#141413]"
                  >
                    <option value="device_biometric">Device Biometric (Valid)</option>
                    <option value="voice">Voice Audio (Blocked §5.2)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[#57534E] font-semibold block">Security Test Mode</span>
                  <select
                    value={attackMode}
                    onChange={(e) => setAttackMode(e.target.value as any)}
                    className="w-full bg-[#FAF9F6] border border-[#DDD7CB] rounded-xl px-2.5 py-2 text-xs text-[#141413]"
                  >
                    <option value="none">Honest SD-JWT</option>
                    <option value="tamper">Tamper -$1.00 (Scope Fail)</option>
                    <option value="forged">Forged Key (Sig Fail)</option>
                    <option value="replay">Nonce Replay Test</option>
                  </select>
                </label>
              </div>

              <button
                onClick={handleBiometricSign}
                disabled={signing}
                className="w-full py-3.5 rounded-xl bg-[#15803D] hover:bg-[#166534] disabled:opacity-50 text-white font-bold text-xs flex items-center justify-center gap-2"
              >
                <Fingerprint className="w-4 h-4" />
                {signing ? "Verifying Cryptographic Mandates…" : "Confirm & Sign AP2 Payment"}
              </button>
            </div>
          </div>
        )}

        {/* Light Editorial Wardrobe Memory Modal */}
        {showWardrobeModal && (
          <div className="absolute inset-0 z-40 bg-[#141413]/45 backdrop-blur-xs flex items-center justify-center p-4">
            <div className="w-full bg-white border border-[#E6E2D8] rounded-2xl p-5 space-y-3 shadow-2xl">
              <div className="flex items-center justify-between">
                <h3 className="font-serif font-bold text-sm text-[#141413]">Shopper Wardrobe Context</h3>
                <button onClick={() => setShowWardrobeModal(false)} className="text-[#6B655D] hover:text-[#141413]">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <p className="text-[11px] text-[#6B655D]">
                Stored in Firestore so follow-up moments remember size, pincode, and dietary rules automatically.
              </p>
              <div className="space-y-2 text-xs">
                <div className="flex items-center justify-between p-2.5 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8]">
                  <span className="font-medium text-[#292524]">Apply Wardrobe Memory</span>
                  <input
                    type="checkbox"
                    checked={applyWardrobe}
                    onChange={(e) => setApplyWardrobe(e.target.checked)}
                    className="accent-[#15803D] w-4 h-4"
                  />
                </div>
                <div className="p-2.5 rounded-xl bg-[#FAF9F6] border border-[#E6E2D8] font-mono text-[11px] text-[#44403C] space-y-1">
                  <div>Size: {wardrobe?.preferred_sizes?.tops || "M"} · Pincode: {wardrobe?.default_pincode || "98101"}</div>
                  <div>Fabrics: {(wardrobe?.preferred_fabrics || ["Mulberry Silk", "Linen"]).join(", ")}</div>
                  <div>Dietary: {(wardrobe?.dietary_preferences || ["Gluten-Free"]).join(", ")}</div>
                </div>
              </div>
              <div className="flex items-center justify-between pt-1">
                <button
                  onClick={async () => {
                    await api.clearShopperWardrobe("demo-shopper");
                    setWardrobe(null);
                  }}
                  className="text-xs text-rose-700 hover:underline flex items-center gap-1 font-medium"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Clear Memory
                </button>
                <button
                  onClick={() => setShowWardrobeModal(false)}
                  className="px-4 py-1.5 rounded-lg bg-[#141413] text-white text-xs font-semibold"
                >
                  Done
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
