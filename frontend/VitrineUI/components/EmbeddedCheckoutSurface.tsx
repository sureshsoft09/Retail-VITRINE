import React, { useEffect, useState } from "react";
import { CheckCircle2, Fingerprint, ShieldCheck, Play, Sparkles, Terminal } from "lucide-react";
import { api } from "../api";

/**
 * UCP `embedded` Transport Micro-Widget (/embed/checkout/:checkout_id).
 * Zero-chrome checkout surface designed to render directly inside an external AI
 * assistant or video moment (Gemini, YouTube, Search) via `window.postMessage`.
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
      <div className="min-h-screen bg-[#090d16] text-rose-300 p-4 font-mono text-xs flex items-center justify-center">
        UCP Embedded Error: {err}
      </div>
    );
  }
  if (!data) {
    return (
      <div className="min-h-screen bg-[#090d16] text-slate-400 p-4 font-mono text-xs flex items-center justify-center">
        Loading UCP Embedded Checkout ({checkoutId})...
      </div>
    );
  }

  const checkout = data.checkout;
  const fp = data.vitrine_context?.final_promise || {};
  const gate = data.vitrine_context?.gate_result || {};
  const runtime = data.vitrine_context?.orchestration_runtime;
  const totalMinor = checkout?.totals?.find((t: any) => t.type === "total")?.amount || 0;

  return (
    <div className="min-h-screen bg-[#0b101d] text-slate-100 p-4 flex flex-col justify-between font-sans">
      <div className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-indigo-950 text-indigo-300 border border-indigo-700/60">
            UCP EMBEDDED · {runtime === "vertex_ai_agent_engine" ? "AGENT ENGINE" : runtime === "cloud_run_adk_agents" ? "LIVE ADK" : "FAST MODE"}
          </span>
          <span className="text-[10px] font-mono text-emerald-400 font-bold flex items-center gap-1">
            <ShieldCheck className="w-3.5 h-3.5" /> {gate.passed_count || 12}/{gate.total_conditions || 12} Gates
          </span>
        </div>

        <div className="p-3.5 rounded-xl bg-slate-900 border border-slate-800 space-y-2">
          <div className="flex items-start justify-between gap-2">
            <div>
              <span className="text-[10px] font-mono text-slate-400">{fp.sku || checkout?.line_items?.[0]?.item?.id}</span>
              <h2 className="text-sm font-extrabold text-white">
                {fp.product_title || checkout?.line_items?.[0]?.item?.title}
              </h2>
            </div>
            <span className="text-lg font-extrabold font-mono text-emerald-400">
              ${(totalMinor / 100).toFixed(2)}
            </span>
          </div>
          <div className="text-[11px] font-mono text-slate-400">
            Node: <strong className="text-slate-200">{fp.fulfilment_node_id || "DC-NORTH"}</strong> · Carrier:{" "}
            <strong className="text-slate-200">{fp.carrier_id || "FedEx-Express"}</strong>
          </div>
          <div className="text-[10px] font-mono text-indigo-300 truncate">
            ES256 Price Lock: {checkout?.ap2?.merchant_authorization}
          </div>
        </div>

        {settled?.ok && (
          <div className="p-3 rounded-xl bg-emerald-950/70 border border-emerald-600/70 font-mono text-[11px] space-y-1">
            <div className="text-emerald-300 font-bold flex items-center gap-1.5">
              <CheckCircle2 className="w-4 h-4" /> Settled via AP2 · {settled.checkout?.order?.id}
            </div>
            <div className="text-slate-300 truncate">Ledger SHA-256: {settled.ledger_record?.current_hash}</div>
          </div>
        )}
      </div>

      <button
        onClick={handleConfirm}
        disabled={signing || Boolean(settled?.ok)}
        className="w-full py-3 rounded-xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-extrabold text-xs flex items-center justify-center gap-2 shadow-lg mt-3"
      >
        <Fingerprint className="w-4 h-4" />
        {settled?.ok ? "Committed Inside Host Surface" : signing ? "Signing AP2 Mandates..." : "1-Tap AP2 Confirm (Stay in App)"}
      </button>
    </div>
  );
};

/**
 * Host Moment Simulator (/embed-demo):
 * Demonstrates VITRINE's `transport: "embedded"` rendering directly inside a simulated
 * YouTube / AI Assistant surface—proving shoppers never have to leave the moment!
 */
