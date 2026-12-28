import React, { useEffect, useRef, useState } from "react";
import {
  Camera,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Fingerprint,
  Image as ImageIcon,
  Mic,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  ExternalLink,
  Smartphone,
} from "lucide-react";
import { api } from "../api";

/**
 * Standalone Mobile Shopper Agent & Zero-Scroll Decision Sheet (/shopper).
 * - Opens cleanly in a separate mobile-sized window alongside the Merchant Control Tower.
 * - Supports Text, Voice Intent (never signs payment!), Screenshot-to-Constraint, Photo-to-Constraint,
 *   and persistent Wardrobe Context Memory.
 * - Renders a zero-scroll thumb-reachable Decision Sheet (1 Offer Card, 1 Collapsed Trust Glyph,
 *   3 Bottom Actions: Approve / Adjust / Decline) with Biometric AP2 SD-JWT Signing.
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
  const [momentResult, setMomentResult] = useState<any | null>(null);
  const [uploadedPreview, setUploadedPreview] = useState<string | null>(null);

  // Collapsible drawers (Progressive Disclosure — zero clutter on default Decision Sheet!)
  const [showExecutionDrawer, setShowExecutionDrawer] = useState(false);
  const [showGateDrawer, setShowGateDrawer] = useState(false);
  const [showAdjustBar, setShowAdjustBar] = useState(false);
  const [adjustPrompt, setAdjustPrompt] = useState("");

  // Biometric AP2 Confirm Sheet
  const [showSignSheet, setShowSignSheet] = useState(false);
  const [attackMode, setAttackMode] = useState<"none" | "tamper" | "forged" | "replay">("none");
  const [authChannel, setAuthChannel] = useState<"device_biometric" | "voice">("device_biometric");
  const [signing, setSigning] = useState(false);
  const [settlementResult, setSettlementResult] = useState<any | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    api.getShopperWardrobe("demo-shopper").then(setWardrobe).catch(() => {});
  }, []);

  const runMoment = async (opts?: {
    overridePrompt?: string;
    mode?: "text" | "voice" | "screenshot" | "photo";
    preset?: string;
    fitScore?: number;
    discountPct?: number;
  }) => {
    setIsRunning(true);
    setErrorMsg(null);
    setSettlementResult(null);
    setShowAdjustBar(false);
    setShowSignSheet(false);
    try {
      const res = await api.executeMoment({
        prompt: opts?.overridePrompt ?? prompt,
        input_mode: opts?.mode ?? inputMode,
        preset_moment: opts?.preset,
        apply_wardrobe: applyWardrobe,
        user_id: "demo-shopper",
        fit_confidence_score: opts?.fitScore,
        requested_discount_pct: opts?.discountPct,
        execution_mode: executionMode,
      });
      setMomentResult(res);
      if (!res.ok && res.error) {
        setErrorMsg(res.error.message || "Blocked by VITRINE deterministic gate");
      }
    } catch (err: any) {
      setErrorMsg(err.message || "Failed to execute moment");
    } finally {
      setIsRunning(false);
    }
  };

  const handleFileSelected = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadedPreview(URL.createObjectURL(file));
    const mode = inputMode === "photo" ? "photo" : "screenshot";
    setIsRunning(true);
    setErrorMsg(null);
    setSettlementResult(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("prompt", prompt || `Match this ${mode}`);
      fd.append("input_mode", mode);
      fd.append("apply_wardrobe", String(applyWardrobe));
      fd.append("user_id", "demo-shopper");
      const parsed = await api.parseMomentImage(fd);
      const sq = parsed?.parsed_constraints?.search_query || prompt;
      setPrompt(sq);
      await runMoment({ overridePrompt: sq, mode });
    } catch (err: any) {
      setErrorMsg(err.message);
      setIsRunning(false);
    }
  };

  const handleVoiceCapture = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      const demo = "100% mulberry silk blouse with French cuffs under $150 delivered before 4 PM";
      setPrompt(demo);
      setInputMode("voice");
      runMoment({ overridePrompt: demo, mode: "voice" });
      return;
    }
    const rec = new SR();
    rec.lang = "en-US";
    setIsListening(true);
    setInputMode("voice");
    rec.onresult = (ev: any) => {
      const spoken = ev.results[0][0].transcript;
      setPrompt(spoken);
      setIsListening(false);
      runMoment({ overridePrompt: spoken, mode: "voice" });
    };
    rec.onerror = () => setIsListening(false);
    rec.onend = () => setIsListening(false);
    rec.start();
  };

  const handleBiometricSign = async () => {
    const checkoutId = momentResult?.checkout?.id;
    if (!checkoutId) return;
    setSigning(true);
    setErrorMsg(null);
    try {
      const res = await api.signAndCompleteUCPCheckout(checkoutId, {
        authorization_channel: authChannel,
        attack_mode: attackMode,
      });
      setSettlementResult(res);
      if (!res.ok) {
        setErrorMsg(res.error?.message || "Cryptographic AP2 verification rejected");
      } else {
        setShowSignSheet(false);
      }
    } catch (err: any) {
      setErrorMsg(err.message || "AP2 Signing Blocked");
    } finally {
      setSigning(false);
    }
  };

  const checkout = momentResult?.checkout;
  const vctx = momentResult?.vitrine_context || {};
  const fp = vctx?.final_promise || {};
  const gate = vctx?.gate_result || momentResult?.error?.data?.gate_result;
  const steps: any[] = vctx?.step_events || [];
  const totalMinor = checkout?.totals?.find((t: any) => t.type === "total")?.amount;
  const displayTotal = totalMinor ? `$${(totalMinor / 100).toFixed(2)}` : fp?.order_total ? `$${fp.order_total}` : "";

  return (
    <div className="min-h-screen bg-[#060911] text-slate-100 flex items-center justify-center p-2 sm:p-4 font-sans">
      {/* Mobile Viewport Frame (390-430px) */}
      <div className="w-full max-w-[430px] min-h-[780px] max-h-[880px] bg-[#0b101d] border border-slate-800 rounded-[28px] shadow-2xl overflow-hidden flex flex-col relative">
        {/* Compact Top Bar */}
        <header className="px-4 py-3 border-b border-slate-800/90 bg-slate-950/90 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-purple-600 flex items-center justify-center font-extrabold text-sm text-white">
              V
            </div>
            <div>
              <div className="flex items-center gap-1.5">
                <span className="font-extrabold text-sm text-white tracking-tight">VITRINE Moment</span>
                <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60 font-bold">
                  UCP 2026
                </span>
              </div>
              <span className="text-[10px] text-slate-400 font-mono block">Shopper Agent · Decision Sheet</span>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={() => setShowWardrobeModal(true)}
              className={`text-[10px] font-mono px-2 py-1 rounded-md border font-bold ${
                applyWardrobe
                  ? "bg-indigo-950 text-indigo-300 border-indigo-700"
                  : "bg-slate-900 text-slate-400 border-slate-800"
              }`}
            >
              Wardrobe: {applyWardrobe ? "ON" : "OFF"}
            </button>
            <a
              href="/"
              className="text-[10px] font-mono px-2 py-1 rounded-md bg-slate-900 text-slate-300 border border-slate-800 hover:border-indigo-500"
              title="Merchant Control Tower"
            >
              Console
            </a>
          </div>
        </header>

        {/* Runtime Mode Bar: Live Multi-Agent (Vertex AI Agent Engine, Default) vs Fast Mode (~300ms) */}
        <div className="px-4 py-2 border-b border-slate-800/80 bg-slate-950/60 flex items-center justify-between gap-2 shrink-0">
          <span className="text-[10px] font-mono text-slate-400 font-bold uppercase">Orchestration</span>
          <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5 text-[10px] font-mono">
            <button
              onClick={() => setExecutionMode("live_multi_agent")}
              disabled={isRunning}
              className={`px-2 py-1 rounded-md font-bold transition-all ${
                executionMode === "live_multi_agent"
                  ? "bg-indigo-600 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
              title="Executes full Vertex AI Agent Engine 4-agent supervisor + 3 Cloud Run MCPs + Post-Agent 12-Gate"
            >
              Live Multi-Agent
            </button>
            <button
              onClick={() => setExecutionMode("fast_deterministic")}
              disabled={isRunning}
              className={`px-2 py-1 rounded-md font-bold transition-all ${
                executionMode === "fast_deterministic"
                  ? "bg-emerald-600 text-white shadow"
                  : "text-slate-400 hover:text-slate-200"
              }`}
              title="Sub-second deterministic transaction engine + 12-Gate + UCP ES256 Checkout"
            >
              Fast Mode
            </button>
          </div>
        </div>

        {/* Main Viewport — Either Moment Trigger Screen OR Zero-Scroll Decision Sheet */}
        <div className="flex-1 flex flex-col justify-between p-4 overflow-y-auto gap-3">
          {!momentResult ? (
            /* STAGE 1: Moment Capture Input Modes */
            <div className="space-y-4 my-auto">
              <div className="text-center space-y-1.5">
                <span className="inline-flex items-center gap-1 text-[10px] font-mono px-2.5 py-1 rounded-full bg-indigo-950/80 text-indigo-300 border border-indigo-800/70 font-bold">
                  <Smartphone className="w-3 h-3" /> Inspiration → Verified Commitment
                </span>
                <h1 className="text-lg font-extrabold text-white tracking-tight">
                  Capture a Moment. Get a Verified Promise.
                </h1>
                <p className="text-xs text-slate-400">
                  Snap a screenshot, photo, or speak constraints. VITRINE runs UCP + 12 deterministic gates before you approve.
                </p>
              </div>

              {/* 1-Tap Multimodal Moment Presets (All 3 Verticals!) */}
              <div className="space-y-2">
                <span className="text-[10px] font-mono uppercase tracking-wider text-slate-400 font-bold">
                  1-Tap Moment Presets (3 Verticals)
                </span>
                <button
                  onClick={() => runMoment({ preset: "fashion_reel_screenshot", mode: "screenshot" })}
                  disabled={isRunning}
                  className="w-full p-3 rounded-xl bg-slate-900 hover:bg-slate-800/90 border border-slate-800 hover:border-indigo-500 text-left transition-all flex items-center justify-between gap-2"
                >
                  <div>
                    <div className="text-xs font-bold text-white flex items-center gap-1.5">
                      <ImageIcon className="w-3.5 h-3.5 text-indigo-400" />
                      Screenshot: Runway Silk Blouse Reel
                    </div>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Apparel · Cutoff block → Auto-substitution + Fit Assurance #12
                    </p>
                  </div>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-indigo-950 text-indigo-300">Run</span>
                </button>

                <button
                  onClick={() => runMoment({ preset: "laptop_desk_photo", mode: "photo" })}
                  disabled={isRunning}
                  className="w-full p-3 rounded-xl bg-slate-900 hover:bg-slate-800/90 border border-slate-800 hover:border-sky-500 text-left transition-all flex items-center justify-between gap-2"
                >
                  <div>
                    <div className="text-xs font-bold text-white flex items-center gap-1.5">
                      <Camera className="w-3.5 h-3.5 text-sky-400" />
                      Photo: MacBook Desk → 100W GaN Charger
                    </div>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Electronics · Hardware Compatibility & Warranty Gate #12–13
                    </p>
                  </div>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-sky-950 text-sky-300">Run</span>
                </button>

                <button
                  onClick={() => runMoment({ preset: "recipe_reel_screenshot", mode: "screenshot" })}
                  disabled={isRunning}
                  className="w-full p-3 rounded-xl bg-slate-900 hover:bg-slate-800/90 border border-slate-800 hover:border-emerald-500 text-left transition-all flex items-center justify-between gap-2"
                >
                  <div>
                    <div className="text-xs font-bold text-white flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-emerald-400" />
                      Screenshot: Truffle GF Pasta Recipe Reel
                    </div>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      Q-Commerce · Freshness block (4d) → Auto-substitute fresh kit (14d)
                    </p>
                  </div>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-emerald-950 text-emerald-300">Run</span>
                </button>
              </div>

              {/* Upload Screenshot / Photo */}
              <div className="grid grid-cols-2 gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/*"
                  onChange={handleFileSelected}
                  className="hidden"
                />
                <button
                  onClick={() => { setInputMode("screenshot"); fileInputRef.current?.click(); }}
                  className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:border-indigo-500 text-xs font-mono text-slate-200 flex items-center justify-center gap-1.5"
                >
                  <ImageIcon className="w-3.5 h-3.5 text-indigo-400" /> Upload Screenshot
                </button>
                <button
                  onClick={() => { setInputMode("photo"); fileInputRef.current?.click(); }}
                  className="p-2.5 rounded-xl bg-slate-900 border border-slate-800 hover:border-sky-500 text-xs font-mono text-slate-200 flex items-center justify-center gap-1.5"
                >
                  <Camera className="w-3.5 h-3.5 text-sky-400" /> Upload Photo
                </button>
              </div>

              {/* Prompt + Voice Input */}
              <div className="flex items-center gap-2 bg-slate-950 border border-slate-800 rounded-xl p-1.5">
                <button
                  onClick={handleVoiceCapture}
                  className={`p-2.5 rounded-lg transition-all ${
                    isListening ? "bg-rose-600 text-white animate-pulse" : "bg-slate-900 text-indigo-400 hover:text-white"
                  }`}
                  title="Voice Intent Capture (Never authorizes AP2 payment)"
                >
                  <Mic className="w-4 h-4" />
                </button>
                <input
                  type="text"
                  value={prompt}
                  onChange={(e) => { setPrompt(e.target.value); setInputMode("text"); }}
                  onKeyDown={(e) => e.key === "Enter" && runMoment()}
                  placeholder="Describe what you need..."
                  className="flex-1 bg-transparent text-xs text-white placeholder-slate-500 focus:outline-none px-1"
                />
                <button
                  onClick={() => runMoment()}
                  disabled={isRunning}
                  className="p-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white disabled:opacity-50"
                >
                  <Send className="w-4 h-4" />
                </button>
              </div>
              {isRunning && (
                <div className="text-center text-xs font-mono text-indigo-300 animate-pulse space-y-1">
                  <div>
                    {executionMode === "live_multi_agent"
                      ? "Invoking Vertex AI Agent Engine → 4 ADK Sub-Agents → 3 Cloud Run MCPs → Post-Agent 12-Gate..."
                      : "Running Fast UCP Discovery → 12-Gate Verification → ES256 Lock..."}
                  </div>
                  {executionMode === "live_multi_agent" && (
                    <div className="text-[10px] text-slate-400">Live multi-agent reasoning typically takes 15–35s</div>
                  )}
                </div>
              )}
            </div>
          ) : (
            /* STAGE 2 & 3: ZERO-SCROLL MOBILE DECISION SHEET (§4.2) */
            <div className="flex-1 flex flex-col justify-between gap-2.5">
              {/* Top Execution Strip (Latency + Collapsible Under-the-Hood Agent Trace) */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <button
                    onClick={() => setShowExecutionDrawer(!showExecutionDrawer)}
                    className="flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-slate-900 border border-slate-800 text-[10px] font-mono text-indigo-300 font-bold"
                  >
                    <Clock className="w-3 h-3 text-amber-400" />
                    <span>{((momentResult.moment_latency_ms || 0) / 1000).toFixed(2)}s</span>
                    <span>· {steps.length} Agent Steps</span>
                    {showExecutionDrawer ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                  </button>

                  <div className="flex items-center gap-1.5">
                    {checkout?.id && (
                      <a
                        href={`/embed-demo?checkout_id=${checkout.id}`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-[10px] font-mono px-2 py-1 rounded-full bg-indigo-950 text-indigo-300 border border-indigo-800 flex items-center gap-1"
                        title="Preview as UCP Embedded Checkout inside Host Agent Surface"
                      >
                        Embedded <ExternalLink className="w-2.5 h-2.5" />
                      </a>
                    )}
                    <button
                      onClick={() => { setMomentResult(null); setSettlementResult(null); setErrorMsg(null); setUploadedPreview(null); }}
                      className="text-[10px] font-mono px-2 py-1 rounded-full bg-slate-900 text-slate-400 hover:text-white border border-slate-800"
                    >
                      New
                    </button>
                  </div>
                </div>

                {/* Collapsible Agent Execution Drawer */}
                {showExecutionDrawer && (
                  <div className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 space-y-2 max-h-56 overflow-y-auto font-mono text-[10px]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-indigo-300 font-bold truncate">
                        Parsed ({momentResult.parsed_constraints?.input_mode}): {momentResult.parsed_constraints?.search_query}
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-indigo-950 text-indigo-200 border border-indigo-700/60 shrink-0">
                        {momentResult.orchestration_runtime === "vertex_ai_agent_engine"
                          ? "Agent Engine"
                          : momentResult.orchestration_runtime === "cloud_run_adk_agents"
                          ? "ADK Live"
                          : "Fast Engine"}
                      </span>
                    </div>
                    {vctx?.agents && (
                      <div className="grid grid-cols-2 gap-1.5 pt-1 border-t border-slate-800">
                        {Object.entries(vctx.agents).map(([k, val]: [string, any]) => (
                          <div key={k} className="p-1.5 rounded bg-slate-900 border border-slate-800">
                            <div className="text-[9px] text-indigo-300 font-bold uppercase">{k.replace(/_/g, " ")}</div>
                            <div className="text-[9px] text-emerald-300">{val?.status}</div>
                            <div className="text-[9px] text-slate-400 line-clamp-2">{val?.summary}</div>
                          </div>
                        ))}
                      </div>
                    )}
                    {steps.map((s: any) => (
                      <div key={s.step_seq} className="flex items-start gap-1.5 text-slate-300">
                        <span className={s.status === "BLOCKED" ? "text-rose-400" : "text-emerald-400"}>
                          [{s.step_seq}]
                        </span>
                        <span>
                          <strong className="text-white">{s.agent}:</strong> {s.message}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* ONE OFFER, ONE CARD — Zero-Scroll Core */}
              <div className="bg-slate-900 border border-slate-800 rounded-2xl overflow-hidden shadow-xl">
                <div className="relative h-40 bg-slate-950 flex items-center justify-center overflow-hidden">
                  <img
                    src={uploadedPreview || api.getProductImageUrl(vctx?.active_offer?.image_url, fp?.sku || momentResult.chosen_sku)}
                    alt={fp?.product_title || "Matched Product"}
                    className="h-full w-full object-cover"
                  />
                  {vctx?.substitution_applied && (
                    <span className="absolute top-2.5 left-2.5 text-[10px] font-mono font-bold px-2.5 py-1 rounded-full bg-amber-500/90 text-slate-950 shadow">
                      Auto-Substituted (Cutoff/Freshness Preserved)
                    </span>
                  )}
                  <span className="absolute top-2.5 right-2.5 text-[10px] font-mono font-bold px-2 py-0.5 rounded-full bg-slate-950/90 text-emerald-300 border border-emerald-700/60">
                    {momentResult.trust_mark?.badge || "VITRINE Verified"}
                  </span>
                </div>

                <div className="p-4 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="text-[10px] font-mono uppercase text-indigo-400 font-bold">
                        {fp?.vertical_id || momentResult.parsed_constraints?.vertical_id} · {fp?.sku || momentResult.chosen_sku}
                      </span>
                      <h2 className="text-base font-extrabold text-white leading-snug">
                        {fp?.product_title || checkout?.line_items?.[0]?.item?.title || "Blocked Commitment"}
                      </h2>
                    </div>
                    <div className="text-right shrink-0">
                      <div className="text-xl font-extrabold font-mono text-emerald-400">{displayTotal}</div>
                      {fp?.discount_pct > 0 && (
                        <span className="text-[10px] font-mono text-amber-300">-{fp.discount_pct}% applied</span>
                      )}
                    </div>
                  </div>

                  {/* 3 Matched Constraint Chips */}
                  <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                    {Object.entries(momentResult.parsed_constraints?.hard_constraints || {}).slice(0, 2).map(([k, v]) => (
                      <span key={k} className="px-2 py-0.5 rounded-md bg-emerald-950/70 text-emerald-300 border border-emerald-800/60">
                        ✓ {String(v)}
                      </span>
                    ))}
                    {fp?.carrier_id && (
                      <span className="px-2 py-0.5 rounded-md bg-indigo-950/70 text-indigo-300 border border-indigo-800/60">
                        ✓ {fp.carrier_id} ({fp.transit_hours}h)
                      </span>
                    )}
                    {fp?.vertical_id === "apparel" && (
                      <span className="px-2 py-0.5 rounded-md bg-purple-950/70 text-purple-300 border border-purple-800/60">
                        ✓ Fit {Math.round((fp.fit_confidence_score || 0.91) * 100)}%
                      </span>
                    )}
                  </div>

                  {/* Single Collapsed Trust Glyph (Tap to Expand All 12+ Conditions) */}
                  {gate && (
                    <button
                      onClick={() => setShowGateDrawer(!showGateDrawer)}
                      className={`w-full p-2.5 rounded-xl border flex items-center justify-between text-xs font-mono font-bold transition-all ${
                        gate.passed
                          ? "bg-emerald-950/40 border-emerald-700/60 text-emerald-300"
                          : "bg-rose-950/50 border-rose-700/70 text-rose-300"
                      }`}
                    >
                      <span className="flex items-center gap-1.5">
                        {gate.passed ? <ShieldCheck className="w-4 h-4" /> : <ShieldAlert className="w-4 h-4" />}
                        {gate.passed
                          ? `Verified · ${gate.passed_count}/${gate.total_conditions} Gates + ES256 Price Lock`
                          : `Blocked · ${gate.passed_count}/${gate.total_conditions} (${gate.failed_conditions?.[0]})`}
                      </span>
                      {showGateDrawer ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </button>
                  )}

                  {showGateDrawer && gate && (
                    <div className="p-2.5 rounded-xl bg-slate-950 border border-slate-800 max-h-40 overflow-y-auto space-y-1 font-mono text-[10px]">
                      {gate.conditions.map((c: any) => (
                        <div key={c.condition_id} className="flex items-center justify-between gap-2">
                          <span className={c.passed ? "text-slate-300" : "text-rose-300 font-bold"}>
                            {c.passed ? "✓" : "✗"} {c.name}
                          </span>
                          <span className="text-slate-400 shrink-0">{String(c.observed_value)}</span>
                        </div>
                      ))}
                      {checkout?.ap2?.merchant_authorization && (
                        <div className="pt-1.5 mt-1.5 border-t border-slate-800 text-indigo-300 truncate">
                          JWS: {checkout.ap2.merchant_authorization}
                        </div>
                      )}
                    </div>
                  )}

                  {errorMsg && (
                    <div className="p-2.5 rounded-lg bg-rose-950/60 border border-rose-700 text-rose-200 text-[11px] font-mono">
                      ⛔ {errorMsg}
                    </div>
                  )}

                  {/* Settled Ledger Receipt */}
                  {settlementResult?.ok && (
                    <div className="p-3 rounded-xl bg-emerald-950/60 border border-emerald-600/70 space-y-1 font-mono text-[11px]">
                      <div className="flex items-center gap-1.5 text-emerald-300 font-bold">
                        <CheckCircle2 className="w-4 h-4" />
                        COMMITTED · Order {settlementResult.checkout?.order?.id}
                      </div>
                      <div className="text-slate-300 truncate">
                        AP2 Hash: {settlementResult.crypto_proof?.checkout_hash}
                      </div>
                      <div className="text-emerald-200 truncate">
                        Ledger SHA-256: {settlementResult.ledger_record?.current_hash}
                      </div>
                    </div>
                  )}
                </div>
              </div>

              {/* Conversational Adjust Input (Optional) */}
              {showAdjustBar && (
                <div className="flex items-center gap-1.5 bg-slate-950 border border-indigo-700 rounded-xl p-1.5">
                  <input
                    type="text"
                    value={adjustPrompt}
                    onChange={(e) => setAdjustPrompt(e.target.value)}
                    onKeyDown={(e) => e.key === "Enter" && runMoment({ overridePrompt: adjustPrompt })}
                    placeholder="e.g., 'Try olive linen instead' or 'Test 35% discount'"
                    className="flex-1 bg-transparent text-xs text-white px-2 focus:outline-none"
                  />
                  <button
                    onClick={() => runMoment({ overridePrompt: adjustPrompt })}
                    className="px-3 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-mono font-bold"
                  >
                    Re-negotiate
                  </button>
                </div>
              )}

              {/* THREE THUMB-REACHABLE BOTTOM ACTIONS (§4.2) */}
              <div className="space-y-2 pt-1 shrink-0">
                <button
                  onClick={() => setShowSignSheet(true)}
                  disabled={!checkout || Boolean(settlementResult?.ok)}
                  className="w-full py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-40 text-white font-extrabold text-sm shadow-lg shadow-emerald-900/40 flex items-center justify-center gap-2 transition-all"
                >
                  <Fingerprint className="w-5 h-5" />
                  {settlementResult?.ok ? "Order Signed & Sealed in Ledger" : `Approve & Sign (${displayTotal})`}
                </button>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={() => setShowAdjustBar(!showAdjustBar)}
                    className="py-2.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-700 font-bold text-xs"
                  >
                    Adjust (Ask Agent)
                  </button>
                  <button
                    onClick={() => { setMomentResult(null); setSettlementResult(null); setErrorMsg(null); }}
                    className="py-2.5 rounded-xl bg-slate-900 hover:bg-rose-950/60 text-slate-300 hover:text-rose-200 border border-slate-800 font-bold text-xs"
                  >
                    Decline
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Biometric AP2 Confirm Sheet (Google Pay Style — §4.2 & §5.2) */}
        {showSignSheet && checkout && (
          <div className="absolute inset-0 z-40 bg-slate-950/85 backdrop-blur-sm flex items-end">
            <div className="w-full bg-slate-900 border-t border-slate-700 rounded-t-3xl p-5 space-y-4 shadow-2xl">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Fingerprint className="w-5 h-5 text-emerald-400" />
                  <div>
                    <h3 className="font-bold text-sm text-white">AP2 Biometric Mandate Confirm</h3>
                    <span className="text-[10px] font-mono text-slate-400">
                      Signs SD-JWT CheckoutMandate + PaymentMandate
                    </span>
                  </div>
                </div>
                <button onClick={() => setShowSignSheet(false)} className="text-slate-400 hover:text-white">
                  <X className="w-5 h-5" />
                </button>
              </div>

              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 flex items-center justify-between font-mono text-xs">
                <span className="text-slate-400">Locked Total (ES256 Verified)</span>
                <span className="text-emerald-400 font-extrabold text-base">{displayTotal}</span>
              </div>

              {/* Security & Hostile Testing Controls */}
              <div className="grid grid-cols-2 gap-2 text-[10px] font-mono">
                <label className="space-y-1">
                  <span className="text-slate-400 block">Auth Channel (§5.2)</span>
                  <select
                    value={authChannel}
                    onChange={(e) => setAuthChannel(e.target.value as any)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2 py-1.5 text-slate-200"
                  >
                    <option value="device_biometric">Device Biometric (Valid)</option>
                    <option value="voice">Voice Audio (Blocked §5.2)</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400 block">Crypto Attack Test</span>
                  <select
                    value={attackMode}
                    onChange={(e) => setAttackMode(e.target.value as any)}
                    className="w-full bg-slate-950 border border-slate-800 rounded-lg px-2 py-1.5 text-slate-200"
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
                className="w-full py-3.5 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-extrabold text-sm flex items-center justify-center gap-2 shadow-lg"
              >
                <Fingerprint className="w-5 h-5" />
                {signing ? "Verifying JWS & Signing SD-JWT..." : "Confirm with Device Biometric"}
              </button>
            </div>
          </div>
        )}

        {/* Shopper Wardrobe Context Modal */}
        {showWardrobeModal && (
          <div className="absolute inset-0 z-40 bg-slate-950/85 backdrop-blur-sm flex items-center justify-center p-4">
            <div className="w-full bg-slate-900 border border-slate-700 rounded-2xl p-4 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="font-bold text-sm text-white">Shopper Wardrobe Context</h3>
                <button onClick={() => setShowWardrobeModal(false)} className="text-slate-400 hover:text-white">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <p className="text-[11px] text-slate-400">
                Persistent Firestore preference memory automatically applied to Moment queries.
              </p>
              <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 font-mono text-[11px] text-slate-300 space-y-1">
                <div>Sizes: {JSON.stringify(wardrobe?.preferred_sizes || {})}</div>
                <div>Excluded: {(wardrobe?.excluded_materials || []).join(", ") || "None"}</div>
                <div>Dietary: {(wardrobe?.dietary_preferences || []).join(", ") || "None"}</div>
                <div>Devices: {(wardrobe?.owned_devices || []).join(", ") || "None"}</div>
                <div>Pincode: {wardrobe?.default_pincode || "98101"}</div>
              </div>
              <div className="flex items-center justify-between gap-2 pt-1">
                <button
                  onClick={() => setApplyWardrobe(!applyWardrobe)}
                  className="flex-1 py-2 rounded-lg bg-indigo-600 text-white text-xs font-mono font-bold"
                >
                  {applyWardrobe ? "Disable Wardrobe" : "Enable Wardrobe"}
                </button>
                <button
                  onClick={async () => {
                    await api.clearShopperWardrobe("demo-shopper");
                    setWardrobe({});
                    setApplyWardrobe(false);
                  }}
                  className="px-3 py-2 rounded-lg bg-rose-950 text-rose-300 border border-rose-800 text-xs font-mono font-bold flex items-center gap-1"
                >
                  <Trash2 className="w-3.5 h-3.5" /> Wipe
                </button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
