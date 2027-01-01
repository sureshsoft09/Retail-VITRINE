import React, { useState, useEffect } from "react";
import { Header, NavTab } from "./components/Header";
import { AgentCommerceExchange } from "./components/AgentCommerceExchange";
import { ProductBrain } from "./components/ProductBrain";
import { PromiseInspector } from "./components/PromiseInspector";
import { LedgerExplorer } from "./components/LedgerExplorer";
import { ControlTower } from "./components/ControlTower";
import { FraudQueue } from "./components/FraudQueue";
import { GovernanceConsole } from "./components/GovernanceConsole";
import { VirtualTryOnStudio } from "./components/VirtualTryOnStudio";
import { MobileShopperAgent } from "./components/MobileShopperAgent";
import { EmbeddedCheckoutWidget, HostMomentSimulator } from "./components/EmbeddedCheckoutSurface";
import { useVitrineStore } from "./store";
import { api } from "./api";
import { PauseCircle, ShieldCheck, Sliders, ShieldAlert, Shirt } from "lucide-react";

export default function App() {
  const pathname = typeof window !== "undefined" ? window.location.pathname : "/";

  // Standalone Moment Commerce Surfaces (/shopper, /moment, /embed/checkout/:id, /embed-demo)
  if (pathname === "/shopper" || pathname === "/moment") {
    return <MobileShopperAgent />;
  }
  if (pathname.startsWith("/embed/checkout/")) {
    const checkoutId = pathname.replace("/embed/checkout/", "").split("/")[0];
    return <EmbeddedCheckoutWidget checkoutId={checkoutId} />;
  }
  if (pathname === "/embed-demo") {
    return <HostMomentSimulator />;
  }

  const [activeTab, setActiveTab] = useState<NavTab>("tower");
  const {
    killSwitchActive,
    setKillSwitchActive,
    setPolicySliders,
    maxOrderUSD,
    discountCapPct,
    marginFloorPct,
    fraudRecords,
    setLedgerCommitments,
  } = useVitrineStore();

  useEffect(() => {
    api
      .getLedger()
      .then((records) => {
        if (Array.isArray(records) && records.length > 0) {
          setLedgerCommitments(records);
        }
      })
      .catch(() => {});

    api
      .getAutonomyPolicy()
      .then((cfg) => {
        if (cfg) {
          setPolicySliders({
            maxOrderUSD: cfg.max_order_usd ?? 250,
            discountCapPct: cfg.max_discount_pct ?? 15,
            marginFloorPct: cfg.margin_floor_pct ?? 18,
          });
          if (typeof cfg.kill_switch_active === "boolean") {
            setKillSwitchActive(cfg.kill_switch_active);
          }
        }
      })
      .catch(() => {});
  }, [setLedgerCommitments, setPolicySliders, setKillSwitchActive]);

  const quarantinedCount = fraudRecords.filter((r) => r.status === "QUARANTINED").length;

  const tabTitles: Record<NavTab, string> = {
    tower: "Control Tower",
    vto: "Virtual Try-On Studio",
    brain: "Product Brain",
    theatre: "Agent Commerce Exchange",
    promise: "Promise Intelligence",
    ledger: "Audit Ledger",
    fraud: "Buyer Trust Sentinel",
    governance: "Governance Guardrails",
  };

  return (
    <div className="h-screen w-full overflow-hidden bg-[#F8F7F4] text-[#141413] flex selection:bg-[#15803D] selection:text-white font-sans antialiased">
      {/* Left Sidebar Navigation */}
      <Header activeTab={activeTab} onSelectTab={setActiveTab} />

      {/* Main Content Shell */}
      <div className="flex-1 h-screen overflow-y-auto flex flex-col min-w-0">
        {/* Crisp Minimal Top Bar */}
        <header className="sticky top-0 z-30 bg-white/95 backdrop-blur-md border-b border-[#E6E2D8]">
          <div className="w-full max-w-[1480px] mx-auto px-5 sm:px-7 py-3 flex items-center justify-between gap-3">
            <h2 className="font-serif font-bold text-lg text-[#141413] tracking-tight">
              {tabTitles[activeTab]}
            </h2>

            <div className="flex items-center gap-2">
              {activeTab === "brain" && (
                <button
                  onClick={() => setActiveTab("vto")}
                  className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#FAF9F6] hover:bg-[#F3F0EA] text-[#141413] border border-[#DDD7CB] text-xs font-semibold"
                >
                  <Shirt className="w-3.5 h-3.5 text-[#4338CA]" /> Virtual Try-On →
                </button>
              )}

              {(activeTab === "governance" || activeTab === "fraud") && (
                <div className="hidden sm:flex items-center p-0.5 rounded-lg bg-[#F5F3EE] border border-[#E2DDD2] text-xs">
                  <button
                    onClick={() => setActiveTab("governance")}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md font-semibold ${
                      activeTab === "governance" ? "bg-white text-[#141413] shadow-xs" : "text-[#6B655D]"
                    }`}
                  >
                    <Sliders className="w-3.5 h-3.5 text-[#15803D]" /> Guardrails
                  </button>
                  <button
                    onClick={() => setActiveTab("fraud")}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md font-semibold ${
                      activeTab === "fraud" ? "bg-white text-[#141413] shadow-xs" : "text-[#6B655D]"
                    }`}
                  >
                    <ShieldAlert className="w-3.5 h-3.5 text-rose-600" /> Sentinel ({quarantinedCount})
                  </button>
                </div>
              )}

              <button
                onClick={() => setActiveTab("governance")}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#FAF9F6] hover:bg-[#F3F0EA] text-[#292524] border border-[#E6E2D8] text-xs font-mono"
                title="Active Merchant Guardrails"
              >
                <ShieldCheck className="w-3.5 h-3.5 text-[#15803D]" />
                <span>
                  ${maxOrderUSD} · {discountCapPct}% Cap · {marginFloorPct}% Floor
                </span>
              </button>
            </div>
          </div>
        </header>

        {/* Kill Switch Banner */}
        {killSwitchActive && (
          <div className="bg-rose-700 text-white border-b border-rose-800">
            <div className="w-full max-w-[1480px] mx-auto px-5 sm:px-7 py-2.5 flex items-center justify-between gap-3 text-xs">
              <div className="flex items-center gap-2 font-semibold">
                <PauseCircle className="w-4 h-4 shrink-0" />
                <span>Autonomous Commerce Paused — Global Kill Switch Active</span>
              </div>
              <button
                onClick={() => setKillSwitchActive(false)}
                className="px-3 py-1 rounded-lg bg-white text-rose-800 font-bold text-xs"
              >
                Resume
              </button>
            </div>
          </div>
        )}

        {/* Main Workspace */}
        <main className="flex-1 w-full max-w-[1480px] mx-auto px-5 sm:px-7 py-6">
          {activeTab === "tower" && <ControlTower onNavigate={setActiveTab} />}
          {activeTab === "brain" && <ProductBrain />}
          {activeTab === "vto" && <VirtualTryOnStudio onNavigate={setActiveTab} />}
          {activeTab === "theatre" && <AgentCommerceExchange onNavigate={setActiveTab} />}
          {activeTab === "promise" && <PromiseInspector />}
          {activeTab === "ledger" && <LedgerExplorer />}
          {activeTab === "fraud" && <FraudQueue onSwitchToGovernance={() => setActiveTab("governance")} />}
          {activeTab === "governance" && <GovernanceConsole onSwitchToSentinel={() => setActiveTab("fraud")} />}
        </main>

        {/* Minimal Footer */}
        <footer className="border-t border-[#E6E2D8] bg-white py-3 text-[11px] text-[#78716C] mt-auto">
          <div className="w-full max-w-[1480px] mx-auto px-5 sm:px-7 flex items-center justify-between gap-2">
            <span className="font-serif font-bold text-[#141413]">
              VITRINE <span className="font-sans font-normal text-[#78716C]">· Merchant Trust Layer for Agentic Commerce</span>
            </span>
            <span className="font-mono text-[10px]">UCP 2026-08-25 · AP2 SD-JWT · Vertex AI Agent Engine</span>
          </div>
        </footer>
      </div>
    </div>
  );
}
