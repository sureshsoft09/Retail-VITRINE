import React, { useState, useEffect } from "react";
import {
  Sparkles,
  Eye,
  EyeOff,
  CheckCircle2,
  AlertCircle,
  Search,
  FileText,
  ShieldCheck,
  Wand2,
  ArrowRight,
  Layers,
  Award,
  BookOpen,
  Check,
  X,
  RotateCcw,
  RefreshCw,
} from "lucide-react";
import { api } from "../api";
import { Product } from "../types";
import { useVitrineStore } from "../store";

const FALLBACK_CATALOG: Product[] = [
  {
    sku: "SKU-4829-SILK-BLOUSE",
    title: "100% Mulberry Silk Draped Blouse — Ivory",
    description:
      "Tailored Italian mulberry silk blouse with mother-of-pearl cuff closures and fluid French-seamed drape.",
    price: 128.0,
    category: "Womenswear / Tops & Blouses",
    raw_attributes: {
      title: "Silk Blouse Ivory",
      price: "$128.00",
      color: "Ivory",
      size_available: "S, M, L",
    },
    enriched_attributes: {
      fabric_composition: {
        value: "100% Grade-6A Mulberry Silk (19 Momme)",
        confidence: 0.99,
        provenance: "Garment Care Label Inspection",
        regulated: true,
      },
      size_m_chest_width: {
        value: "21.0 in (53.3 cm) — True to Size",
        confidence: 0.97,
        provenance: "Merchandising Size Spec Sheet",
        regulated: false,
      },
      care_instructions: {
        value: "Dry Clean Only (Perchloroethylene-Free)",
        confidence: 0.99,
        provenance: "Garment Care Label Inspection",
        regulated: true,
      },
      weave_and_finish: {
        value: "Lustrous Charmeuse Satin Weave · Breathable",
        confidence: 0.95,
        provenance: "Studio Garment Photography",
        regulated: false,
      },
      country_of_origin: {
        value: "Woven in Como, Italy · Certified Mill #14",
        confidence: 0.98,
        provenance: "Supplier Mill Certificate",
        regulated: true,
      },
      styling_occasion: {
        value: "Executive Business, Evening & Bridal Trousseau",
        confidence: 0.94,
        provenance: "Merchandising Style Guide",
        regulated: false,
      },
    },
  },
  {
    sku: "SKU-4830-SILK-SHIRT",
    title: "Relaxed French Linen-Silk Shirt — Ivory",
    description:
      "Breathable linen-silk blend button-down with relaxed shoulder line and natural mother-of-pearl buttons.",
    price: 134.0,
    category: "Womenswear / Shirts & Tailoring",
    raw_attributes: {
      title: "Linen Silk Shirt",
      price: "$134.00",
      color: "Ivory",
      size_available: "XS, S, M, L",
    },
    enriched_attributes: {
      fabric_composition: {
        value: "70% Normandy Flax Linen, 30% Mulberry Silk",
        confidence: 0.99,
        provenance: "Garment Care Label Inspection",
        regulated: true,
      },
      size_m_chest_width: {
        value: "21.5 in (54.6 cm) — Relaxed Tailored Fit",
        confidence: 0.97,
        provenance: "Merchandising Size Spec Sheet",
        regulated: false,
      },
      care_instructions: {
        value: "Gentle Cold Hand Wash or Dry Clean",
        confidence: 0.98,
        provenance: "Garment Care Label Inspection",
        regulated: true,
      },
      weave_and_finish: {
        value: "Lightweight Slub-Silk Poplin · High Breathability",
        confidence: 0.95,
        provenance: "Studio Garment Photography",
        regulated: false,
      },
      country_of_origin: {
        value: "Woven in Lyon, France · OEKO-TEX Standard 100",
        confidence: 0.99,
        provenance: "Supplier Mill Certificate",
        regulated: true,
      },
      substitution_compatibility: {
        value: "96% Match for SKU-4829 (Ivory · Size M · Natural Silk)",
        confidence: 0.96,
        provenance: "Merchandising Fit Verification",
        regulated: false,
      },
    },
  },
  {
    sku: "SKU-4831-SILK-CAMI",
    title: "Bias-Cut Mulberry Silk Camisole — Champagne Ivory",
    description:
      "Double-layered bias-cut silk camisole with adjustable French rouleau straps.",
    price: 96.0,
    category: "Womenswear / Layering Essentials",
    raw_attributes: {
      title: "Silk Camisole",
      price: "$96.00",
      color: "Champagne",
    },
    enriched_attributes: {
      fabric_composition: {
        value: "100% Mulberry Silk (22 Momme Double Georgette)",
        confidence: 0.99,
        provenance: "Garment Care Label Inspection",
        regulated: true,
      },
      size_m_chest_width: {
        value: "19.5 in (49.5 cm) — Bias Stretch Fit",
        confidence: 0.96,
        provenance: "Merchandising Size Spec Sheet",
        regulated: false,
      },
      care_instructions: {
        value: "Dry Clean or Cold Silk Detergent Wash",
        confidence: 0.98,
        provenance: "Garment Care Label Inspection",
        regulated: true,
      },
      weave_and_finish: {
        value: "Matte Crepe Back Satin · Non-Sheer Lined Bodice",
        confidence: 0.96,
        provenance: "Studio Garment Photography",
        regulated: false,
      },
    },
  },
];