export const HostMomentSimulator: React.FC = () => {
  const [checkoutId, setCheckoutId] = useState<string | null>(() => {
    const p = new URLSearchParams(window.location.search);
    return p.get("checkout_id");
  });
  const [creating, setCreating] = useState(false);
  const [executionMode, setExecutionMode] = useState<"live_multi_agent" | "fast_deterministic">("live_multi_agent");
  const [events, setEvents] = useState<any[]>([]);

  useEffect(() => {
    const onMsg = (ev: MessageEvent) => {
      if (ev.data && typeof ev.data === "object" && String(ev.data.type || "").startsWith("ucp.embedded.")) {
        setEvents((prev) => [{ ts: new Date().toLocaleTimeString(), ...ev.data }, ...prev]);
      }
    };
    window.addEventListener("message", onMsg);
    return () => window.removeEventListener("message", onMsg);
  }, []);

  const launchMomentEmbed = async (preset: string) => {
    setCreating(true);
    try {
      const res = await api.executeMoment({
        preset_moment: preset,
        apply_wardrobe: true,
        execution_mode: executionMode,
      });
      if (res.ok && res.checkout?.id) {
        setCheckoutId(res.checkout.id);
        setEvents((prev) => [
          {
            ts: new Date().toLocaleTimeString(),
            type: "host.moment.triggered",
            preset,
            runtime: res.orchestration_runtime,
            checkout_id: res.checkout.id,
            latency_ms: res.moment_latency_ms,
          },
          ...prev,
        ]);
      } else if (res.error) {
        setEvents((prev) => [
          { ts: new Date().toLocaleTimeString(), type: "vitrine.gate.blocked", preset, runtime: res.orchestration_runtime, error: res.error.message },
          ...prev,
        ]);
      }
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#070a13] text-slate-100 p-6 font-sans">
      <div className="max-w-6xl mx-auto space-y-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div>
            <span className="text-[11px] font-mono font-bold text-indigo-400 uppercase tracking-wider">
              UCP Transport #4 · Embedded Surface Simulator
            </span>
            <h1 className="text-xl font-extrabold text-white mt-0.5">
              Render VITRINE Inside Any Host Moment (YouTube · Gemini · Search)
            </h1>
            <p className="text-xs text-slate-400 mt-1">
              Shoppers never leave the host app. VITRINE renders its verified Decision Card via iframe + postMessage handshake.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex rounded-lg bg-slate-900 border border-slate-800 p-0.5 text-xs font-mono">
              <button
                onClick={() => setExecutionMode("live_multi_agent")}
                disabled={creating}
                className={`px-2.5 py-1.5 rounded-md font-bold transition-all ${
                  executionMode === "live_multi_agent"
                    ? "bg-indigo-600 text-white shadow"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Live Multi-Agent
              </button>
              <button
                onClick={() => setExecutionMode("fast_deterministic")}
                disabled={creating}
                className={`px-2.5 py-1.5 rounded-md font-bold transition-all ${
                  executionMode === "fast_deterministic"
                    ? "bg-emerald-600 text-white shadow"
                    : "text-slate-400 hover:text-slate-200"
                }`}
              >
                Fast Mode
              </button>
            </div>
            <a href="/shopper" className="px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-xs font-mono text-slate-200">
              Mobile Shopper
            </a>
            <a href="/" className="px-3 py-2 rounded-lg bg-indigo-600 text-white text-xs font-mono font-bold">
              Merchant Console
            </a>
          </div>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Simulated Host Video / AI Surface */}
          <div className="lg:col-span-7 bg-slate-900 border border-slate-800 rounded-2xl p-5 space-y-4">
            <div className="aspect-video rounded-xl bg-gradient-to-br from-indigo-950 via-slate-950 to-purple-950 border border-slate-800 flex flex-col items-center justify-center p-6 text-center space-y-3">
              <div className="w-14 h-14 rounded-full bg-white/10 border border-white/20 flex items-center justify-center">
                <Play className="w-6 h-6 text-white ml-0.5" />
              </div>
              <h2 className="text-lg font-bold text-white">Simulated Host App Surface (e.g. YouTube / Gemini Moment)</h2>
              <p className="text-xs text-slate-300 max-w-md">
                {creating
                  ? executionMode === "live_multi_agent"
                    ? "Invoking Vertex AI Agent Engine → 4 ADK Sub-Agents → 3 Cloud Run MCPs → Post-Agent 12-Gate → ES256 Lock (15–35s)..."
                    : "Running Fast Mode UCP 12-Gate + ES256 Price Lock..."
                  : "Click a moment below to trigger UCP discovery, run VITRINE's Live Multi-Agent + 12-Gate + ES256 Price Lock, and mount VITRINE's Embedded Checkout Card directly on the right."}
              </p>
              <div className="flex flex-wrap justify-center gap-2 pt-2">
                <button
                  onClick={() => launchMomentEmbed("fashion_reel_screenshot")}
                  disabled={creating}
                  className="px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-mono font-bold flex items-center gap-1.5"
                >
                  <Sparkles className="w-3.5 h-3.5" /> Runway Silk Moment
                </button>
                <button
                  onClick={() => launchMomentEmbed("laptop_desk_photo")}
                  disabled={creating}
                  className="px-3.5 py-2 rounded-lg bg-sky-600 hover:bg-sky-500 text-white text-xs font-mono font-bold"
                >
                  100W GaN Desk Moment
                </button>
                <button
                  onClick={() => launchMomentEmbed("recipe_reel_screenshot")}
                  disabled={creating}
                  className="px-3.5 py-2 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-mono font-bold"
                >
                  GF Pasta Recipe Moment
                </button>
              </div>
            </div>

            {/* Live postMessage Event Log */}
            <div className="bg-slate-950 border border-slate-800 rounded-xl p-4 space-y-2">
              <div className="flex items-center gap-2 text-xs font-mono font-bold text-slate-300">
                <Terminal className="w-4 h-4 text-emerald-400" />
                <span>Host ↔ VITRINE Embedded postMessage Log</span>
              </div>
              <div className="space-y-1.5 max-h-36 overflow-y-auto font-mono text-[11px]">
                {events.length === 0 ? (
                  <span className="text-slate-500">Trigger a moment to watch real UCP embedded lifecycle events...</span>
                ) : (
                  events.map((e, i) => (
                    <div key={i} className="text-emerald-300 bg-slate-900/80 px-2.5 py-1.5 rounded border border-slate-800 truncate">
                      [{e.ts}] {JSON.stringify(e)}
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>

          {/* Embedded VITRINE Checkout Frame */}
          <div className="lg:col-span-5 bg-slate-900 border border-indigo-700/50 rounded-2xl p-4 flex flex-col">
            <span className="text-[11px] font-mono text-indigo-300 font-bold mb-2">
              Embedded Merchant Iframe (/embed/checkout/{checkoutId || "..."})
            </span>
            {checkoutId ? (
              <iframe
                key={checkoutId}
                src={`/embed/checkout/${checkoutId}`}
                title="VITRINE Embedded UCP Checkout"
                className="w-full h-[380px] rounded-xl border border-slate-800 bg-[#0b101d]"
              />
            ) : (
              <div className="flex-1 min-h-[360px] rounded-xl border border-dashed border-slate-700 flex items-center justify-center text-xs font-mono text-slate-500 text-center p-6">
                Select a Host Moment on the left to mount VITRINE's UCP Embedded Checkout Widget here.
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
