import React, { useEffect, useState } from "react";
import {
  Sparkles,
  Search,
  RefreshCw,
  RotateCcw,
  CheckCircle2,
  AlertCircle,
  Database,
  Layers,
} from "lucide-react";
import { api } from "../api";

export const ProductBrain: React.FC = () => {
  const [vertical, setVertical] = useState<string>("all");
  const [mode, setMode] = useState<"raw" | "enriched">("enriched");
  const [searchQuery, setSearchQuery] = useState("");
  const [products, setProducts] = useState<any[]>([]);
  const [selected, setSelected] = useState<any | null>(null);
  const [coverage, setCoverage] = useState<any>({ total_skus: 0, enriched_skus: 0, raw_pending_skus: 0, coverage_pct: 0 });

  const [loading, setLoading] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [banner, setBanner] = useState<string | null>(null);

  const loadCatalog = async (v: string = vertical, q: string = searchQuery, m: "raw" | "enriched" = mode) => {
    setLoading(true);
    try {
      if (q.trim()) {
        const res = await api.searchCatalogue(q.trim(), m);
        const filtered = v === "all" ? res.results || [] : (res.results || []).filter((p: any) => p.vertical_id === v);
        setProducts(filtered);
        if ((res as any).coverage_summary) setCoverage((res as any).coverage_summary);
        setSelected(filtered[0] || null);
      } else {
        const res = await api.listCatalogProducts(v);
        setProducts(res.products || []);
        if (res.coverage_summary) setCoverage(res.coverage_summary);
        setSelected((res.products || [])[0] || null);
      }
    } catch (err) {
      console.error("Failed to load Product Brain catalog:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadCatalog(vertical, searchQuery, mode);
  }, [vertical, mode]);

  const handleResetArrivals = async () => {
    setResetting(true);
    setBanner(null);
    try {
      const res = await api.resetDemoArrivals();
      setBanner(
        `Reset ${res.reset_count} new-arrival SKUs (${(res.reset_skus || []).join(", ")}) to RAW_PENDING — coverage now ${res.coverage_summary?.coverage_pct}%. Click 'Re-Index via Gemini Vision' to watch live extraction!`
      );
      await loadCatalog(vertical, "", mode);
    } finally {
      setResetting(false);
    }
  };

  const handleReindexPending = async () => {
    setReindexing(true);
    setBanner(null);
    try {
      const res = await api.reindexCatalog();
      setBanner(
        `Re-indexed ${res.processed_count} SKUs via Gemini 2.5 Flash Vision! Catalog coverage jumped ${res.before_coverage_pct}% → ${res.after_coverage_pct}% (+${res.coverage_delta_pct}%).`
      );
      await loadCatalog(vertical, "", mode);
    } finally {
      setReindexing(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header & Live Re-Index Controls */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-6 shadow-xl flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <Sparkles className="w-5 h-5 text-indigo-400" />
            <h2 className="text-xl font-bold text-white tracking-tight">
              Product Brain: Multi-Vertical Multimodal Legibility Engine
            </h2>
            <span className="text-[11px] font-mono font-bold px-2.5 py-0.5 rounded-full bg-indigo-950 text-indigo-300 border border-indigo-700/70">
              {coverage.enriched_skus}/{coverage.total_skus} ENRICHED ({coverage.coverage_pct}%)
            </span>
          </div>
          <p className="text-xs text-slate-400 mt-1">
            21 curated products across Apparel, Electronics & Quick-Commerce Grocery. Reset new inventory arrivals and trigger live Gemini 2.5 Flash Vision extraction with provenance.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 shrink-0">
          <button
            onClick={handleResetArrivals}
            disabled={resetting}
            className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-amber-300 border border-amber-700/50 text-xs font-mono font-bold transition-all"
          >
            <RotateCcw className={`w-3.5 h-3.5 ${resetting ? "animate-spin" : ""}`} />
            Simulate New Arrivals (Reset)
          </button>

          <button
            onClick={handleReindexPending}
            disabled={reindexing}
            className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-mono font-bold shadow-lg shadow-indigo-900/40 transition-all"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${reindexing ? "animate-spin" : ""}`} />
            {reindexing ? "Extracting via Gemini Vision..." : `Re-Index Pending (${coverage.raw_pending_skus})`}
          </button>
        </div>
      </div>

      {banner && (
        <div className="p-3.5 rounded-xl bg-emerald-950/60 border border-emerald-700/70 text-emerald-200 font-mono text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          <span>{banner}</span>
        </div>
      )}

      {/* Search Bar + Vertical Filter Tabs + Raw/Enriched Toggle */}
      <div className="bg-slate-900 border border-slate-800 rounded-xl p-4 shadow-lg flex flex-col lg:flex-row items-stretch lg:items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 font-mono text-xs">
          {[
            { id: "all", label: "All Verticals" },
            { id: "apparel", label: "Apparel" },
            { id: "electronics", label: "Electronics" },
            { id: "grocery_qcommerce", label: "Quick-Commerce" },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => setVertical(tab.id)}
              className={`px-3 py-1.5 rounded-lg border font-bold transition-all ${
                vertical === tab.id
                  ? "bg-indigo-600 text-white border-indigo-500"
                  : "bg-slate-950 text-slate-300 border-slate-800 hover:border-slate-600"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2 flex-1 lg:max-w-lg">
          <div className="relative flex-1 min-w-[200px]">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && loadCatalog(vertical, searchQuery, mode)}
              placeholder="Try: 'Mulberry Silk', '100W GaN', 'Gluten-Free'..."
              className="w-full bg-slate-950 border border-slate-800 rounded-lg pl-9 pr-3 py-2 text-xs text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div className="flex rounded-lg overflow-hidden border border-slate-800 font-mono text-xs">
            <button
              onClick={() => setMode("raw")}
              className={`px-3 py-2 font-bold ${mode === "raw" ? "bg-rose-600 text-white" : "bg-slate-950 text-slate-400"}`}
            >
              Raw
            </button>
            <button
              onClick={() => setMode("enriched")}
              className={`px-3 py-2 font-bold ${mode === "enriched" ? "bg-emerald-600 text-white" : "bg-slate-950 text-slate-400"}`}
            >
              Enriched
            </button>
          </div>
          <button
            onClick={() => loadCatalog(vertical, searchQuery, mode)}
            className="px-3.5 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-white text-xs font-mono font-bold"
          >
            Search
          </button>
        </div>
      </div>

      {/* Product Grid + Before/After Provenance Inspector */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 grid grid-cols-1 sm:grid-cols-2 gap-3.5 max-h-[620px] overflow-y-auto pr-1">
          {loading ? (
            <div className="col-span-2 py-12 text-center text-xs font-mono text-slate-400">
              Loading multi-vertical catalog...
            </div>
          ) : products.length === 0 ? (
            <div className="col-span-2 p-8 rounded-xl bg-slate-900 border border-rose-800/60 text-center space-y-2">
              <AlertCircle className="w-6 h-6 text-rose-400 mx-auto" />
              <p className="text-sm font-bold text-white">0 Matches Found ({mode.toUpperCase()} Mode)</p>
              <p className="text-xs text-slate-400">
                {mode === "raw"
                  ? "Raw supplier descriptions lack deep attributes — switch to 'Enriched' to prove legibility lift!"
                  : "Zero-match agent query logged automatically to Assortment-Gap Intelligence in BigQuery."}
              </p>
            </div>
          ) : (
            products.map((p) => {
              const isSelected = selected?.sku === p.sku;
              const isPending = p.indexing_status === "RAW_PENDING";
              return (
                <div
                  key={p.sku}
                  onClick={() => setSelected(p)}
                  className={`rounded-xl border overflow-hidden cursor-pointer transition-all bg-slate-900 flex flex-col ${
                    isSelected ? "border-indigo-500 ring-1 ring-indigo-500/40" : "border-slate-800 hover:border-slate-700"
                  }`}
                >
                  <div className="h-32 bg-slate-950 relative overflow-hidden">
                    <img
                      src={api.getProductImageUrl(p.image_url, p.sku)}
                      alt={p.title}
                      className="w-full h-full object-cover"
                    />
                    <span
                      className={`absolute top-2 right-2 text-[10px] font-mono font-bold px-2 py-0.5 rounded-full border ${
                        isPending
                          ? "bg-amber-950/90 text-amber-300 border-amber-600/70"
                          : "bg-emerald-950/90 text-emerald-300 border-emerald-600/70"
                      }`}
                    >
                      {isPending ? "NEW ARRIVAL · RAW" : "ENRICHED"}
                    </span>
                  </div>
                  <div className="p-3 space-y-1 flex-1 flex flex-col justify-between">
                    <div>
                      <span className="text-[10px] font-mono text-indigo-400 uppercase font-bold">
                        {p.vertical_id} · {p.sku}
                      </span>
                      <h3 className="text-xs font-bold text-white line-clamp-2 mt-0.5">{p.title}</h3>
                    </div>
                    <div className="flex items-center justify-between pt-2 font-mono text-xs">
                      <span className="text-emerald-400 font-bold">${Number(p.price).toFixed(2)}</span>
                      <span className="text-[10px] text-slate-400">
                        {Object.keys(p.enriched_attributes || {}).length} attrs
                      </span>
                    </div>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Before / After Attribute Provenance Inspector */}
        <div className="lg:col-span-5 bg-slate-900 border border-slate-800 rounded-xl p-5 shadow-xl space-y-4">
          {selected ? (
            <>
              <div className="flex items-start justify-between gap-2 pb-3 border-b border-slate-800">
                <div>
                  <span className="text-[10px] font-mono text-indigo-400 font-bold uppercase">
                    {selected.vertical_id} · {selected.sku}
                  </span>
                  <h3 className="text-base font-bold text-white">{selected.title}</h3>
                  <p className="text-xs text-slate-400 mt-0.5">{selected.description}</p>
                </div>
                <span className="font-mono font-extrabold text-emerald-400 text-base">
                  ${Number(selected.price).toFixed(2)}
                </span>
              </div>

              <div className="space-y-2">
                <span className="text-[11px] font-mono uppercase text-slate-400 font-bold flex items-center gap-1.5">
                  <Database className="w-3.5 h-3.5 text-rose-400" /> Raw Supplier Attributes (Before)
                </span>
                <div className="p-3 rounded-xl bg-slate-950 border border-slate-800 font-mono text-xs space-y-1.5">
                  {Object.entries(selected.raw_attributes || {}).map(([k, v]) => (
                    <div key={k} className="flex justify-between gap-2">
                      <span className="text-slate-400">{k}</span>
                      <span className={String(v).includes("not captured") ? "text-rose-400 italic" : "text-slate-200"}>
                        {String(v)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="space-y-2">
                <span className="text-[11px] font-mono uppercase text-emerald-400 font-bold flex items-center gap-1.5">
                  <Layers className="w-3.5 h-3.5" /> Gemini Vision Extracted Attributes (After)
                </span>
                {Object.keys(selected.enriched_attributes || {}).length === 0 ? (
                  <div className="p-4 rounded-xl bg-amber-950/30 border border-amber-700/50 text-xs font-mono text-amber-200 space-y-2">
                    <p>Pending multimodal indexing! Click below to extract attributes from this SKU's GCS image right now.</p>
                    <button
                      onClick={async () => {
                        setReindexing(true);
                        await api.reindexCatalog([selected.sku]);
                        setReindexing(false);
                        await loadCatalog(vertical, searchQuery, mode);
                      }}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white font-bold"
                    >
                      Extract Attributes for {selected.sku}
                    </button>
                  </div>
                ) : (
                  <div className="space-y-2">
                    {Object.entries(selected.enriched_attributes || {}).map(([k, v]: [string, any]) => (
                      <div key={k} className="p-3 rounded-xl bg-emerald-950/20 border border-emerald-800/50 font-mono text-xs space-y-1">
                        <div className="flex items-center justify-between">
                          <span className="text-emerald-300 font-bold">{k}</span>
                          <span className="text-[10px] px-2 py-0.5 rounded bg-emerald-950 text-emerald-300 border border-emerald-700/60">
                            {Math.round((v.confidence || 0.94) * 100)}% · {v.provenance || "EXTRACTED"}
                          </span>
                        </div>
                        <div className="text-white font-sans font-semibold">{v.value}</div>
                        {v.source_uri && <div className="text-[10px] text-slate-400 truncate">Source: {v.source_uri}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </>
          ) : (
            <div className="py-16 text-center text-xs font-mono text-slate-500">
              Select a product card to inspect before/after provenance.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