export const ProductBrain: React.FC = () => {
  const { brainMode, setBrainMode } = useVitrineStore();

  const [products, setProducts] = useState<any[]>(FALLBACK_CATALOG);
  const [coverageSummary, setCoverageSummary] = useState<any | null>(null);
  const [activeVertical, setActiveVertical] = useState<"all" | "apparel" | "electronics" | "grocery_qcommerce">("all");
  const [selectedSku, setSelectedSku] = useState<string>("SKU-4829-SILK-BLOUSE");
  const [isDrawerOpen, setIsDrawerOpen] = useState<boolean>(false);
  const [enriching, setEnriching] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [actionBanner, setActionBanner] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("Mulberry Silk");
  const [liveSearchStats, setLiveSearchStats] = useState<{ raw: number; enriched: number; matchedSkus: string[] }>({
    raw: 0,
    enriched: 2,
    matchedSkus: ["SKU-4829-SILK-BLOUSE", "SKU-4830-SILK-SHIRT"],
  });

  const loadCatalogProducts = async (vertical: string = activeVertical) => {
    try {
      const res = await api.listCatalogProducts(vertical);
      if (res && Array.isArray(res.products) && res.products.length > 0) {
        setProducts(res.products);
        setCoverageSummary(res.coverage_summary || null);
      }
    } catch {
      // keep fallback
    }
  };

  const runLiveSearchBenchmark = async (q: string = searchQuery) => {
    const cleaned = q.trim();
    if (!cleaned) return;
    try {
      const [rawRes, enrRes] = await Promise.all([
        api.searchCatalogue(cleaned, "raw"),
        api.searchCatalogue(cleaned, "enriched"),
      ]);
      setLiveSearchStats({
        raw: rawRes.total_results ?? 0,
        enriched: enrRes.total_results ?? 0,
        matchedSkus: (enrRes.results || []).slice(0, 4).map((p: any) => p.sku),
      });
    } catch {
      // graceful
    }
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsDrawerOpen(false);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  useEffect(() => {
    loadCatalogProducts(activeVertical);
  }, [activeVertical]);

  useEffect(() => {
    runLiveSearchBenchmark(searchQuery);
  }, [searchQuery, brainMode]);

  const activeProduct =
    products.find((p) => p.sku === selectedSku) || products[0] || FALLBACK_CATALOG[0];

  const handleResetArrivals = async () => {
    setResetting(true);
    setActionBanner(null);
    try {
      const res = await api.resetDemoArrivals();
      setCoverageSummary(res.coverage_summary || null);
      setActionBanner(
        `Simulated ${res.reset_count} new unindexed arrivals (${(res.reset_skus || []).join(", ")}) back to RAW_PENDING in Firestore. Click "Re-Index Pending" to extract attributes live.`
      );
      await loadCatalogProducts(activeVertical);
      await runLiveSearchBenchmark(searchQuery);
    } catch (err: any) {
      setActionBanner(`Reset failed: ${err.message}`);
    } finally {
      setResetting(false);
    }
  };

  const handleReindexPending = async () => {
    setEnriching(true);
    setActionBanner(null);
    try {
      const res = await api.reindexCatalog();
      setCoverageSummary(res.coverage_summary || null);
      setBrainMode("enriched");
      setActionBanner(
        `Gemini Vision Re-Index complete: enriched ${res.reindexed_count ?? 0} pending SKU(s) -> Catalog coverage is now ${res.coverage_summary?.coverage_pct ?? 100}% across Firestore & BigQuery.`
      );
      await loadCatalogProducts(activeVertical);
      await runLiveSearchBenchmark(searchQuery);
    } catch (err: any) {
      setActionBanner(`Re-index failed: ${err.message}`);
    } finally {
      setEnriching(false);
    }
  };

  const handleEnhanceCatalog = async () => {
    setBrainMode("enriched");
    await handleReindexPending();
  };

  const isEnriched = brainMode === "enriched";

  const storySteps = [
    {
      step: 1,
      title: "Before Enhancement",
      metric: "41% Completeness",
      desc: "Raw supplier feed only has title, price, and generic color.",
      active: !isEnriched,
      done: isEnriched,
    },
    {
      step: 2,
      title: "Missing Attributes",
      metric: "0 Agent Matches",
      desc: "Invisible to AI Buyer Agents due to missing fabric weight, chest specs & care rules.",
      active: !isEnriched,
      done: isEnriched,
    },
    {
      step: 3,
      title: "Product Brain Enriched",
      metric: "92% Agent-Ready",
      desc: "Verified from garment care labels, studio imagery & supplier mill certificates.",
      active: isEnriched,
      done: isEnriched,
    },
    {
      step: 4,
      title: "Products Become Discoverable",
      metric: "3 of 3 Ranked by Agents",
      desc: "AI Buyer Agents and shoppers match exact specifications with 99% confidence.",
      active: isEnriched,
      done: isEnriched,
    },
  ];

  return (
    <div className="space-y-5">
      {/* COMPACT OPTION 1 HEADER & LIVE FIRESTORE CATALOG COVERAGE */}
      <div className="bg-white border border-[#E6E2D8] rounded-2xl p-5 shadow-xs space-y-4">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <h2 className="font-serif font-bold text-xl text-[#141413]">
                Product Brain
              </h2>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-bold bg-[#ECFDF5] text-[#15803D] border border-[#BBF7D0]">
                {coverageSummary?.enriched_skus ?? 15}/{coverageSummary?.total_skus ?? 21} Agent-Ready ({coverageSummary?.coverage_pct ?? 71.4}%)
              </span>
            </div>
            <p className="text-xs text-[#6B665E] mt-0.5">
              Gemini Vision attribute extraction turning raw supplier feeds into structured, agent-discoverable catalog intelligence.
            </p>
          </div>

          {/* Toggle Raw vs Enriched + Live Reset / Re-Index */}
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <div className="inline-flex rounded-xl bg-[#F8F7F4] p-1 border border-[#E6E2D8]">
              <button
                onClick={() => setBrainMode("raw")}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer flex items-center gap-1.5 ${
                  !isEnriched
                    ? "bg-white text-[#141413] shadow-2xs border border-[#E6E2D8]"
                    : "text-[#6B665E] hover:text-[#141413]"
                }`}
              >
                <EyeOff className="w-3.5 h-3.5 text-[#B45309]" />
                <span>Raw Feed</span>
              </button>
              <button
                onClick={() => setBrainMode("enriched")}
                className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer flex items-center gap-1.5 ${
                  isEnriched
                    ? "bg-[#141413] text-white shadow-2xs"
                    : "text-[#6B665E] hover:text-[#141413]"
                }`}
              >
                <Sparkles className="w-3.5 h-3.5 text-[#86EFAC]" />
                <span>Enriched</span>
              </button>
            </div>

            <button
              onClick={handleResetArrivals}
              disabled={resetting}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-[#F8F7F4] hover:bg-[#EFECE4] text-[#141413] border border-[#E6E2D8] text-xs font-semibold transition-all cursor-pointer disabled:opacity-60"
            >
              <RotateCcw className={`w-3.5 h-3.5 text-[#B45309] ${resetting ? "animate-spin" : ""}`} />
              <span>{resetting ? "Resetting..." : "Simulate Arrivals"}</span>
            </button>

            <button
              onClick={handleReindexPending}
              disabled={enriching}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-[#15803D] hover:bg-[#166534] text-white text-xs font-semibold shadow-2xs transition-all cursor-pointer disabled:opacity-60"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${enriching ? "animate-spin" : ""}`} />
              <span>
                {enriching
                  ? "Re-Indexing..."
                  : `Re-Index Pending (${coverageSummary?.raw_pending_skus ?? 6})`}
              </span>
            </button>
          </div>
        </div>

        {/* COMPACT 4-KPI LIVE TELEMETRY STRIP */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5 pt-3 border-t border-[#F0ECE3]">
          <div className="px-3 py-2 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Live Catalog</div>
            <div className="text-base font-serif font-bold text-[#141413] mt-0.5">
              {coverageSummary?.total_skus ?? products.length} SKUs <span className="text-[11px] font-sans font-normal text-[#6B665E]">· 3 Verticals</span>
            </div>
          </div>
          <div className="px-3 py-2 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Agent Coverage</div>
            <div className={`text-base font-serif font-bold mt-0.5 ${isEnriched ? "text-[#15803D]" : "text-[#B45309]"}`}>
              {isEnriched ? `${coverageSummary?.coverage_pct ?? 71.4}%` : "41.0%"} <span className="text-[11px] font-sans font-normal text-[#6B665E]">{isEnriched ? "Enriched" : "Raw Only"}</span>
            </div>
          </div>
          <div className="px-3 py-2 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Pending Vision Index</div>
            <div className="text-base font-serif font-bold text-[#141413] mt-0.5">
              {coverageSummary?.raw_pending_skus ?? 6} SKUs
            </div>
          </div>
          <div className="px-3 py-2 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8]">
            <div className="text-[10px] font-bold uppercase tracking-wider text-[#6B665E]">Search Lift</div>
            <div className={`text-base font-serif font-bold mt-0.5 ${isEnriched ? "text-[#15803D]" : "text-[#B91C1C]"}`}>
              {liveSearchStats.enriched} Enriched <span className="text-[11px] font-sans font-normal text-[#6B665E]">vs {liveSearchStats.raw} Raw</span>
            </div>
          </div>
        </div>

        {actionBanner && (
          <div className="px-3.5 py-2.5 rounded-xl bg-[#ECFDF5] border border-[#BBF7D0] text-[#14532D] text-xs font-medium flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-[#15803D] shrink-0" />
              <span>{actionBanner}</span>
            </div>
            <button onClick={() => setActionBanner(null)} className="underline text-[#15803D] text-[11px] cursor-pointer">
              Dismiss
            </button>
          </div>
        )}
      </div>

      {/* HIGHLIGHTED: LIVE CUSTOMER & PERSONAL SHOPPER SEARCH TEST */}
      <div
        className={`rounded-2xl border p-5 shadow-xs transition-all ${
          isEnriched
            ? "bg-white border-[#BBF7D0]"
            : "bg-white border-[#FDE68A]"
        }`}
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3.5 mb-3.5 border-b border-[#F0ECE3]">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-[#EEF2FF] text-[#4338CA] border border-[#C7D2FE] flex items-center justify-center shrink-0">
              <Search className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-serif font-bold text-base text-[#141413]">
                Live Customer & Personal Shopper Search Test
              </h3>
              <p className="text-[11px] text-[#6B665E]">
                Compare live Firestore discoverability between Raw Supplier Feed and Product Brain Enriched Index.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            {isEnriched ? (
              <span className="px-3 py-1 rounded-full bg-[#ECFDF5] text-[#15803D] border border-[#BBF7D0] text-xs font-bold flex items-center gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5" />
                <span>{liveSearchStats.enriched} Enriched Matches (vs {liveSearchStats.raw} Raw)</span>
              </span>
            ) : (
              <span className="px-3 py-1 rounded-full bg-[#FFFBEB] text-[#B45309] border border-[#FDE68A] text-xs font-bold flex items-center gap-1.5">
                <AlertCircle className="w-3.5 h-3.5" />
                <span>{liveSearchStats.raw} Raw ({liveSearchStats.enriched} When Enriched)</span>
              </span>
            )}
          </div>
        </div>

        {/* Search Input Bar + Action Button */}
        <div className="space-y-3">
          <div className="flex flex-col sm:flex-row gap-2.5">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-[#6B665E] absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="w-full pl-10 pr-4 py-2.5 rounded-xl bg-[#F8F7F4] border border-[#E6E2D8] text-xs font-medium text-[#141413] focus:outline-none focus:bg-white focus:border-[#4338CA]"
                placeholder="Search Apparel, Electronics, or Grocery (e.g. Mulberry Silk, 140W GaN, Gluten-Free Pasta)..."
              />
            </div>
            {!isEnriched ? (
              <button
                onClick={handleEnhanceCatalog}
                className="px-4 py-2.5 rounded-xl bg-[#141413] hover:bg-black text-white text-xs font-semibold flex items-center justify-center gap-2 shrink-0 cursor-pointer transition-all"
              >
                <Wand2 className="w-3.5 h-3.5 text-[#86EFAC]" />
                <span>Enable Enriched & Re-Index</span>
              </button>
            ) : (
              <button
                onClick={() => setBrainMode("raw")}
                className="px-4 py-2.5 rounded-xl bg-[#F8F7F4] hover:bg-[#EFECE4] text-[#141413] border border-[#E6E2D8] text-xs font-semibold flex items-center justify-center gap-1.5 shrink-0 cursor-pointer transition-all"
              >
                <EyeOff className="w-3.5 h-3.5 text-[#B45309]" />
                <span>Compare Raw ({liveSearchStats.raw})</span>
              </button>
            )}
          </div>

          {/* Quick Presets + Matched SKUs Strip */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              {[
                "Mulberry Silk",
                "140W GaN",
                "Belgian Linen",
                "Organic Matcha",
                "Gluten-Free Pasta",
              ].map((q) => (
                <button
                  key={q}
                  onClick={() => setSearchQuery(q)}
                  className={`text-[11px] px-2.5 py-1 rounded-full border transition-colors cursor-pointer ${
                    searchQuery === q
                      ? "bg-[#141413] text-white border-[#141413] font-semibold"
                      : "bg-[#F8F7F4] hover:bg-[#EFECE4] text-[#4A463F] border-[#E6E2D8]"
                  }`}
                >
                  {q}
                </button>
              ))}
            </div>
            {liveSearchStats.matchedSkus.length > 0 && (
              <div className="flex items-center gap-1.5 flex-wrap">
                <span className="text-[10px] font-bold uppercase text-[#6B665E]">Matched:</span>
                {liveSearchStats.matchedSkus.map((sku) => (
                  <button
                    key={sku}
                    onClick={() => {
                      setSelectedSku(sku);
                      setIsDrawerOpen(true);
                    }}
                    className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-md bg-[#ECFDF5] text-[#15803D] border border-[#BBF7D0] hover:bg-[#DCFCE7] cursor-pointer"
                  >
                    {sku}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* CATALOG DIRECTORY: MULTI-VERTICAL LIVE FIRESTORE CATALOG */}
      <div className="space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <h3 className="font-serif font-bold text-base text-[#141413]">
            Catalog Directory <span className="font-sans text-xs font-medium text-[#6B665E]">({products.length} SKUs)</span>
          </h3>

          {/* Multi-Vertical Filter Tabs */}
          <div className="flex flex-wrap items-center gap-1 bg-white p-1 rounded-xl border border-[#E6E2D8] shrink-0">
            {[
              { id: "all", label: `All (${coverageSummary?.total_skus ?? 21})` },
              { id: "apparel", label: "Apparel" },
              { id: "electronics", label: "Electronics" },
              { id: "grocery_qcommerce", label: "Grocery" },
            ].map((tab) => (
              <button
                key={tab.id}
                onClick={() => setActiveVertical(tab.id as any)}
                className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  activeVertical === tab.id
                    ? "bg-[#141413] text-white"
                    : "text-[#6B665E] hover:bg-[#F8F7F4] hover:text-[#141413]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        {/* Full-Width 3-Column Multi-Vertical Product Card Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-5">
          {products.map((prod: any) => {
            const skuEnriched =
              isEnriched &&
              prod.indexing_status !== "RAW_PENDING" &&
              Object.keys(prod.enriched_attributes || {}).length > 0;
            const imgSrc = api.getProductImageUrl(prod.image_url, prod.sku);
            const attrEntries = Object.entries(
              skuEnriched ? prod.enriched_attributes || {} : prod.raw_attributes || {}
            ).slice(0, 3);
            return (
              <div
                key={prod.sku}
                className="bg-white rounded-2xl border border-ivory-300 p-5 shadow-enterprise flex flex-col justify-between hover:shadow-enterprise-md hover:border-ivory-400 transition-all group"
              >
                <div>
                  <div className="flex items-center justify-between gap-2 mb-3">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span
                        className={`text-[10px] font-bold px-2.5 py-0.5 rounded-full border ${
                          skuEnriched
                            ? "bg-sage-50 text-sage-800 border-sage-200"
                            : "bg-gold-50 text-gold-800 border-gold-200"
                        }`}
                      >
                        {skuEnriched ? "✓ ENRICHED" : "⚠ RAW_PENDING"}
                      </span>
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded-full bg-ivory-100 text-ink-700 border border-ivory-300">
                        {(prod.vertical_id || "apparel").replace("_qcommerce", "")}
                      </span>
                    </div>
                    <span className="text-base font-serif font-bold text-ink-900">
                      ${Number(prod.price || 0).toFixed(2)}
                    </span>
                  </div>

                  {/* Product Visual Thumbnail */}
                  {imgSrc && (
                    <div className="h-32 w-full rounded-xl bg-[#FAF7F2] border border-ivory-200 overflow-hidden mb-3 flex items-center justify-center">
                      <img
                        src={imgSrc}
                        alt={prod.title}
                        className="h-full w-full object-contain p-1.5"
                        loading="lazy"
                      />
                    </div>
                  )}

                  <h4 className="font-serif font-bold text-base text-ink-900 leading-snug group-hover:text-berry-800 transition-colors">
                    {prod.title}
                  </h4>
                  <div className="text-[11px] text-ink-500 mt-1">
                    SKU: <strong className="text-ink-700 font-mono">{prod.sku}</strong> · {prod.brand || prod.category}
                  </div>
                  <p className="text-xs text-ink-600 mt-1.5 line-clamp-2 leading-relaxed">
                    {prod.description}
                  </p>

                  {/* Dynamic Key Attribute Preview Rows */}
                  <div className="mt-3 pt-2.5 border-t border-ivory-200/80 space-y-1.5 text-xs">
                    {attrEntries.map(([k, v]: [string, any]) => (
                      <div key={k} className="flex items-center justify-between text-[11px] gap-2">
                        <span className="text-ink-500 capitalize">{k.replace(/_/g, " ")}:</span>
                        <span className="font-semibold text-ink-800 truncate text-right">
                          {typeof v === "object" && v !== null ? v.value : String(v)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Primary Action Button: Open Slide-Over Drawer */}
                <div className="mt-5 pt-3 border-t border-ivory-200">
                  <button
                    onClick={() => {
                      setSelectedSku(prod.sku);
                      setIsDrawerOpen(true);
                    }}
                    className="w-full py-2.5 px-3 rounded-xl bg-[#1C1917] hover:bg-black text-white text-xs font-bold shadow-xs transition-all flex items-center justify-center gap-2 cursor-pointer"
                  >
                    <span>Inspect Specifications & Attributes</span>
                    <ArrowRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* RESPONSIVE SPECIFICATION INSPECTOR MODAL */}
      {isDrawerOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-5 md:p-6 overflow-y-auto">
          {/* Backdrop with click-to-close */}
          <div
            className="fixed inset-0 bg-black/50 backdrop-blur-xs transition-opacity"
            onClick={() => setIsDrawerOpen(false)}
          />

          {/* Responsive Modal Container - Auto-compacts to content height */}
          <div className="relative w-full max-w-2xl lg:max-w-4xl my-auto max-h-[90vh] bg-white rounded-2xl shadow-2xl border border-ivory-300 flex flex-col z-50 overflow-hidden animate-in fade-in zoom-in-95 duration-200">
            {/* Modal Header - Compact */}
            <div className="px-5 py-3.5 border-b border-ivory-200 flex items-start justify-between bg-ivory-50/60 shrink-0">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-berry-800 px-2 py-0.5 rounded-full bg-berry-100 border border-berry-300">
                    Product Brain · Specification Inspector
                  </span>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-full border ${
                      isEnriched
                        ? "bg-sage-50 text-sage-800 border-sage-200"
                        : "bg-gold-50 text-gold-800 border-gold-200"
                    }`}
                  >
                    {isEnriched ? "✓ 92% Agent Discoverable" : "⚠ 41% Incomplete"}
                  </span>
                </div>
                <h3 className="font-serif font-bold text-lg text-ink-900">
                  {activeProduct.title}
                </h3>
                <p className="text-[11px] text-ink-600">
                  Style SKU: <strong className="text-ink-800">{activeProduct.sku}</strong> · ${activeProduct.price.toFixed(2)} · {activeProduct.category}
                </p>
              </div>

              <button
                onClick={() => setIsDrawerOpen(false)}
                className="p-1.5 rounded-xl hover:bg-ivory-200 text-ink-600 hover:text-ink-900 transition-colors cursor-pointer"
                title="Close drawer (Esc)"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Drawer Body: Compact Comparison */}
            <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
              {/* Enrichment Action Banner */}
              <div className="p-3 rounded-xl bg-ivory-50 border border-ivory-200 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
                <div>
                  <div className="text-xs font-bold text-ink-900">
                    {isEnriched ? "Agent Discoverability Active" : "Incomplete Supplier Feed"}
                  </div>
                  <div className="text-[11px] text-ink-600">
                    {isEnriched
                      ? "All required buyer agent specifications are validated and indexed for autonomous AI discovery."
                      : "AI Buyer agents cannot match this product due to missing garment measurements and care labels."}
                  </div>
                </div>
                {!isEnriched ? (
                  <button
                    onClick={handleEnhanceCatalog}
                    disabled={enriching}
                    className="px-3 py-1.5 rounded-lg bg-[#7B2D53] hover:bg-berry-800 text-white text-xs font-bold shadow-xs transition-all flex items-center gap-1.5 cursor-pointer shrink-0"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>{enriching ? "Enriching..." : "Enrich Missing Specs"}</span>
                  </button>
                ) : (
                  <button
                    onClick={() => setBrainMode("raw")}
                    className="px-2.5 py-1 rounded-lg bg-ivory-200 hover:bg-ivory-300 text-ink-700 text-xs font-semibold cursor-pointer shrink-0"
                  >
                    View Raw Feed
                  </button>
                )}
              </div>

              {/* Side-by-Side Raw vs Enriched Specifications */}
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
                {/* Left: Raw Feed */}
                <div className="rounded-xl border border-ivory-300 bg-ivory-50/70 p-3 space-y-2.5">
                  <div className="flex items-center justify-between pb-1.5 border-b border-ivory-200">
                    <span className="text-xs font-bold text-ink-800 flex items-center gap-1.5">
                      <AlertCircle className="w-3.5 h-3.5 text-gold-600" />
                      <span>Raw Supplier Feed</span>
                    </span>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-gold-100 text-gold-800 border border-gold-300">
                      41% Complete
                    </span>
                  </div>

                  <div className="space-y-1.5 text-xs">
                    {Object.entries(activeProduct.raw_attributes).map(([key, val]) => (
                      <div
                        key={key}
                        className="p-2 rounded-lg bg-white border border-ivory-200 flex justify-between text-[11px]"
                      >
                        <span className="text-ink-500 capitalize">
                          {key.replace(/_/g, " ")}:
                        </span>
                        <span className="font-semibold text-ink-900">{val}</span>
                      </div>
                    ))}

                    {/* Missing Attributes */}
                    <div className="pt-1.5 space-y-1">
                      <div className="text-[10px] font-bold uppercase tracking-wider text-clay-700">
                        Missing Critical Buyer Attributes:
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                        {[
                          "Fabric & Momme Weight",
                          "Chest & Length Specs",
                          "Verified Care Label",
                          "Mill Certification",
                        ].map((missing) => (
                          <div
                            key={missing}
                            className="p-1.5 rounded-md bg-clay-50 border border-clay-200 text-clay-800 text-[10px] flex items-center gap-1 font-medium"
                          >
                            <span>✕ {missing}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </div>

                {/* Right: Enriched Attributes */}
                <div
                  className={`rounded-xl border p-3 space-y-2.5 transition-all ${
                    isEnriched
                      ? "border-berry-300 bg-berry-50/20"
                      : "border-dashed border-ivory-300 bg-ivory-50/40 opacity-85"
                  }`}
                >
                  <div className="flex items-center justify-between pb-1.5 border-b border-ivory-200">
                    <span className="text-xs font-bold text-ink-900 flex items-center gap-1.5">
                      <Sparkles className="w-3.5 h-3.5 text-berry-700" />
                      <span>Product Brain Specifications</span>
                    </span>
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-sage-100 text-sage-800 border border-sage-300">
                      92% Complete
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                    {Object.entries(activeProduct.enriched_attributes).map(
                      ([key, attr]) => (
                        <div
                          key={key}
                          className="p-2 rounded-lg bg-white border border-ivory-200 shadow-2xs"
                        >
                          <div className="flex items-center justify-between gap-1">
                            <span className="text-[10px] font-bold text-ink-700 capitalize truncate">
                              {key.replace(/_/g, " ")}
                            </span>
                            <span className="text-[9px] font-semibold px-1.5 py-0.2 rounded-full bg-ivory-100 text-ink-600 border border-ivory-200">
                              {attr.provenance}
                            </span>
                          </div>
                          <div className="text-[11px] font-bold text-ink-900 mt-0.5">
                            {attr.value}
                          </div>
                          <div className="flex items-center justify-between mt-1 text-[9px] text-ink-500">
                            <span className="text-sage-700 font-semibold">
                              ✓ {Math.round(attr.confidence * 100)}% Quality
                            </span>
                            {attr.regulated && (
                              <span className="text-berry-700 font-semibold">
                                Regulated
                              </span>
                            )}
                          </div>
                        </div>
                      )
                    )}
                  </div>
                </div>
              </div>
            </div>

            {/* Drawer Footer - Compact */}
            <div className="px-5 py-3 border-t border-ivory-200 bg-ivory-50 flex items-center justify-between">
              <span className="text-xs text-ink-500">
                Press <kbd className="px-1.5 py-0.5 bg-white border border-ivory-300 rounded text-[10px]">Esc</kbd> or click outside to close
              </span>
              <button
                onClick={() => setIsDrawerOpen(false)}
                className="px-4 py-1.5 rounded-xl bg-[#1C1917] hover:bg-black text-white text-xs font-bold transition-all cursor-pointer"
              >
                Done
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
