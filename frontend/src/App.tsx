import React, { useState } from "react";
import { Header, NavTab } from "./components/Header";
import { TransactionTheatre } from "./components/TransactionTheatre";
import { ProductBrain } from "./components/ProductBrain";
import { PromiseInspector } from "./components/PromiseInspector";
import { LedgerExplorer } from "./components/LedgerExplorer";
import { ControlTower } from "./components/ControlTower";
import { FraudQueue } from "./components/FraudQueue";
import { GovernanceConsole } from "./components/GovernanceConsole";
import { MobileShopperAgent } from "./components/MobileShopperAgent";
import { EmbeddedCheckoutWidget, HostMomentSimulator } from "./components/EmbeddedCheckoutSurface";

export default function App() {
  const pathname = typeof window !== "undefined" ? window.location.pathname : "/";

  // Standalone Moment Commerce Surfaces (Mobile Shopper Agent, UCP Embedded Checkout, Host Simulator)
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

  // Default Landing Surface: Live Data-Driven Merchant Control Tower
  const [activeTab, setActiveTab] = useState<NavTab>("tower");

  return (
    <div className="min-h-screen bg-[#090d16] text-slate-100 flex flex-col selection:bg-indigo-600 selection:text-white font-sans antialiased">
      {/* Sticky Header with Navigation, Cloud Badges & Moment Surface Launchers */}
      <Header activeTab={activeTab} onSelectTab={setActiveTab} />

      {/* Main Content Viewport */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        {activeTab === "tower" && <ControlTower />}
        {activeTab === "theatre" && <TransactionTheatre />}
        {activeTab === "brain" && <ProductBrain />}
        {activeTab === "promise" && <PromiseInspector />}
        {activeTab === "ledger" && <LedgerExplorer />}
        {activeTab === "fraud" && <FraudQueue />}
        {activeTab === "governance" && <GovernanceConsole />}
      </main>

      {/* Persistent Global Footer */}
      <footer className="border-t border-slate-800 bg-[#0c101a] py-5 text-xs font-mono text-slate-400 text-center">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between gap-2.5">
          <span className="text-slate-300">
            VITRINE: UCP 2026-08-25 (4 Transports: REST · MCP · A2A · Embedded) + Firestore/BigQuery + 12-Gate Bounded Autonomy
          </span>
          <span className="text-indigo-400 font-semibold">
            AP2 Cryptographic Mandates (ES256 / SD-JWT) · Fit Assurance #12 · SHA-256 Audit Ledger
          </span>
        </div>
      </footer>
    </div>
  );
}
