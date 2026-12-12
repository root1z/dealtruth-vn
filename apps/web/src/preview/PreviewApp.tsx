import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Copy,
  ExternalLink,
  GitCompare,
  Headphones,
  Laptop,
  Link2,
  Loader2,
  Milk,
  Mouse,
  Package,
  Search,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Speaker,
  Tag,
  Ticket,
  Truck,
  Wind,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  DiscoveredProduct,
  LiveCompareResponse,
  SkuDeepDive,
  UrlResolveResponse,
  VoucherOfferItem,
  VoucherVaultResponse,
  WatchlistItem,
} from "../types";
import { copyTextSafe, formatPlatformName, safeGetStorage, safeSetStorage } from "../utils/browser";
import { PreviewDetailDrawer } from "./PreviewDetailDrawer";
import {
  applyDemoOverlayToItem,
  autoPickCrossPlatformPair,
  buildCompareBoardVerdict,
  cleanPeerShopLabel,
  compareProductKey,
  computeListDiscountPct,
  formatPriceVnd,
  formatRelativeVi,
  formatVndCompact,
  inferProductKind,
  normalizeViSearch,
  plainVerdict,
  type ProductKindKey,
} from "./previewData";
import "./preview.css";

type PreviewTab = "deals" | "compare" | "vouchers";
type GroupFilter = "all" | "tech" | "home_fmcg";
type SortKey = "default" | "discount" | "price_asc" | "price_desc";
type VoucherFilterMode = "all" | "over50k" | "official";

const PAGE_SIZE = 24;

const COMPARE_PLATFORMS: Array<{ id: string; label: string }> = [
  { id: "tiki", label: "Tiki" },
  { id: "fptshop", label: "FPT Shop" },
  { id: "cellphones", label: "CellphoneS" },
  { id: "tgdd", label: "Thế Giới Di Động" },
  { id: "lazada", label: "Lazada" },
];

const QUICK_COMPARE_QUERIES = [
  "MacBook Air M3",
  "Sony WH-1000XM5",
  "sữa TH true milk",
  "kem chống nắng La Roche-Posay",
  "nồi chiên không dầu",
];

function ProductGlyph({ kind }: { kind: ProductKindKey }) {
  switch (kind) {
    case "laptop":
      return <Laptop size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "phone":
      return <Smartphone size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "headphone":
      return <Headphones size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "speaker":
      return <Speaker size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "mouse":
      return <Mouse size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "air":
      return <Wind size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "milk":
      return <Milk size={21} strokeWidth={1.8} aria-hidden="true" />;
    case "cosmetic":
      return <Sparkles size={21} strokeWidth={1.8} aria-hidden="true" />;
    default:
      return <Package size={21} strokeWidth={2} aria-hidden="true" />;
  }
}

function glyphColorClass(kind: ProductKindKey): string {
  switch (kind) {
    case "speaker":
    case "mouse":
      return "glyph-sky";
    case "air":
    case "cosmetic":
      return "glyph-violet";
    case "laptop":
    case "milk":
      return "glyph-mustard";
    case "headphone":
      return "glyph-coral";
    default:
      return "glyph-teal";
  }
}

function ProductThumb({
  thumbnailUrl,
  title,
  kind,
  hero = false,
}: {
  thumbnailUrl?: string;
  title: string;
  kind: ProductKindKey;
  hero?: boolean;
}) {
  const [imgFailed, setImgFailed] = useState(false);
  const clean = (thumbnailUrl ?? "").trim();
  const validHttp = /^https?:\/\//i.test(clean);

  useEffect(() => {
    setImgFailed(false);
  }, [clean]);

  if (validHttp && !imgFailed) {
    return (
      <span className={hero ? "dtp-hero-thumb" : "dtp-item-thumb"}>
        <img
          src={clean}
          alt={title}
          loading="lazy"
          referrerPolicy="no-referrer"
          onError={() => setImgFailed(true)}
        />
      </span>
    );
  }
  const glyphCls = glyphColorClass(kind);
  return (
    <span className={`dtp-item-glyph ${glyphCls}`}>
      <ProductGlyph kind={kind} />
    </span>
  );
}

const COMMERCE_URL_HOST_RE =
  /^(?:https?:\/\/)?(?:www\.)?(?:vn\.shp\.ee|s\.shopee\.vn|shope\.ee|shp\.ee|shopee\.vn|ti\.ki|tiki\.vn|s\.lazada\.vn|c\.lazada\.vn|lazada\.vn|cellphones\.com\.vn|fptshop\.com\.vn|thegioididong\.com|vt\.tiktok\.com|vm\.tiktok\.com|tiktok\.com|shorten\.asia)(?:\/|$)/i;

function looksLikeCommerceUrl(rawInput: string): string | null {
  const trimmed = rawInput.trim();
  if (!trimmed || /\s/.test(trimmed)) return null;
  if (/^https?:\/\//i.test(trimmed)) return trimmed;
  if (COMMERCE_URL_HOST_RE.test(trimmed)) return `https://${trimmed}`;
  return null;
}

function PricePositionBar({
  eff,
  min90,
  normal,
  tone,
}: {
  eff: number;
  min90: number | null;
  normal: number;
  tone: string;
}) {
  const lo = Math.min(eff, min90 ?? normal, normal);
  const hi = Math.max(eff, Math.round(normal * 1.15), normal);
  const span = Math.max(1, hi - lo);
  const pct = Math.max(4, Math.min(96, Math.round(((eff - lo) / span) * 100)));
  const dotColor = tone === "bad" ? "#ff5b57" : tone === "good" ? "#12b3a4" : "#17140d";

  return (
    <div className="dtp-gauge-wrap">
      <div className="dtp-gauge-track" aria-hidden="true">
        <span className="dtp-gauge-dot" style={{ left: `${pct}%`, background: dotColor }} />
      </div>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "var(--dtp-muted)" }} className="dtp-num">
        <span>Đáy {formatVndCompact(min90 ?? lo)}</span>
        <span>TB {formatVndCompact(normal)}</span>
      </div>
    </div>
  );
}

function formatVoucherBenefit(v: VoucherOfferItem): string {
  if (v.discount_type === "coins") {
    return `Hoàn ${Math.round(v.discount_value).toLocaleString("vi-VN")} Xu`;
  }
  if (v.discount_type === "percent") {
    return `Giảm ${v.discount_value}%${v.max_discount_vnd ? ` (tối đa ${formatPriceVnd(v.max_discount_vnd)})` : ""}`;
  }
  return `Giảm ${formatPriceVnd(v.discount_value)}`;
}

function computeVoucherSaving(v: VoucherOfferItem, orderVnd: number): { ok: boolean; text: string } {
  if (orderVnd <= 0 || v.discount_type === "coins") return { ok: true, text: "" };
  if (orderVnd < v.min_spend_vnd) {
    return { ok: false, text: `Cần đơn từ ${formatPriceVnd(v.min_spend_vnd)} (thiếu ${formatPriceVnd(v.min_spend_vnd - orderVnd)})` };
  }
  let disc =
    v.discount_type === "percent"
      ? Math.round((orderVnd * v.discount_value) / 100)
      : Math.round(v.discount_value);
  if (v.discount_type === "percent" && v.max_discount_vnd && v.max_discount_vnd >= 1_000) {
    disc = Math.min(disc, v.max_discount_vnd);
  }
  disc = Math.min(disc, orderVnd);
  return { ok: true, text: `Áp được cho đơn này: tiết kiệm -${formatPriceVnd(disc)}` };
}

function loadSavedAlerts(): Record<number, boolean> {
  const raw = safeGetStorage("dealtruth_watch_alerts");
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object") return {};
    const out: Record<number, boolean> = {};
    for (const [k, v] of Object.entries(parsed)) {
      const id = Number.parseInt(k, 10);
      if (Number.isFinite(id) && v === true) out[id] = true;
    }
    return out;
  } catch {
    return {};
  }
}

export default function PreviewApp() {
  const initialParams =
    typeof window !== "undefined" ? new URLSearchParams(window.location.search) : null;
  const rawTabParam = initialParams?.get("tab");
  const initialTab: PreviewTab =
    rawTabParam === "compare" ? "compare" : rawTabParam === "vouchers" ? "vouchers" : "deals";
  const initialCompareQ = (initialParams?.get("q") ?? "").trim();
  const initialSim = initialParams?.get("sim") === "1";

  const [tab, setTab] = useState<PreviewTab>(initialTab);
  const [simMode, setSimMode] = useState<boolean>(initialSim);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState("");

  const [searchInput, setSearchInput] = useState("");
  const [resolvingUrl, setResolvingUrl] = useState(false);
  const [urlResolveError, setUrlResolveError] = useState("");
  const [resolvedUrlInfo, setResolvedUrlInfo] = useState<UrlResolveResponse | null>(null);
  const [manualTitleQuery, setManualTitleQuery] = useState("");
  const resolveSeqRef = useRef(0);
  const [groupFilter, setGroupFilter] = useState<GroupFilter>("all");
  const [platformFilter, setPlatformFilter] = useState("ALL");
  const [onlyRealDeals, setOnlyRealDeals] = useState(false);
  const [sortBy, setSortBy] = useState<SortKey>("default");
  const [visibleCount, setVisibleCount] = useState(PAGE_SIZE);

  const [selectedItem, setSelectedItem] = useState<WatchlistItem | null>(null);
  const [detail, setDetail] = useState<SkuDeepDive | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const detailAbortRef = useRef<AbortController | null>(null);
  const autoOpenedSkuRef = useRef(false);
  const autoCompareRanRef = useRef(false);

  const [alerts, setAlerts] = useState<Record<number, boolean>>(() => loadSavedAlerts());
  const [toastMsg, setToastMsg] = useState("");
  const toastTimerRef = useRef<number | null>(null);

  // Live Compare Tab state
  const [compareQuery, setCompareQuery] = useState(initialCompareQ);
  const [comparePlatforms, setComparePlatforms] = useState<string[]>([
    "tiki",
    "fptshop",
    "cellphones",
    "tgdd",
    "lazada",
  ]);
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareData, setCompareData] = useState<LiveCompareResponse | null>(null);
  const [compareError, setCompareError] = useState("");
  const [boardPicks, setBoardPicks] = useState<DiscoveredProduct[]>([]);
  const [compareRowPlatFilter, setCompareRowPlatFilter] = useState("ALL");
  const boardRef = useRef<HTMLDivElement | null>(null);

  // Vouchers Tab state
  const [voucherResp, setVoucherResp] = useState<VoucherVaultResponse | null>(null);
  const [voucherLoading, setVoucherLoading] = useState(false);
  const [voucherError, setVoucherError] = useState("");
  const [voucherPlat, setVoucherPlat] = useState("ALL");
  const [voucherFilterMode, setVoucherFilterMode] = useState<VoucherFilterMode>("all");
  const [voucherSearch, setVoucherSearch] = useState("");
  const [voucherExtraItems, setVoucherExtraItems] = useState<VoucherOfferItem[]>([]);
  const [orderSimStr, setOrderSimStr] = useState("5000000");
  const [copiedCode, setCopiedCode] = useState("");

  const showToast = useCallback((msg: string) => {
    setToastMsg(msg);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToastMsg(""), 3200);
  }, []);

  const copyCouponCode = useCallback(
    async (code: string) => {
      const ok = await copyTextSafe(code);
      if (ok) {
        setCopiedCode(code);
        showToast(`Đã sao chép mã ${code}`);
        window.setTimeout(() => setCopiedCode(""), 2200);
      } else {
        showToast(`Mã giảm giá: ${code}`);
      }
    },
    [showToast]
  );

  const toggleBoardPick = useCallback(
    (item: DiscoveredProduct) => {
      const targetKey = compareProductKey(item);
      setBoardPicks((prev) => {
        const exists = prev.some((x) => compareProductKey(x) === targetKey);
        if (exists) {
          return prev.filter((x) => compareProductKey(x) !== targetKey);
        }
        if (prev.length >= 3) {
          showToast("Board đối đầu tối đa 3 sản phẩm — bỏ bớt 1 món để chọn món khác.");
          return prev;
        }
        const next = [...prev, item];
        if (prev.length === 1 && next.length === 2) {
          window.setTimeout(() => {
            boardRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
          }, 80);
        }
        return next;
      });
    },
    [showToast]
  );

  useEffect(() => {
    const prevAttr = document.documentElement.getAttribute("data-dt-surface");
    const prevTitle = document.title;
    document.documentElement.setAttribute("data-dt-surface", "preview");
    document.title = "DealTruth VN — Kiểm tra giá thật";
    return () => {
      if (prevAttr) document.documentElement.setAttribute("data-dt-surface", prevAttr);
      else document.documentElement.removeAttribute("data-dt-surface");
      document.title = prevTitle;
      detailAbortRef.current?.abort();
    };
  }, []);

  const loadWatchlist = useCallback(async () => {
    setLoadingList(true);
    setListError("");
    try {
      const items = await api.fetchWatchlist();
      setWatchlist(items);
    } catch (err) {
      setListError(err instanceof Error ? err.message : "Không tải được danh sách sản phẩm.");
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    loadWatchlist();
  }, [loadWatchlist]);

  useEffect(() => {
    if (tab !== "vouchers" || voucherResp || voucherLoading) return;
    setVoucherLoading(true);
    setVoucherError("");
    api
      .fetchVouchers({ platform: voucherPlat, limit: 150 })
      .then((res) => setVoucherResp(res))
      .catch((err) => setVoucherError(err instanceof Error ? err.message : "Không tải được kho mã."))
      .finally(() => setVoucherLoading(false));
  }, [tab, voucherPlat, voucherResp, voucherLoading]);

  useEffect(() => {
    if (tab !== "vouchers") return;
    const qTrim = voucherSearch.trim();
    if (qTrim.length < 2) {
      setVoucherExtraItems([]);
      return;
    }
    let cancelled = false;
    const timer = window.setTimeout(() => {
      api
        .fetchVouchers({ platform: voucherPlat, q: qTrim, limit: 150 })
        .then((res) => {
          if (!cancelled) setVoucherExtraItems(res.items);
        })
        .catch(() => {
          /* keep client-filtered matches if extra search fails */
        });
    }, 200);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [tab, voucherPlat, voucherSearch]);

  const displayWatchlist = useMemo(() => {
    const mapped = simMode ? watchlist.map(applyDemoOverlayToItem) : watchlist;
    const byKey = new Map<string, WatchlistItem>();
    for (const it of mapped) {
      const key = `${it.platform.toLowerCase()}::${normalizeViSearch(it.title)}`;
      const prev = byKey.get(key);
      if (!prev) {
        byKey.set(key, it);
        continue;
      }
      const curP = it.effective_public_price_vnd ?? Number.MAX_SAFE_INTEGER;
      const prevP = prev.effective_public_price_vnd ?? Number.MAX_SAFE_INTEGER;
      if (curP < prevP || (curP === prevP && it.sku_id > prev.sku_id)) {
        byKey.set(key, it);
      }
    }
    return Array.from(byKey.values());
  }, [watchlist, simMode]);

  const genuineDealCount = useMemo(
    () =>
      displayWatchlist.filter(
        (it) => it.verdict === "GENUINE_DEEP_DEAL" || it.verdict === "GENUINE_MODEST_DEAL"
      ).length,
    [displayWatchlist]
  );
  const todayBargainMode = !simMode && genuineDealCount === 0;

  const isTodayBargainItem = useCallback((it: WatchlistItem, allowLooseList: boolean) => {
    const cheapestInGroup =
      (it.peer_count ?? 0) > 0 &&
      it.peer_min_price_vnd != null &&
      it.effective_public_price_vnd != null &&
      it.effective_public_price_vnd <= it.peer_min_price_vnd;
    const listPct = computeListDiscountPct(it) ?? 0;
    return cheapestInGroup || listPct >= (allowLooseList ? 1 : 15);
  }, []);

  const hasStrictBargains = useMemo(
    () => displayWatchlist.some((it) => isTodayBargainItem(it, false)),
    [displayWatchlist, isTodayBargainItem]
  );

  const matchesWatchlistItem = useCallback(
    (
      it: WatchlistItem,
      qRaw: string,
      urlInfo: UrlResolveResponse | null
    ): boolean => {
      if (groupFilter === "tech" && it.category !== "tech_appliance") return false;
      if (groupFilter === "home_fmcg" && it.category !== "cosmetics_fmcg") return false;
      if (platformFilter !== "ALL" && it.platform !== platformFilter) return false;
      if (onlyRealDeals) {
        if (todayBargainMode) {
          if (!isTodayBargainItem(it, !hasStrictBargains)) return false;
        } else if (it.verdict !== "GENUINE_DEEP_DEAL" && it.verdict !== "GENUINE_MODEST_DEAL") {
          return false;
        }
      }
      const trimmedQ = qRaw.trim();
      const isUrlQuery = looksLikeCommerceUrl(trimmedQ) !== null;
      if (isUrlQuery) {
        if (!urlInfo) return true;
        if (urlInfo.matched_sku_id != null && it.sku_id === urlInfo.matched_sku_id) {
          return true;
        }
        const suggestedTokens = normalizeViSearch(urlInfo.suggested_query ?? "")
          .split(/\s+/)
          .filter((t) => t.length >= 2);
        if (suggestedTokens.length > 0) {
          const hay = normalizeViSearch(`${it.title} ${it.shop_name}`);
          const hits = suggestedTokens.filter((tok) => hay.includes(tok)).length;
          return hits >= Math.min(2, suggestedTokens.length);
        }
        return false;
      }
      const qNorm = normalizeViSearch(trimmedQ);
      if (!qNorm) return true;
      return (
        normalizeViSearch(it.title).includes(qNorm) ||
        normalizeViSearch(it.shop_name).includes(qNorm) ||
        normalizeViSearch(formatPlatformName(it.platform)).includes(qNorm)
      );
    },
    [groupFilter, platformFilter, onlyRealDeals, todayBargainMode, isTodayBargainItem, hasStrictBargains]
  );

  const filteredItems = useMemo(() => {
    const list = displayWatchlist.filter((it) =>
      matchesWatchlistItem(it, searchInput, resolvedUrlInfo)
    );

    if (sortBy === "default") return list;
    const sorted = [...list];
    const discountSortScore = (x: WatchlistItem) => {
      if (x.delta_vs_old_pct !== null) return x.delta_vs_old_pct;
      const listPct = computeListDiscountPct(x);
      return listPct !== null ? -listPct : 999;
    };
    sorted.sort((a, b) => {
      if (sortBy === "discount") {
        return discountSortScore(a) - discountSortScore(b);
      }
      if (sortBy === "price_asc") {
        return (a.effective_public_price_vnd ?? Number.MAX_SAFE_INTEGER) - (b.effective_public_price_vnd ?? Number.MAX_SAFE_INTEGER);
      }
      return (b.effective_public_price_vnd ?? 0) - (a.effective_public_price_vnd ?? 0);
    });
    return sorted;
  }, [displayWatchlist, matchesWatchlistItem, searchInput, resolvedUrlInfo, sortBy]);

  const openSkuDetail = useCallback(async (item: WatchlistItem) => {
    setSelectedItem(item);
    setDetail(null);
    setDetailError("");
    setDetailLoading(true);
    detailAbortRef.current?.abort();
    const ac = new AbortController();
    detailAbortRef.current = ac;
    try {
      const res = await api.fetchSkuAnalysis(item.sku_id, ac.signal);
      if (!ac.signal.aborted) setDetail(res);
    } catch (err) {
      if (!ac.signal.aborted) {
        setDetailError(err instanceof Error ? err.message : "Không tải được chi tiết giá.");
      }
    } finally {
      if (!ac.signal.aborted) setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (autoOpenedSkuRef.current || watchlist.length === 0 || typeof window === "undefined") return;
    const rawSku = new URLSearchParams(window.location.search).get("sku");
    const targetId = rawSku ? Number.parseInt(rawSku, 10) : NaN;
    if (!Number.isFinite(targetId)) return;
    const list = simMode ? watchlist.map(applyDemoOverlayToItem) : watchlist;
    const hit = list.find((it) => it.sku_id === targetId);
    if (hit) {
      autoOpenedSkuRef.current = true;
      void openSkuDetail(hit);
    }
  }, [watchlist, simMode, openSkuDetail]);

  const clearResolvedUrl = useCallback(() => {
    resolveSeqRef.current += 1;
    setResolvingUrl(false);
    setUrlResolveError("");
    setResolvedUrlInfo(null);
    setManualTitleQuery("");
  }, []);

  const executeLiveCompareQuery = useCallback(async (q: string, plats = comparePlatforms) => {
    const cleaned = q.trim();
    if (cleaned.length < 2) {
      setCompareError("Vui lòng nhập tên sản phẩm ít nhất 2 ký tự.");
      return;
    }
    clearResolvedUrl();
    setBoardPicks([]);
    setCompareRowPlatFilter("ALL");
    setCompareQuery(cleaned);
    if (!looksLikeCommerceUrl(cleaned)) {
      setSearchInput(cleaned);
    }
    setTab("compare");
    setCompareLoading(true);
    setCompareError("");
    try {
      const basePlats = plats.length > 0 ? plats : ["tiki", "fptshop", "cellphones", "tgdd", "lazada"];
      const reqPlats = Array.from(new Set([...basePlats, "shopee"]));
      const res = await api.compareLive(cleaned, reqPlats, 8, "auto");
      setCompareData(res);
    } catch (err) {
      setCompareError(err instanceof Error ? err.message : "Không quét được giá từ các sàn.");
    } finally {
      setCompareLoading(false);
    }
  }, [comparePlatforms, clearResolvedUrl]);

  const inspectCommerceUrl = useCallback(
    async (rawUrl: string, opts?: { fromCompareTab?: boolean }) => {
      const seq = ++resolveSeqRef.current;
      setResolvingUrl(true);
      setUrlResolveError("");
      setManualTitleQuery("");
      if (!opts?.fromCompareTab) {
        setTab("deals");
      }
      try {
        const res = await api.resolveUrl(rawUrl);
        if (resolveSeqRef.current !== seq) return;
        setResolvedUrlInfo(res);
        if (res.resolution_status === "matched_watchlist" && res.matched_sku_id != null) {
          const hit = displayWatchlist.find((it) => it.sku_id === res.matched_sku_id);
          if (hit) {
            void openSkuDetail(hit);
          }
        } else if (opts?.fromCompareTab && res.suggested_query.trim().length >= 2) {
          void executeLiveCompareQuery(res.suggested_query);
        }
      } catch (err) {
        if (resolveSeqRef.current !== seq) return;
        setResolvedUrlInfo(null);
        setUrlResolveError(err instanceof Error ? err.message : "Không giải mã được đường dẫn này.");
      } finally {
        if (resolveSeqRef.current === seq) {
          setResolvingUrl(false);
        }
      }
    },
    [displayWatchlist, openSkuDetail, executeLiveCompareQuery]
  );

  const runLiveCompare = useCallback(
    async (q: string, plats = comparePlatforms) => {
      const urlCandidate = looksLikeCommerceUrl(q);
      if (urlCandidate) {
        await inspectCommerceUrl(urlCandidate, { fromCompareTab: true });
        return;
      }
      await executeLiveCompareQuery(q, plats);
    },
    [comparePlatforms, inspectCommerceUrl, executeLiveCompareQuery]
  );

  useEffect(() => {
    if (autoCompareRanRef.current) return;
    if (initialTab === "compare" && initialCompareQ.length >= 2) {
      autoCompareRanRef.current = true;
      void runLiveCompare(initialCompareQ);
    }
  }, [initialTab, initialCompareQ, runLiveCompare]);

  function handleSearchSubmit(e: FormEvent) {
    e.preventDefault();
    const raw = searchInput.trim();
    if (!raw) return;

    const urlCandidate = looksLikeCommerceUrl(raw);
    if (urlCandidate) {
      void inspectCommerceUrl(urlCandidate, { fromCompareTab: tab === "compare" });
      return;
    }

    clearResolvedUrl();
    const localCount = displayWatchlist.filter((it) =>
      matchesWatchlistItem(it, raw, null)
    ).length;
    if (tab !== "deals" || localCount === 0) {
      void executeLiveCompareQuery(raw);
    }
  }

  function handleToggleAlert(item: WatchlistItem) {
    const next = !alerts[item.sku_id];
    const nextMap = { ...alerts };
    if (next) {
      nextMap[item.sku_id] = true;
    } else {
      delete nextMap[item.sku_id];
    }
    setAlerts(nextMap);
    safeSetStorage("dealtruth_watch_alerts", JSON.stringify(nextMap));
    showToast(
      next
        ? `Đã lưu theo dõi giá cho "${item.title.slice(0, 36)}..." trên trình duyệt này.`
        : "Đã bỏ theo dõi sản phẩm này."
    );
  }

  async function handleCopyVoucher(v: VoucherOfferItem) {
    if (!v.coupon_code) return;
    const ok = await copyTextSafe(v.coupon_code);
    if (ok) {
      setCopiedCode(v.coupon_code);
      showToast(`Đã sao chép mã ${v.coupon_code}`);
      window.setTimeout(() => setCopiedCode(""), 2200);
    } else {
      showToast(`Không tự động sao chép được — mã là ${v.coupon_code}`);
    }
  }

  function handleVoucherPlatChange(nextPlat: string) {
    setVoucherPlat(nextPlat);
    setVoucherExtraItems([]);
    setVoucherLoading(true);
    setVoucherError("");
    api
      .fetchVouchers({ platform: nextPlat, limit: 150 })
      .then((res) => setVoucherResp(res))
      .catch((err) => setVoucherError(err instanceof Error ? err.message : "Lỗi tải mã."))
      .finally(() => setVoucherLoading(false));
  }

  const visibleItems = filteredItems.slice(0, visibleCount);
  const orderSimVnd = Number.parseInt(orderSimStr.replace(/\D/g, ""), 10) || 0;
  const visibleVouchers = useMemo(() => {
    const baseItems = voucherResp?.items ?? [];
    const items =
      voucherExtraItems.length === 0
        ? baseItems
        : [
            ...voucherExtraItems,
            ...baseItems.filter((b) => !voucherExtraItems.some((e) => e.id === b.id)),
          ];
    const platFiltered =
      voucherPlat === "ALL"
        ? items
        : items.filter((v) => v.platform.toLowerCase() === voucherPlat.toLowerCase());
    const modeFiltered = platFiltered.filter((v) => {
      if (voucherFilterMode === "over50k") {
        return (
          (v.discount_type === "fixed_vnd" && v.discount_value >= 50_000) ||
          (v.max_discount_vnd ?? 0) >= 50_000
        );
      }
      if (voucherFilterMode === "official") {
        return (
          v.scope === "platform_public" ||
          /official|mall|chính hãng|trading|flagship/i.test(`${v.shop_name} ${v.title}`)
        );
      }
      return true;
    });
    const qNorm = normalizeViSearch(voucherSearch);
    if (!qNorm) return modeFiltered;
    return modeFiltered.filter(
      (v) =>
        normalizeViSearch(v.title).includes(qNorm) ||
        normalizeViSearch(v.description).includes(qNorm) ||
        normalizeViSearch(v.shop_name).includes(qNorm) ||
        normalizeViSearch(v.coupon_code).includes(qNorm)
    );
  }, [voucherResp, voucherExtraItems, voucherPlat, voucherFilterMode, voucherSearch]);

  const featuredItem = useMemo(() => {
    if (displayWatchlist.length === 0) return null;
    return (
      displayWatchlist.find((it) => it.canonical_slug === "sony-wh-1000xm5" && it.platform === "cellphones") ??
      displayWatchlist.find((it) => it.canonical_slug === "apple-macbook-air-m3-13-2024") ??
      displayWatchlist.find((it) => (it.peer_count ?? 0) > 0) ??
      displayWatchlist[0]
    );
  }, [displayWatchlist]);

  const hasUrlResolutionBanner = resolvingUrl || Boolean(resolvedUrlInfo) || Boolean(urlResolveError);
  const showMemphisHero = tab === "deals" && searchInput.trim() === "" && !hasUrlResolutionBanner;

  function renderUrlResolutionCard() {
    if (!hasUrlResolutionBanner) return null;

    if (resolvingUrl) {
      return (
        <div className="dtp-url-banner">
          <div className="dtp-url-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, fontWeight: 700, color: "var(--dtp-ink)" }}>
              <Loader2 size={16} aria-hidden="true" />
              Đang giải mã link rút gọn &amp; đối chiếu dữ liệu sản phẩm...
            </div>
            <button type="button" className="dtp-btn-secondary" style={{ padding: "6px 12px", minHeight: 34, flexShrink: 0 }} onClick={clearResolvedUrl}>
              Đóng
            </button>
          </div>
        </div>
      );
    }

    if (urlResolveError) {
      return (
        <div className="dtp-url-banner">
          <div className="dtp-url-card-head">
            <div style={{ display: "flex", alignItems: "center", gap: 8, fontSize: 14, fontWeight: 700, color: "var(--dtp-bad)" }}>
              <AlertTriangle size={16} aria-hidden="true" />
              {urlResolveError}
            </div>
            <button type="button" className="dtp-btn-secondary" style={{ padding: "6px 12px", minHeight: 34, flexShrink: 0 }} onClick={clearResolvedUrl}>
              Đóng
            </button>
          </div>
        </div>
      );
    }

    if (!resolvedUrlInfo) return null;

    const isIdOnly = resolvedUrlInfo.resolution_status === "resolved_id_only";
    const matchedHit =
      resolvedUrlInfo.matched_sku_id != null
        ? displayWatchlist.find((it) => it.sku_id === resolvedUrlInfo.matched_sku_id) ?? null
        : null;
    const displayTitle =
      resolvedUrlInfo.title.trim() ||
      (isIdOnly
        ? `Đã nhận link sản phẩm ${resolvedUrlInfo.platform_label}`
        : `Link ${resolvedUrlInfo.platform_label}`);
    const kind = inferProductKind(displayTitle, "tech_appliance");
    const statusBadge = (() => {
      switch (resolvedUrlInfo.resolution_status) {
        case "matched_watchlist":
          return { text: "Đã có trong sổ theo dõi", tone: "good" as const };
        case "fetched_live":
          return { text: "Đã lấy giá trực tiếp", tone: "good" as const };
        case "resolved_slug_only":
          return { text: "Đã tách tên sản phẩm từ link", tone: "neutral" as const };
        default:
          return { text: "Đã nhận diện link", tone: "neutral" as const };
      }
    })();
    const finalPrice = resolvedUrlInfo.effective_price_vnd ?? resolvedUrlInfo.selling_price_vnd;
    const rawOutUrl = resolvedUrlInfo.affiliate_url || resolvedUrlInfo.clean_url || resolvedUrlInfo.resolved_url;
    const safeOutUrl = /^https?:\/\//i.test(rawOutUrl) ? rawOutUrl : "";
    const hasSuggestedQuery = resolvedUrlInfo.suggested_query.trim().length >= 2;
    const showQuickCompareForm = !hasSuggestedQuery || isIdOnly;

    return (
      <div className="dtp-url-banner">
        <div className="dtp-url-card-head">
          <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8, minWidth: 0 }}>
            <span className="dtp-store-meta">
              <Link2 size={14} aria-hidden="true" />
              {resolvedUrlInfo.platform_label}
            </span>
            <span className={`dtp-verdict ${statusBadge.tone}`}>{statusBadge.text}</span>
          </div>
          <button
            type="button"
            className="dtp-btn-secondary"
            style={{ padding: "5px 11px", minHeight: 32, fontSize: 12, flexShrink: 0 }}
            onClick={clearResolvedUrl}
          >
            Đóng
          </button>
        </div>

        <div className="dtp-url-card-body">
          <div className="dtp-url-card-main">
            {(!isIdOnly || Boolean(resolvedUrlInfo.thumbnail_url)) && (
              <ProductThumb
                thumbnailUrl={resolvedUrlInfo.thumbnail_url}
                title={displayTitle}
                kind={kind.key}
              />
            )}
            <div style={{ minWidth: 0, flex: "1 1 auto" }}>
              <div style={{ fontSize: 16, fontWeight: 800, color: "var(--dtp-ink)", lineHeight: 1.35 }}>
                {displayTitle}
              </div>
              {!isIdOnly && (
                <div style={{ fontSize: 12, color: "var(--dtp-muted)", marginTop: 4, wordBreak: "break-all" }}>
                  {resolvedUrlInfo.shop_name ? `${resolvedUrlInfo.shop_name} • ` : ""}
                  {resolvedUrlInfo.clean_url}
                </div>
              )}

              {finalPrice != null && (
                <div style={{ display: "flex", alignItems: "baseline", flexWrap: "wrap", gap: 8, marginTop: 8 }}>
                  <span className="dtp-num" style={{ fontSize: 19, fontWeight: 800, color: "var(--dtp-good)" }}>
                    {formatPriceVnd(finalPrice)}
                  </span>
                  {resolvedUrlInfo.original_price_vnd != null && resolvedUrlInfo.original_price_vnd > finalPrice && (
                    <span className="dtp-num" style={{ fontSize: 13, color: "var(--dtp-muted)", textDecoration: "line-through" }}>
                      {formatPriceVnd(resolvedUrlInfo.original_price_vnd)}
                    </span>
                  )}
                  {resolvedUrlInfo.voucher_discount_vnd > 0 && (
                    <span style={{ fontSize: 12, fontWeight: 700, color: "var(--dtp-good)" }}>
                      (đã trừ mã {formatPriceVnd(resolvedUrlInfo.voucher_discount_vnd)})
                    </span>
                  )}
                </div>
              )}

              {resolvedUrlInfo.note_vi && (
                <div style={{ fontSize: 13, color: "var(--dtp-ink-2)", marginTop: 5, lineHeight: 1.45 }}>
                  {resolvedUrlInfo.note_vi}
                </div>
              )}
            </div>
          </div>

          {(matchedHit || hasSuggestedQuery || (!showQuickCompareForm && safeOutUrl)) && (
            <div className="dtp-url-card-actions">
              {matchedHit && (
                <button type="button" className="dtp-btn-cta" onClick={() => void openSkuDetail(matchedHit)}>
                  Xem lịch sử giá <ArrowRight size={15} aria-hidden="true" />
                </button>
              )}
              {hasSuggestedQuery && (
                <button
                  type="button"
                  className={matchedHit ? "dtp-btn-secondary" : "dtp-btn-cta"}
                  onClick={() => void executeLiveCompareQuery(resolvedUrlInfo.suggested_query)}
                >
                  <GitCompare size={15} aria-hidden="true" />
                  Quét giá đa sàn
                </button>
              )}
              {!showQuickCompareForm && safeOutUrl && (
                <a
                  className="dtp-btn-secondary"
                  href={safeOutUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  style={{ textDecoration: "none" }}
                >
                  Mở trên {resolvedUrlInfo.platform_label}
                  <ExternalLink size={14} aria-hidden="true" />
                </a>
              )}
            </div>
          )}
        </div>

        {showQuickCompareForm && (
          <form
            className="dtp-url-quick-form"
            onSubmit={(e) => {
              e.preventDefault();
              void executeLiveCompareQuery(manualTitleQuery);
            }}
          >
            <input
              type="text"
              className="dtp-url-quick-input"
              aria-label="Nhập tên sản phẩm để dò giá các sàn khác"
              placeholder="Gõ 2–3 chữ tên món (vd: tai nghe Sony)..."
              value={manualTitleQuery}
              onChange={(e) => setManualTitleQuery(e.target.value)}
            />
            <button type="submit" className="dtp-btn-cta">
              Dò giá <ArrowRight size={15} aria-hidden="true" />
            </button>
            {safeOutUrl && (
              <a
                className="dtp-btn-secondary"
                href={safeOutUrl}
                target="_blank"
                rel="noopener noreferrer"
                style={{ textDecoration: "none" }}
              >
                Mở trên {resolvedUrlInfo.platform_label}
                <ExternalLink size={14} aria-hidden="true" />
              </a>
            )}
          </form>
        )}

        {resolvedUrlInfo.matched_vouchers.length > 0 && (
          <div className="dtp-url-vouchers">
            <span style={{ fontSize: 12, fontWeight: 700, color: "var(--dtp-muted)", display: "inline-flex", alignItems: "center", gap: 4 }}>
              <Ticket size={14} aria-hidden="true" />
              Mã gợi ý {resolvedUrlInfo.platform_label}:
            </span>
            {resolvedUrlInfo.matched_vouchers.slice(0, 3).map((v, idx) => {
              const shortDesc =
                v.discount_vnd > 0
                  ? `Giảm ${formatVndCompact(v.discount_vnd)}${v.shop_name ? ` (${v.shop_name})` : ""}`
                  : v.label.slice(0, 42);
              const tagLabel = v.code || shortDesc;
              if (v.code) {
                return (
                  <button
                    key={`${v.code}-${idx}`}
                    type="button"
                    className="dtp-url-voucher-btn"
                    onClick={async () => {
                      const ok = await copyTextSafe(v.code);
                      if (ok) {
                        setCopiedCode(v.code);
                        showToast(`Đã sao chép mã ${v.code}`);
                        window.setTimeout(() => setCopiedCode(""), 2200);
                      } else {
                        showToast(`Mã giảm giá: ${v.code}`);
                      }
                    }}
                  >
                    {copiedCode === v.code ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                    <span>{tagLabel}</span>
                    {Boolean(shortDesc && shortDesc !== tagLabel) && (
                      <span style={{ color: "var(--dtp-good)" }}>• {shortDesc}</span>
                    )}
                  </button>
                );
              }
              if (/^https?:\/\//i.test(v.aff_link)) {
                return (
                  <a
                    key={`voucher-link-${idx}`}
                    href={v.aff_link}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="dtp-url-voucher-btn"
                    style={{ textDecoration: "none" }}
                  >
                    <ExternalLink size={13} aria-hidden="true" />
                    <span>{tagLabel}</span>
                  </a>
                );
              }
              return (
                <span key={`voucher-text-${idx}`} className="dtp-url-voucher-btn" style={{ cursor: "default" }}>
                  {tagLabel}
                </span>
              );
            })}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="dtp-root">
      {/* Pure-CSS Animated Memphis Geometric Confetti */}
      <div aria-hidden="true" className="dtp-confetti-layer">
        <svg className="dtp-confetti-item dtp-anim-drift" style={{ top: 88, left: 28, width: 52, height: 52 }} viewBox="0 0 64 64" fill="none">
          <polygon points="32,8 58,54 6,54" fill="#ff5b57" stroke="#17140d" strokeWidth="4" strokeLinejoin="round" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-bob" style={{ top: 108, left: "46%", width: 58, height: 58 }} viewBox="0 0 64 64" fill="none">
          <path d="M10 54 A44 44 0 0 1 54 10 L54 54 Z" fill="#12b3a4" stroke="#17140d" strokeWidth="4" strokeLinejoin="round" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-spin" style={{ top: 84, right: 42, width: 72, height: 72 }} viewBox="0 0 80 80" fill="none">
          <circle cx="40" cy="40" r="24" fill="#ffc531" stroke="#17140d" strokeWidth="4" />
          <circle cx="40" cy="40" r="34" stroke="#17140d" strokeWidth="3.5" strokeDasharray="4 8" strokeLinecap="round" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-spin" style={{ top: 590, left: "46%", width: 44, height: 44 }} viewBox="0 0 48 48" fill="none">
          <path d="M18 6H30V18H42V30H30V42H18V30H6V18H18V6Z" fill="#6b5be6" stroke="#17140d" strokeWidth="3.5" strokeLinejoin="round" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-sway" style={{ top: 510, left: "42%", width: 88, height: 40 }} viewBox="0 0 100 44" fill="none">
          <path d="M6 22 C16 6, 28 38, 38 22 C48 6, 60 38, 70 22 C80 6, 90 34, 96 20" stroke="#17140d" strokeWidth="5" strokeLinecap="round" fill="none" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-drift" style={{ top: 470, right: 32, width: 58, height: 38 }} viewBox="0 0 72 44" fill="none">
          <path d="M6 38 A30 30 0 0 1 66 38 Z" fill="#ffc531" stroke="#17140d" strokeWidth="4" strokeLinejoin="round" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-bob" style={{ top: 585, left: "16%", width: 26, height: 26 }} viewBox="0 0 32 32" fill="none">
          <circle cx="16" cy="16" r="11" fill="#12b3a4" stroke="#17140d" strokeWidth="3.5" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-bob" style={{ top: 310, right: 20, width: 76, height: 34 }} viewBox="0 0 88 36" fill="none">
          <polyline points="6,28 22,8 38,28 54,8 70,28 82,12" stroke="#3aa0ff" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round" />
          <polyline points="6,28 22,8 38,28 54,8 70,28 82,12" stroke="#17140d" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        <svg className="dtp-confetti-item dtp-anim-spin" style={{ bottom: 64, left: 32, width: 58, height: 58 }} viewBox="0 0 64 64" fill="none">
          <circle cx="32" cy="32" r="26" fill="#ff5b57" stroke="#17140d" strokeWidth="4" />
          <line x1="14" y1="22" x2="50" y2="22" stroke="#17140d" strokeWidth="3" />
          <line x1="10" y1="32" x2="54" y2="32" stroke="#17140d" strokeWidth="3" />
          <line x1="14" y1="42" x2="50" y2="42" stroke="#17140d" strokeWidth="3" />
        </svg>
      </div>

      {/* Memphis Sticky Header */}
      <header className="dtp-header">
        <div className="dtp-container dtp-header-inner">
          <a href="/" className="dtp-brand" onClick={(e) => { e.preventDefault(); setTab("deals"); }}>
            <span className="dtp-brand-mark" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 28 28" fill="none">
                <path d="M4 16 C8 6, 13 22, 17 12 C20 5, 23 18, 25 13" stroke="#17140d" strokeWidth="3.2" strokeLinecap="round" />
              </svg>
            </span>
            <span>
              <span className="dtp-brand-name">DealTruth VN</span>
              <span className="dtp-brand-sub">Kiểm tra giá thật</span>
            </span>
          </a>

          <form className="dtp-search-form" onSubmit={handleSearchSubmit} role="search">
            <Search size={17} color="#17140d" aria-hidden="true" />
            <input
              type="text"
              className="dtp-search-input"
              aria-label="Tìm sản phẩm hoặc dán link sàn thương mại điện tử"
              placeholder="Tìm tên sản phẩm hoặc dán link Shopee, CellphoneS, Tiki..."
              value={searchInput}
              onChange={(e) => {
                setSearchInput(e.target.value);
                if (resolvedUrlInfo || urlResolveError) clearResolvedUrl();
              }}
            />
            {searchInput && (
              <button
                type="button"
                className="dtp-search-clear"
                aria-label="Xóa từ khóa"
                onClick={() => {
                  setSearchInput("");
                  clearResolvedUrl();
                }}
              >
                <X size={15} aria-hidden="true" />
              </button>
            )}
            <button type="submit" className="dtp-search-submit">
              Kiểm tra
            </button>
          </form>

          <nav className="dtp-desktop-nav" aria-label="Điều hướng chính">
            <button
              type="button"
              className={`dtp-nav-btn ${tab === "deals" ? "active" : ""}`}
              onClick={() => setTab("deals")}
            >
              <Tag size={15} aria-hidden="true" /> Bảng giá ({displayWatchlist.length})
            </button>
            <button
              type="button"
              className={`dtp-nav-btn ${tab === "compare" ? "active" : ""}`}
              onClick={() => setTab("compare")}
            >
              <GitCompare size={15} aria-hidden="true" /> So sánh đa sàn
            </button>
            <button
              type="button"
              className={`dtp-nav-btn ${tab === "vouchers" ? "active" : ""}`}
              onClick={() => setTab("vouchers")}
            >
              <Ticket size={15} aria-hidden="true" /> Kho mã giảm
            </button>
          </nav>
        </div>
      </header>

      {/* Memphis Asymmetric Hero + Dark Retail Band */}
      {showMemphisHero && (
        <>
          <section className="dtp-hero-section">
            <div className="dtp-container dtp-hero-grid">
              <div>
                <div className="dtp-eyebrow-pill">
                  <span className="dtp-eyebrow-dot" aria-hidden="true" />
                  <span>Đối chiếu giá thực 30–90 ngày</span>
                </div>

                <h1 className="dtp-hero-h1">
                  Kiểm tra <span className="dtp-marker-mustard">giá thật</span> trước khi{" "}
                  <span className="dtp-marker-teal">chốt đơn.</span>
                </h1>

                <p className="dtp-hero-lead">
                  Theo dõi giá bán công khai theo thời gian thực tại CellphoneS, FPT Shop, Thế Giới Di Động và Tiki để tránh tăng giá ảo trước giờ sale.
                </p>

                <div className="dtp-hero-actions">
                  <a href="#dtp-catalog" className="dtp-memphis-btn-lg coral">
                    Xem bảng giá hôm nay <ArrowRight size={17} aria-hidden="true" />
                  </a>
                  <button
                    type="button"
                    className="dtp-memphis-btn-lg white"
                    onClick={() => setTab("compare")}
                  >
                    <GitCompare size={17} aria-hidden="true" /> So sánh đa sàn ngay
                  </button>
                </div>

                <div className="dtp-trust-row">
                  <div className="dtp-trust-avatars" aria-hidden="true">
                    <span className="dtp-trust-avatar coral">C</span>
                    <span className="dtp-trust-avatar teal">F</span>
                    <span className="dtp-trust-avatar violet">T</span>
                    <span className="dtp-trust-avatar mustard">G</span>
                  </div>
                  <p className="dtp-trust-copy">
                    <strong className="dtp-num" style={{ color: "var(--dtp-ink)" }}>
                      {displayWatchlist.length} sản phẩm công khai
                    </strong>{" "}
                    được quét định kỳ 6 giờ/lần.<br />
                    Dữ liệu minh bạch, không làm tăng giá người mua.
                  </p>
                </div>
              </div>

              <div>
                {featuredItem ? (
                  <button
                    type="button"
                    className="dtp-hero-mockup"
                    onClick={() => void openSkuDetail(featuredItem)}
                  >
                    <div className="dtp-mockup-chrome">
                      <div className="dtp-chrome-dots" aria-hidden="true">
                        <span className="dtp-chrome-dot" style={{ background: "var(--dtp-coral)" }} />
                        <span className="dtp-chrome-dot" style={{ background: "var(--dtp-mustard)" }} />
                        <span className="dtp-chrome-dot" style={{ background: "var(--dtp-teal)" }} />
                      </div>
                      <span style={{ fontSize: 12.5, fontWeight: 700, color: "var(--dtp-ink)" }} className="dtp-num">
                        {formatPlatformName(featuredItem.platform)} • {featuredItem.title.split("|")[0].trim()}
                      </span>
                      <span style={{ width: 28 }} aria-hidden="true" />
                    </div>

                    <div className="dtp-mockup-body">
                      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 12, minWidth: 0, flex: 1 }}>
                          <ProductThumb
                            thumbnailUrl={featuredItem.thumbnail_url}
                            title={featuredItem.title}
                            kind={inferProductKind(featuredItem.title, featuredItem.category).key}
                            hero
                          />
                          <div style={{ minWidth: 0 }}>
                            <div className="dtp-display" style={{ fontSize: 21, fontWeight: 800, color: "var(--dtp-ink)", lineHeight: 1.2 }}>
                              {formatPriceVnd(featuredItem.effective_public_price_vnd)}
                            </div>
                            <div style={{ fontSize: 13, fontWeight: 600, color: "var(--dtp-ink-2)", marginTop: 4 }} className="dtp-num">
                            {featuredItem.original_price_vnd &&
                            featuredItem.effective_public_price_vnd &&
                            featuredItem.original_price_vnd > featuredItem.effective_public_price_vnd
                              ? `Niêm yết gốc ${formatPriceVnd(featuredItem.original_price_vnd)}`
                              : plainVerdict(featuredItem, featuredItem.clean_observed_days).badge}
                            {featuredItem.peer_min_price_vnd && featuredItem.peer_min_shop
                              ? ` • ${cleanPeerShopLabel(featuredItem.peer_min_shop)}: ${formatPriceVnd(featuredItem.peer_min_price_vnd)}`
                              : ""}
                            </div>
                          </div>
                        </div>
                        <span className="dtp-verdict good">
                          {featuredItem.peer_count && featuredItem.peer_count > 0
                            ? `${featuredItem.peer_count + 1} nơi bán`
                            : plainVerdict(featuredItem, featuredItem.clean_observed_days).badge}
                        </span>
                      </div>

                      <div className="dtp-mockup-bars-box" aria-hidden="true">
                        <div className="dtp-mockup-bars">
                          <div className="dtp-mockup-bar" style={{ height: "94%", background: "var(--dtp-mustard)" }} />
                          <div className="dtp-mockup-bar" style={{ height: "82%", background: "var(--dtp-coral)" }} />
                          <div className="dtp-mockup-bar" style={{ height: "76%", background: "var(--dtp-violet)" }} />
                          <div className="dtp-mockup-bar" style={{ height: "68%", background: "var(--dtp-sky)" }} />
                          <div className="dtp-mockup-bar" style={{ height: "58%", background: "var(--dtp-coral)" }} />
                          <div className="dtp-mockup-bar" style={{ height: "46%", background: "var(--dtp-teal)" }} />
                        </div>
                        <div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, fontWeight: 700, color: "var(--dtp-ink-2)", marginTop: 8 }}>
                          <span>Niêm yết hãng</span>
                          <span>Theo dõi định kỳ</span>
                          <span style={{ color: "var(--dtp-ink)" }}>Giá hiện tại</span>
                        </div>
                      </div>

                      <div className="dtp-mockup-checklist">
                        <div className="dtp-mockup-check-row">
                          <span className="dtp-mockup-tick" style={{ background: "var(--dtp-teal)" }}>
                            <Check size={13} color="#17140d" strokeWidth={3} aria-hidden="true" />
                          </span>
                          <span>Kiểm tra bẫy tăng giá niêm yết trước giờ sale</span>
                        </div>
                        <div className="dtp-mockup-check-row">
                          <span className="dtp-mockup-tick" style={{ background: "var(--dtp-teal)" }}>
                            <Check size={13} color="#17140d" strokeWidth={3} aria-hidden="true" />
                          </span>
                          <span>
                            {featuredItem.peer_min_price_vnd && featuredItem.peer_min_shop
                              ? `Đối chiếu trực tiếp cùng ${cleanPeerShopLabel(featuredItem.peer_min_shop)} (${formatPriceVnd(featuredItem.peer_min_price_vnd)})`
                              : "Đối chiếu chéo trực tiếp CellphoneS • FPT Shop • TGDĐ"}
                          </span>
                        </div>
                        <div className="dtp-mockup-check-row">
                          <span className="dtp-mockup-tick" style={{ background: "var(--dtp-mustard)" }}>
                            <ArrowRight size={13} color="#17140d" strokeWidth={2.5} aria-hidden="true" />
                          </span>
                          <span>Bấm thẻ này để mở biểu đồ lịch sử &amp; mẹo thanh toán ví/thẻ</span>
                        </div>
                      </div>
                    </div>
                  </button>
                ) : (
                  <div className="dtp-hero-mockup" style={{ padding: 28, cursor: "default" }}>
                    <div className="dtp-display" style={{ fontSize: 20, fontWeight: 800 }}>
                      Đang đồng bộ bảng giá thực tế...
                    </div>
                  </div>
                )}
              </div>
            </div>
          </section>

          <section className="dtp-black-band" aria-label="Sàn bán lẻ đang theo dõi">
            <div className="dtp-container dtp-black-band-inner">
              <span className="dtp-black-kicker">Đối chiếu giá công khai tại</span>
              <div className="dtp-black-chains">
                <span>CellphoneS</span>
                <span>FPT Shop</span>
                <span>Thế Giới Di Động</span>
                <span>Tiki Trading</span>
                <span>Shopee Mall</span>
              </div>
            </div>
          </section>
        </>
      )}

      {/* Sub-header Utility Controls */}
      {tab === "deals" && (
        <div id="dtp-catalog" className="dtp-top-strip">
          <div className="dtp-container">
            <div className="dtp-title-row">
              <div>
                <h1 className="dtp-h1">Giá bán thực hôm nay</h1>
                <p className="dtp-subtitle">
                  Đối chiếu giá bán công khai với lịch sử 30–90 ngày tại CellphoneS, Tiki, FPT Shop và Thế Giới Di Động.
                </p>
              </div>

              {simMode && (
                <button
                  type="button"
                  className="dtp-btn-secondary"
                  style={{ minHeight: 34, padding: "5px 12px", fontSize: 12 }}
                  onClick={() => {
                    setSimMode(false);
                    if (typeof window !== "undefined") {
                      const nextUrl = new URL(window.location.href);
                      nextUrl.searchParams.delete("sim");
                      window.history.replaceState({}, "", `${nextUrl.pathname}${nextUrl.search}`);
                    }
                  }}
                >
                  Đang xem minh họa (?sim=1) • Về dữ liệu thật
                </button>
              )}
            </div>

            <div className="dtp-controls-row">
              <div className="dtp-chips" role="group" aria-label="Lọc theo nhóm hàng">
                <button
                  type="button"
                  className={`dtp-chip ${groupFilter === "all" ? "active" : ""}`}
                  onClick={() => setGroupFilter("all")}
                >
                  Tất cả ({displayWatchlist.length})
                </button>
                <button
                  type="button"
                  className={`dtp-chip ${groupFilter === "tech" ? "active" : ""}`}
                  onClick={() => setGroupFilter("tech")}
                >
                  Công nghệ &amp; Gia dụng
                </button>
                <button
                  type="button"
                  className={`dtp-chip ${groupFilter === "home_fmcg" ? "active" : ""}`}
                  onClick={() => setGroupFilter("home_fmcg")}
                >
                  Mỹ phẩm &amp; Tiêu dùng
                </button>
                <button
                  type="button"
                  className={`dtp-chip ${onlyRealDeals ? "good-active" : ""}`}
                  onClick={() => setOnlyRealDeals((v) => !v)}
                >
                  {todayBargainMode ? (
                    <Sparkles size={14} aria-hidden="true" />
                  ) : (
                    <CheckCircle2 size={14} aria-hidden="true" />
                  )}
                  {todayBargainMode ? "Kèo hời hôm nay" : "Chỉ kèo giảm thật"}
                </button>
              </div>

              <div className="dtp-selects">
                <select
                  className="dtp-select"
                  aria-label="Lọc theo nơi bán"
                  value={platformFilter}
                  onChange={(e) => setPlatformFilter(e.target.value)}
                >
                  <option value="ALL">Tất cả nơi bán</option>
                  <option value="cellphones">CellphoneS</option>
                  <option value="tiki">Tiki</option>
                  <option value="fptshop">FPT Shop</option>
                  <option value="tgdd">Thế Giới Di Động</option>
                </select>
                <select
                  className="dtp-select"
                  aria-label="Sắp xếp kết quả"
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortKey)}
                >
                  <option value="default">Mới cập nhật</option>
                  <option value="discount">Giảm thật sâu nhất</option>
                  <option value="price_asc">Giá thấp đến cao</option>
                  <option value="price_desc">Giá cao đến thấp</option>
                </select>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Main Content */}
      <main className="dtp-main">
        <div className="dtp-container">
          {tab === "deals" && renderUrlResolutionCard()}

          {tab === "deals" && (
            <>
              <div className="dtp-meta-line">
                <span>
                  Đang hiện <strong className="dtp-num" style={{ color: "var(--dtp-ink)" }}>{visibleItems.length}</strong> /{" "}
                  <span className="dtp-num">{filteredItems.length}</span> sản phẩm
                  {simMode
                    ? " • Đang bật lớp mô phỏng đủ 90 ngày để xem trước biểu đồ bậc thang và cảnh báo tăng giá ảo"
                    : " • Cập nhật giá công khai hàng giờ"}
                </span>
                {(searchInput || hasUrlResolutionBanner || groupFilter !== "all" || platformFilter !== "ALL" || onlyRealDeals) && (
                  <button
                    type="button"
                    className="dtp-btn-secondary"
                    style={{ minHeight: 32, padding: "4px 10px", fontSize: 12 }}
                    onClick={() => {
                      setSearchInput("");
                      clearResolvedUrl();
                      setGroupFilter("all");
                      setPlatformFilter("ALL");
                      setOnlyRealDeals(false);
                    }}
                  >
                    Đặt lại bộ lọc
                  </button>
                )}
              </div>

              {loadingList ? (
                <div style={{ padding: "48px 16px", textAlign: "center", color: "var(--dtp-muted)" }}>
                  Đang tải bảng giá từ hệ thống...
                </div>
              ) : listError ? (
                <div style={{ padding: "36px 16px", textAlign: "center", color: "var(--dtp-bad)" }}>
                  <div style={{ marginBottom: 10 }}>{listError}</div>
                  <button type="button" className="dtp-btn-secondary" onClick={() => void loadWatchlist()}>
                    Thử tải lại
                  </button>
                </div>
              ) : filteredItems.length === 0 && hasUrlResolutionBanner ? null : filteredItems.length === 0 ? (
                <div className="dtp-empty-card">
                  <div style={{ fontSize: 15, fontWeight: 700, color: "var(--dtp-ink)", marginBottom: 6 }}>
                    Chưa có sản phẩm khớp trong bảng giá theo dõi sẵn
                  </div>
                  <div style={{ fontSize: 13, marginBottom: 14 }}>
                    {onlyRealDeals && !simMode
                      ? "Chưa có kèo giảm phù hợp trong nhóm cửa hàng đang chọn. Bỏ lọc để xem toàn bộ bảng giá hôm nay."
                      : "Bạn có thể quét giá trực tiếp ngay trên Tiki, FPT Shop, CellphoneS, TGDĐ và Lazada."}
                  </div>
                  <div style={{ display: "flex", justifyContent: "center", gap: 8, flexWrap: "wrap" }}>
                    {onlyRealDeals && !simMode && (
                      <>
                        <button type="button" className="dtp-btn-cta" onClick={() => setOnlyRealDeals(false)}>
                          Xem tất cả sản phẩm
                        </button>
                        <button
                          type="button"
                          className="dtp-btn-secondary"
                          onClick={() => {
                            setOnlyRealDeals(false);
                            setSortBy("discount");
                          }}
                        >
                          Xem món giảm niêm yết sâu
                        </button>
                      </>
                    )}
                    {searchInput.trim().length >= 2 && (
                      <button type="button" className="dtp-btn-cta" onClick={() => void runLiveCompare(searchInput)}>
                        Quét giá &ldquo;{searchInput.trim()}&rdquo; ngay <ArrowRight size={15} aria-hidden="true" />
                      </button>
                    )}
                  </div>
                </div>
              ) : (
                <>
                  {!hasUrlResolutionBanner && searchInput.trim().length >= 2 && (
                    <div className="dtp-local-search-hint">
                      <span>
                        Tìm thấy <strong className="dtp-num">{filteredItems.length}</strong> sản phẩm trong sổ theo dõi • Muốn dò thêm nơi bán khác?
                      </span>
                      <button
                        type="button"
                        className="dtp-btn-secondary"
                        style={{ minHeight: 34, padding: "5px 12px", fontSize: 12.5 }}
                        onClick={() => void executeLiveCompareQuery(searchInput)}
                      >
                        <GitCompare size={14} aria-hidden="true" />
                        Quét thêm đa sàn
                      </button>
                    </div>
                  )}
                  <div className="dtp-grid">
                    {visibleItems.map((item) => {
                      const v = plainVerdict(item, item.clean_observed_days);
                      const kind = inferProductKind(item.title, item.category);
                      const glyphCls = glyphColorClass(kind.key);
                      const listPct = v.showListDiscountPct ? computeListDiscountPct(item) : null;
                      const storeName = formatPlatformName(item.platform);

                      return (
                        <button
                          key={item.sku_id}
                          type="button"
                          className={`dtp-card ${v.tone === "bad" ? "bad-card" : ""}`}
                          onClick={() => void openSkuDetail(item)}
                        >
                          <div>
                            <div className="dtp-card-top">
                              <span className="dtp-store-meta">
                                {item.is_official_mall && <ShieldCheck size={14} color="#096b62" aria-hidden="true" />}
                                {storeName}
                              </span>
                              <span className={`dtp-verdict ${v.tone}`}>
                                {v.tone === "good" ? (
                                  <CheckCircle2 size={13} aria-hidden="true" />
                                ) : v.tone === "bad" ? (
                                  <AlertTriangle size={13} aria-hidden="true" />
                                ) : (
                                  <Tag size={13} aria-hidden="true" />
                                )}
                                {v.badge}
                              </span>
                            </div>

                            <div className="dtp-card-body" style={{ marginTop: 12 }}>
                              <ProductThumb
                                thumbnailUrl={item.thumbnail_url}
                                title={item.title}
                                kind={kind.key}
                              />
                              <div style={{ minWidth: 0, flex: 1 }}>
                                <div className="dtp-card-title">{item.title}</div>
                                <div className="dtp-card-sku">{kind.groupLabel}</div>
                              </div>
                            </div>

                            <div className="dtp-card-pricing" style={{ marginTop: 14 }}>
                              <div>
                                <span
                                  className={`dtp-price-main dtp-num ${v.tone === "good" ? "good" : v.tone === "bad" ? "bad" : ""}`}
                                >
                                  {formatPriceVnd(item.effective_public_price_vnd)}
                                </span>
                                {item.original_price_vnd !== null &&
                                  item.effective_public_price_vnd !== null &&
                                  item.original_price_vnd > item.effective_public_price_vnd && (
                                    <span className="dtp-price-strike dtp-num">
                                      {formatPriceVnd(item.original_price_vnd)}
                                    </span>
                                  )}
                              </div>
                              {listPct !== null && <span className="dtp-pct-tag dtp-num">-{listPct}%</span>}
                            </div>
                          </div>

                          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                            {item.effective_public_price_vnd !== null && item.old_normal_price_vnd !== null && item.verdict !== "INSUFFICIENT_HISTORY" ? (
                              <PricePositionBar
                                eff={item.effective_public_price_vnd}
                                min90={item.min_90d_price_vnd}
                                normal={item.old_normal_price_vnd}
                                tone={v.tone}
                              />
                            ) : (
                              <div
                                style={{
                                  paddingTop: 10,
                                  borderTop: "2px solid var(--dtp-border)",
                                  fontSize: 12,
                                  color: "var(--dtp-muted)",
                                }}
                              >
                                {v.subline}
                              </div>
                            )}

                            <div className="dtp-card-foot">
                              <span>{formatRelativeVi(item.last_updated_at)}</span>
                              <span className="dtp-card-cta-text">
                                {item.verdict === "INSUFFICIENT_HISTORY" ? "Xem chi tiết" : "Xem biểu đồ"}
                                <ArrowRight size={13} aria-hidden="true" />
                              </span>
                            </div>
                          </div>
                          <span className={`dtp-card-corner ${glyphCls}`} aria-hidden="true" />
                        </button>
                      );
                    })}
                  </div>

                  {filteredItems.length > visibleItems.length && (
                    <div style={{ textAlign: "center", marginTop: 22 }}>
                      <button
                        type="button"
                        className="dtp-btn-secondary"
                        onClick={() => setVisibleCount((c) => c + PAGE_SIZE)}
                      >
                        Xem thêm ({filteredItems.length - visibleItems.length} sản phẩm nữa)
                      </button>
                    </div>
                  )}
                </>
              )}
            </>
          )}

          {/* Tab 2: Live Multi-Store Compare */}
          {tab === "compare" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
              <div className="dtp-panel-card">
                <h1 className="dtp-h1" style={{ marginBottom: 6 }}>
                  So sánh giá trực tiếp giữa các sàn
                </h1>
                <p className="dtp-subtitle" style={{ marginBottom: 12 }}>
                  Gõ tên sản phẩm hoặc dán link ở thanh tìm kiếm phía trên để xem ngay nơi bán rẻ nhất, kèm freeship và mã giảm.
                </p>

                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                  <span style={{ fontSize: 12, color: "var(--dtp-muted)", fontWeight: 700 }}>Sàn quét:</span>
                  {COMPARE_PLATFORMS.map((pl) => {
                    const active = comparePlatforms.includes(pl.id);
                    return (
                      <button
                        key={pl.id}
                        type="button"
                        className={`dtp-chip ${active ? "active" : ""}`}
                        onClick={() =>
                          setComparePlatforms((prev) =>
                            prev.includes(pl.id) ? (prev.length > 1 ? prev.filter((x) => x !== pl.id) : prev) : [...prev, pl.id]
                          )
                        }
                      >
                        {pl.label}
                      </button>
                    );
                  })}
                </div>

                <div style={{ marginTop: 10, display: "flex", flexWrap: "wrap", gap: 6, alignItems: "center" }}>
                  <span style={{ fontSize: 12, color: "var(--dtp-muted)", fontWeight: 700 }}>Tìm nhanh:</span>
                  {QUICK_COMPARE_QUERIES.map((q) => (
                    <button
                      key={q}
                      type="button"
                      className="dtp-chip"
                      onClick={() => void runLiveCompare(q)}
                    >
                      {q}
                    </button>
                  ))}
                </div>

                {(compareLoading || resolvingUrl) && (
                  <div
                    style={{
                      marginTop: 12,
                      display: "inline-flex",
                      alignItems: "center",
                      gap: 8,
                      fontSize: 13,
                      fontWeight: 700,
                      color: "var(--dtp-ink)",
                    }}
                  >
                    <Loader2 size={15} aria-hidden="true" />
                    {resolvingUrl
                      ? "Đang giải mã link sản phẩm..."
                      : `Đang quét giá “${compareQuery}” trên các sàn...`}
                  </div>
                )}

                {compareError && (
                  <div style={{ marginTop: 12, color: "var(--dtp-bad)", fontSize: 13 }}>{compareError}</div>
                )}
              </div>

              {renderUrlResolutionCard()}

              {compareData && (() => {
                const okSummaries = (compareData.platform_summaries ?? []).filter(
                  (s) => s.status === "ok" && s.count > 0
                );
                const bridgePlats = (compareData.platform_summaries ?? []).filter(
                  (s) =>
                    (s.platform === "shopee" || (s.platform === "lazada" && !(s.status === "ok" && s.count > 0))) &&
                    /^https?:\/\//i.test(s.search_url)
                );
                const bridgeVouchers = (compareData.bridge_vouchers ?? []).slice(0, 3);
                const autoPair = autoPickCrossPlatformPair(compareData.query, compareData.items);
                const secondAutoPair =
                  boardPicks.length === 1
                    ? autoPickCrossPlatformPair(compareData.query, compareData.items, boardPicks[0])
                    : [];
                const boardVerdict = buildCompareBoardVerdict(boardPicks);
                const platCountMap = new Map<string, number>();
                for (const it of compareData.items) {
                  platCountMap.set(it.platform, (platCountMap.get(it.platform) ?? 0) + 1);
                }
                const itemPlatCounts = Array.from(platCountMap.entries());
                const displayedCompareItems =
                  compareRowPlatFilter === "ALL"
                    ? compareData.items
                    : compareData.items.filter((x) => x.platform === compareRowPlatFilter);

                return (
                  <div className="dtp-panel-card">
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 10, flexWrap: "wrap", marginBottom: 12 }}>
                      <h2 className="dtp-section-h2" style={{ marginBottom: 0 }}>
                        Kết quả cho &ldquo;{compareData.query}&rdquo; ({compareData.items.length})
                      </h2>
                      {compareData.cheapest_item && (
                        <span className="dtp-verdict good dtp-num">
                          Rẻ nhất: {formatPriceVnd(compareData.cheapest_item.effective_price_vnd)} (
                          {formatPlatformName(compareData.cheapest_item.platform)})
                        </span>
                      )}
                    </div>

                    {okSummaries.length > 0 && (
                      <div className="dtp-compare-summaries" style={{ marginBottom: 14 }}>
                        {okSummaries.map((s) => (
                          <div key={s.platform} className="dtp-compare-summary-chip has-items">
                            <div className="dtp-compare-summary-head">
                              <strong>{s.label || formatPlatformName(s.platform)}</strong>
                              <span className="dtp-num">{s.count} SP</span>
                            </div>
                            <div className="dtp-compare-summary-note">{s.note_vi}</div>
                            {/^https?:\/\//i.test(s.search_url) && (
                              <a
                                href={s.search_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="dtp-compare-summary-link"
                              >
                                Mở trên {s.label || formatPlatformName(s.platform)} <ExternalLink size={12} />
                              </a>
                            )}
                          </div>
                        ))}
                      </div>
                    )}

                    {(bridgePlats.length > 0 || bridgeVouchers.length > 0) && (
                      <div className="dtp-compare-bridge">
                        <div style={{ fontSize: 13, fontWeight: 700, color: "var(--dtp-ink)" }}>
                          So thêm giá &amp; săn mã cho &ldquo;{compareData.query}&rdquo; trên sàn khác:
                        </div>
                        <div className="dtp-compare-bridge-actions">
                          {bridgePlats.map((bp) => (
                            <a
                              key={bp.platform}
                              href={bp.search_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="dtp-btn-secondary"
                              style={{ minHeight: 36, padding: "6px 12px", fontSize: 13, textDecoration: "none" }}
                            >
                              Tìm trên {bp.label || formatPlatformName(bp.platform)}
                              <ExternalLink size={13} aria-hidden="true" />
                            </a>
                          ))}
                          {bridgeVouchers.map((v, vIdx) => {
                            const shortDesc =
                              v.discount_vnd > 0
                                ? `Giảm ${formatVndCompact(v.discount_vnd)}${v.shop_name ? ` (${v.shop_name})` : ""}`
                                : v.label.slice(0, 36);
                            if (v.code) {
                              return (
                                <button
                                  key={`bridge-${v.code}-${vIdx}`}
                                  type="button"
                                  className="dtp-url-voucher-btn"
                                  onClick={async () => {
                                    const ok = await copyTextSafe(v.code);
                                    if (ok) {
                                      setCopiedCode(v.code);
                                      showToast(`Đã sao chép mã ${v.code}`);
                                      window.setTimeout(() => setCopiedCode(""), 2200);
                                    } else {
                                      showToast(`Mã giảm giá: ${v.code}`);
                                    }
                                  }}
                                >
                                  {copiedCode === v.code ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                                  <span>{v.code}</span>
                                  <span style={{ color: "var(--dtp-good)" }}>• {shortDesc}</span>
                                </button>
                              );
                            }
                            return null;
                          })}
                        </div>
                      </div>
                    )}

                    {boardPicks.length === 0 && compareData.items.length >= 2 && (
                      <div className="dtp-board-prompt">
                        <span>
                          Chọn <strong>&ldquo;+ So sánh&rdquo;</strong> ở 2–3 món từ các sàn bên dưới để mở Board đối đầu giá thực, mã giảm &amp; uy tín.
                        </span>
                        {autoPair.length === 2 && (
                          <button
                            type="button"
                            className="dtp-btn-secondary"
                            style={{ minHeight: 36, padding: "6px 12px", fontSize: 13 }}
                            onClick={() => setBoardPicks(autoPair)}
                          >
                            <Sparkles size={14} aria-hidden="true" />
                            Gợi ý cặp 2 sàn khớp nhất
                          </button>
                        )}
                      </div>
                    )}

                    {boardPicks.length === 1 && (
                      <div ref={boardRef} className="dtp-compare-board staging">
                        <div className="dtp-board-head">
                          <div className="dtp-board-head-title">
                            <GitCompare size={17} aria-hidden="true" />
                            <span>Board đối đầu đa sàn (đã chọn 1/3)</span>
                          </div>
                          <button
                            type="button"
                            className="dtp-btn-secondary"
                            style={{ minHeight: 32, padding: "4px 10px", fontSize: 12 }}
                            onClick={() => setBoardPicks([])}
                          >
                            Xóa chọn
                          </button>
                        </div>
                        <div className="dtp-board-staging-slots">
                          {(() => {
                            const pick1 = boardPicks[0];
                            const p1Eff = pick1.effective_price_vnd > 0 ? pick1.effective_price_vnd : pick1.selling_price_vnd;
                            return (
                              <div className="dtp-board-slot filled">
                                <div className="dtp-compare-row-thumb">
                                  <ProductThumb
                                    thumbnailUrl={pick1.thumbnail_url}
                                    title={pick1.title}
                                    kind={inferProductKind(pick1.title, pick1.category).key}
                                  />
                                </div>
                                <div style={{ minWidth: 0, flex: 1 }}>
                                  <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 6 }}>
                                    <span className="dtp-board-plat-badge">{formatPlatformName(pick1.platform)}</span>
                                    <button
                                      type="button"
                                      className="dtp-board-remove"
                                      aria-label="Bỏ sản phẩm này"
                                      onClick={() => toggleBoardPick(pick1)}
                                    >
                                      <X size={14} aria-hidden="true" />
                                    </button>
                                  </div>
                                  <div className="dtp-board-title">{pick1.title}</div>
                                  <div className="dtp-num" style={{ fontSize: 15, fontWeight: 800, color: "var(--dtp-ink)", marginTop: 4 }}>
                                    {formatPriceVnd(p1Eff)}
                                  </div>
                                </div>
                              </div>
                            );
                          })()}
                          <div className="dtp-board-slot empty">
                            <div style={{ fontSize: 13, color: "var(--dtp-ink-2)", fontWeight: 600 }}>
                              Chọn thêm 1 sản phẩm ở sàn khác bên dưới để đối chiếu...
                            </div>
                            {secondAutoPair.length === 2 && (
                              <button
                                type="button"
                                className="dtp-btn-secondary"
                                style={{ minHeight: 34, padding: "5px 11px", fontSize: 12, marginTop: 8 }}
                                onClick={() => setBoardPicks(secondAutoPair)}
                              >
                                <Sparkles size={13} aria-hidden="true" />
                                Tự ghép với {formatPlatformName(secondAutoPair[1].platform)}
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    )}

                    {boardPicks.length >= 2 && boardVerdict && (
                      <div ref={boardRef} className="dtp-compare-board active">
                        <div className="dtp-board-head">
                          <div className="dtp-board-head-title">
                            <GitCompare size={17} aria-hidden="true" />
                            <span>Board đối đầu chốt kèo ({boardPicks.length} sản phẩm)</span>
                          </div>
                          <button
                            type="button"
                            className="dtp-btn-secondary"
                            style={{ minHeight: 32, padding: "4px 10px", fontSize: 12 }}
                            onClick={() => setBoardPicks([])}
                          >
                            Xóa tất cả
                          </button>
                        </div>

                        <div className="dtp-board-verdict">
                          <div style={{ fontSize: 13.5, fontWeight: 800, color: "var(--dtp-ink)" }}>
                            {boardVerdict.headlineVi}
                          </div>
                          {boardVerdict.tipVi && (
                            <div style={{ fontSize: 12.5, color: "var(--dtp-ink-2)", marginTop: 3 }}>
                              {boardVerdict.tipVi}
                            </div>
                          )}
                        </div>

                        <div className={`dtp-board-grid cols-${boardPicks.length}`}>
                          {boardPicks.map((p) => {
                            const pKey = compareProductKey(p);
                            const isColWinner = pKey === boardVerdict.winnerKey;
                            const pEff = p.effective_price_vnd > 0 ? p.effective_price_vnd : p.selling_price_vnd;
                            const deltaVnd = Math.max(0, pEff - boardVerdict.winnerEffVnd);
                            const topVoucher = p.matched_vouchers?.[0];
                            const ratingSoldText =
                              p.rating_average > 0 || p.quantity_sold > 0
                                ? `${p.rating_average > 0 ? `${p.rating_average.toFixed(1)}★` : ""}${
                                    p.quantity_sold > 0
                                      ? `${p.rating_average > 0 ? " • " : ""}Đã bán ${p.quantity_sold.toLocaleString("vi-VN")}`
                                      : ""
                                  }`
                                : "";

                            return (
                              <div key={pKey} className={`dtp-board-col ${isColWinner ? "winner" : ""}`}>
                                <div className="dtp-board-col-top">
                                  <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", minWidth: 0 }}>
                                    <span className="dtp-board-plat-badge">{formatPlatformName(p.platform)}</span>
                                    {isColWinner && <span className="dtp-verdict good">Rẻ nhất</span>}
                                  </div>
                                  <button
                                    type="button"
                                    className="dtp-board-remove"
                                    aria-label="Bỏ sản phẩm này"
                                    onClick={() => toggleBoardPick(p)}
                                  >
                                    <X size={14} aria-hidden="true" />
                                  </button>
                                </div>

                                <div className="dtp-board-prod">
                                  <div className="dtp-board-thumb-wrap">
                                    <ProductThumb
                                      thumbnailUrl={p.thumbnail_url}
                                      title={p.title}
                                      kind={inferProductKind(p.title, p.category).key}
                                    />
                                  </div>
                                  <div className="dtp-board-title">{p.title}</div>
                                </div>

                                <div className="dtp-board-metric">
                                  <div className="dtp-board-metric-label">Giá thực trả</div>
                                  <div
                                    className="dtp-num"
                                    style={{
                                      fontSize: 18,
                                      fontWeight: 800,
                                      color: isColWinner ? "var(--dtp-good)" : "var(--dtp-ink)",
                                    }}
                                  >
                                    {formatPriceVnd(pEff)}
                                  </div>
                                  {p.original_price_vnd > pEff && (
                                    <div className="dtp-price-strike dtp-num" style={{ marginLeft: 0, fontSize: 12 }}>
                                      {formatPriceVnd(p.original_price_vnd)}
                                    </div>
                                  )}
                                  <div
                                    className="dtp-num"
                                    style={{
                                      fontSize: 12,
                                      fontWeight: 700,
                                      color: isColWinner ? "var(--dtp-good)" : "var(--dtp-muted)",
                                      marginTop: 2,
                                    }}
                                  >
                                    {isColWinner ? "Mức giá tốt nhất" : `+${formatPriceVnd(deltaVnd)}`}
                                  </div>
                                  {p.pack_quantity > 1 && p.unit_price_vnd != null && (
                                    <div style={{ fontSize: 11.5, color: "var(--dtp-ink-2)", marginTop: 2 }}>
                                      {formatPriceVnd(p.unit_price_vnd)} / {p.unit_label}
                                    </div>
                                  )}
                                </div>

                                <div className="dtp-board-metric">
                                  <div className="dtp-board-metric-label">Tách giá &amp; Mã</div>
                                  <div style={{ fontSize: 12.5, color: "var(--dtp-ink-2)" }}>
                                    Giá bán: <span className="dtp-num">{formatPriceVnd(p.selling_price_vnd)}</span>
                                    {p.voucher_discount_vnd > 0
                                      ? ` • Mã -${formatVndCompact(p.voucher_discount_vnd)}`
                                      : " • Không cần nhập mã"}
                                  </div>
                                  {topVoucher?.code && (
                                    <button
                                      type="button"
                                      className="dtp-url-voucher-btn"
                                      style={{ marginTop: 5 }}
                                      onClick={() => void copyCouponCode(topVoucher.code)}
                                    >
                                      {copiedCode === topVoucher.code ? (
                                        <Check size={12} aria-hidden="true" />
                                      ) : (
                                        <Copy size={12} aria-hidden="true" />
                                      )}
                                      <span>{topVoucher.code}</span>
                                    </button>
                                  )}
                                </div>

                                <div className="dtp-board-metric">
                                  <div className="dtp-board-metric-label">Vận chuyển &amp; Ưu đãi</div>
                                  <div style={{ fontSize: 12.5, color: p.has_freeship ? "var(--dtp-good)" : "var(--dtp-ink-2)", fontWeight: p.has_freeship ? 700 : 500 }}>
                                    {p.has_freeship ? "Có Freeship" : "Phí giao theo sàn"}
                                  </div>
                                  {p.promo_badges.slice(0, 2).map((badge, bIdx) => (
                                    <div key={`b-${bIdx}`} style={{ fontSize: 11.5, color: "var(--dtp-muted)", marginTop: 2 }}>
                                      • {badge}
                                    </div>
                                  ))}
                                </div>

                                <div className="dtp-board-metric">
                                  <div className="dtp-board-metric-label">Gian hàng &amp; Uy tín</div>
                                  <div style={{ fontSize: 12.5, fontWeight: 700, color: "var(--dtp-ink)" }}>{p.shop_name}</div>
                                  <div
                                    style={{
                                      fontSize: 12,
                                      fontWeight: p.is_official_mall ? 700 : 500,
                                      color: p.is_official_mall ? "var(--dtp-good)" : "var(--dtp-muted)",
                                      marginTop: 2,
                                    }}
                                  >
                                    {p.is_official_mall ? "Chính hãng / Mall" : "Gian hàng thường"}
                                  </div>
                                  {ratingSoldText && (
                                    <div style={{ fontSize: 11.5, color: "var(--dtp-muted)", marginTop: 2 }}>
                                      {ratingSoldText}
                                    </div>
                                  )}
                                </div>

                                <a
                                  href={p.affiliate_url || p.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className={isColWinner ? "dtp-btn-cta" : "dtp-btn-secondary"}
                                  style={{ minHeight: 38, padding: "7px 10px", fontSize: 12.5, textDecoration: "none", marginTop: "auto", justifyContent: "center" }}
                                >
                                  Mua tại {formatPlatformName(p.platform)} <ExternalLink size={13} aria-hidden="true" />
                                </a>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {itemPlatCounts.length >= 2 && (
                      <div className="dtp-compare-plat-filters" role="group" aria-label="Lọc nhanh theo sàn">
                        <button
                          type="button"
                          className={`dtp-chip ${compareRowPlatFilter === "ALL" ? "active" : ""}`}
                          onClick={() => setCompareRowPlatFilter("ALL")}
                        >
                          Tất cả sàn ({compareData.items.length})
                        </button>
                        {itemPlatCounts.map(([plat, cnt]) => (
                          <button
                            key={`row-plat-${plat}`}
                            type="button"
                            className={`dtp-chip ${compareRowPlatFilter === plat ? "active" : ""}`}
                            onClick={() => setCompareRowPlatFilter(plat)}
                          >
                            {formatPlatformName(plat)} ({cnt})
                          </button>
                        ))}
                      </div>
                    )}

                    {compareData.items.length === 0 ? (
                      <div style={{ fontSize: 13, color: "var(--dtp-muted)" }}>
                        Chưa thấy giá trực tiếp cho từ khóa này ở các cửa hàng theo dõi. Hãy thử từ khóa ngắn hơn (2–4 chữ) hoặc mở tìm kiếm trực tiếp phía trên.
                      </div>
                    ) : (
                      <div className="dtp-row-list">
                        {displayedCompareItems.map((it: DiscoveredProduct, idx: number) => {
                          const isBest = compareRowPlatFilter === "ALL" && idx === 0;
                          const rowKey = compareProductKey(it);
                          const pickIdx = boardPicks.findIndex((p) => compareProductKey(p) === rowKey);
                          return (
                            <div
                              key={`${it.platform}-${it.platform_item_id}-${idx}`}
                              className={`dtp-row-item dtp-stack-mobile ${isBest ? "winner" : ""} ${pickIdx !== -1 ? "picked" : ""}`}
                            >
                              <div style={{ display: "flex", alignItems: "center", gap: 12, minWidth: 0, flex: 1 }}>
                                <div className="dtp-compare-row-thumb">
                                  <ProductThumb
                                    thumbnailUrl={it.thumbnail_url}
                                    title={it.title}
                                    kind={inferProductKind(it.title, it.category).key}
                                  />
                                </div>
                                <div style={{ minWidth: 0, flex: 1 }}>
                                  <div style={{ fontSize: 14, fontWeight: 700, color: "var(--dtp-ink)" }}>
                                    {it.title}
                                  </div>
                                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 4, fontSize: 12, color: "var(--dtp-muted)" }}>
                                    <span>
                                      {formatPlatformName(it.platform)} • {it.shop_name}
                                    </span>
                                    {it.is_official_mall && <span style={{ color: "var(--dtp-good)", fontWeight: 600 }}>Chính hãng</span>}
                                    {it.has_freeship && (
                                      <span style={{ display: "inline-flex", alignItems: "center", gap: 3 }}>
                                        <Truck size={12} aria-hidden="true" /> Freeship
                                      </span>
                                    )}
                                  </div>
                                </div>
                              </div>
                              <div style={{ display: "flex", alignItems: "center", gap: 8, flexShrink: 0, flexWrap: "wrap" }}>
                                <div style={{ textAlign: "right", marginRight: 4 }}>
                                  <div
                                    className="dtp-num"
                                    style={{ fontSize: 16, fontWeight: 700, color: isBest ? "var(--dtp-good)" : "var(--dtp-ink)" }}
                                  >
                                    {formatPriceVnd(it.effective_price_vnd)}
                                  </div>
                                  {it.original_price_vnd > it.effective_price_vnd && (
                                    <div className="dtp-price-strike dtp-num" style={{ marginLeft: 0, fontSize: 12 }}>
                                      {formatPriceVnd(it.original_price_vnd)}
                                    </div>
                                  )}
                                </div>
                                <button
                                  type="button"
                                  className={`dtp-btn-pick ${pickIdx !== -1 ? "active" : ""}`}
                                  onClick={() => toggleBoardPick(it)}
                                >
                                  {pickIdx !== -1 ? (
                                    <>
                                      <Check size={13} aria-hidden="true" /> Đã chọn (#{pickIdx + 1})
                                    </>
                                  ) : (
                                    "+ So sánh"
                                  )}
                                </button>
                                <a
                                  href={it.affiliate_url || it.url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className={isBest ? "dtp-btn-cta" : "dtp-btn-secondary"}
                                  style={{ minHeight: 38, padding: "6px 12px", fontSize: 13 }}
                                >
                                  Xem nơi bán <ExternalLink size={13} aria-hidden="true" />
                                </a>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })()}
            </div>
          )}

          {/* Tab 3: Vouchers Vault */}
          {tab === "vouchers" && (
            <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
              <div className="dtp-panel-card">
                <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "flex-end", gap: 12 }}>
                  <div>
                    <h1 className="dtp-h1" style={{ marginBottom: 4 }}>
                      Kho mã giảm giá đang hoạt động
                    </h1>
                    <p className="dtp-subtitle">
                      Nhập số tiền đơn hàng để xem mã nào áp dụng được ngay và số tiền giảm thực tế.
                    </p>
                  </div>
                  <div>
                    <label htmlFor="dtp-order-sim" style={{ display: "block", fontSize: 12, fontWeight: 700, color: "var(--dtp-ink-2)", marginBottom: 4 }}>
                      Giá trị đơn dự kiến (VND)
                    </label>
                    <input
                      id="dtp-order-sim"
                      type="text"
                      inputMode="numeric"
                      value={orderSimStr}
                      onChange={(e) => setOrderSimStr(e.target.value)}
                      className="dtp-select dtp-num"
                      style={{ width: 170, background: "var(--dtp-subtle)" }}
                    />
                  </div>
                </div>

                <div className="dtp-search-form" style={{ marginTop: 14 }}>
                  <Search size={16} style={{ color: "var(--dtp-ink)", flexShrink: 0 }} aria-hidden="true" />
                  <input
                    type="search"
                    className="dtp-search-input"
                    value={voucherSearch}
                    onChange={(e) => setVoucherSearch(e.target.value)}
                    placeholder="Tìm nhanh mã giảm (vd: Brita, Tiki, freeship, 100k...)"
                    aria-label="Tìm nhanh mã giảm"
                  />
                  {voucherSearch && (
                    <button
                      type="button"
                      className="dtp-search-clear"
                      onClick={() => setVoucherSearch("")}
                      aria-label="Xóa tìm mã giảm"
                    >
                      <X size={14} />
                    </button>
                  )}
                </div>

                <div className="dtp-chips" style={{ marginTop: 12 }}>
                  {(() => {
                    const known = ["tiki", "shopee", "lazada", "cellphones", "tiktok", "fptshop"];
                    const extra = voucherResp
                      ? Object.keys(voucherResp.by_platform).filter((k) => !known.includes(k))
                      : [];
                    const platforms = ["ALL", ...known, ...extra].filter((pl) => {
                      if (pl === "ALL" || voucherPlat === pl) return true;
                      if (!voucherResp) return ["shopee", "tiki", "lazada", "cellphones"].includes(pl);
                      return (voucherResp.by_platform[pl] ?? 0) > 0;
                    });
                    return platforms.map((pl) => {
                      const count =
                        pl === "ALL" ? voucherResp?.total_active : voucherResp?.by_platform[pl] ?? 0;
                      const label = pl === "ALL" ? "Tất cả sàn" : formatPlatformName(pl);
                      return (
                        <button
                          key={pl}
                          type="button"
                          className={`dtp-chip ${voucherPlat === pl ? "active" : ""}`}
                          onClick={() => handleVoucherPlatChange(pl)}
                        >
                          {typeof count === "number" ? `${label} (${count})` : label}
                        </button>
                      );
                    });
                  })()}
                </div>

                <div className="dtp-chips" style={{ marginTop: 8 }}>
                  <button
                    type="button"
                    className={`dtp-chip ${voucherFilterMode === "all" ? "active" : ""}`}
                    onClick={() => setVoucherFilterMode("all")}
                  >
                    Tất cả ưu đãi
                  </button>
                  <button
                    type="button"
                    className={`dtp-chip ${voucherFilterMode === "over50k" ? "good-active" : ""}`}
                    onClick={() => setVoucherFilterMode("over50k")}
                  >
                    Giảm từ 50K+
                  </button>
                  <button
                    type="button"
                    className={`dtp-chip ${voucherFilterMode === "official" ? "good-active" : ""}`}
                    onClick={() => setVoucherFilterMode("official")}
                  >
                    <ShieldCheck size={13} aria-hidden="true" /> Chính hãng / Mall
                  </button>
                </div>
              </div>

              {voucherLoading ? (
                <div style={{ padding: 36, textAlign: "center", color: "var(--dtp-muted)" }}>Đang tải mã giảm giá...</div>
              ) : voucherError ? (
                <div style={{ color: "var(--dtp-bad)" }}>{voucherError}</div>
              ) : visibleVouchers.length === 0 ? (
                <div className="dtp-empty-card">
                  Chưa có mã nào phù hợp bộ lọc sàn hiện tại.
                </div>
              ) : (
                <div className="dtp-voucher-grid">
                  {visibleVouchers.slice(0, 24).map((v) => {
                    const sim = computeVoucherSaving(v, orderSimVnd);
                    const isCopied = copiedCode !== "" && copiedCode === v.coupon_code;
                    const targetHref = v.aff_link || v.link;

                    return (
                      <div key={v.id} className="dtp-voucher-card">
                        <div>
                          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 8 }}>
                            <span className="dtp-verdict neutral">{formatPlatformName(v.platform)}</span>
                            <span style={{ fontSize: 12, fontWeight: 600, color: "var(--dtp-muted)" }} className="dtp-num">
                              Đơn từ {formatPriceVnd(v.min_spend_vnd)}
                            </span>
                          </div>
                          <div style={{ fontSize: 16, fontWeight: 700, color: "var(--dtp-ink)", marginBottom: 4 }}>
                            {formatVoucherBenefit(v)}
                          </div>
                          <div style={{ fontSize: 13, color: "var(--dtp-ink-2)" }}>{v.title}</div>
                          {sim.text && (
                            <div
                              className="dtp-num"
                              style={{
                                marginTop: 8,
                                fontSize: 12,
                                fontWeight: 700,
                                color: sim.ok ? "var(--dtp-good)" : "var(--dtp-bad)",
                              }}
                            >
                              {sim.text}
                            </div>
                          )}
                        </div>

                        <div
                          style={{
                            paddingTop: 12,
                            borderTop: "2px solid var(--dtp-border)",
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "space-between",
                            gap: 10,
                          }}
                        >
                          {v.coupon_code ? (
                            <>
                              <code
                                style={{
                                  fontSize: 13,
                                  fontWeight: 700,
                                  padding: "6px 10px",
                                  borderRadius: 8,
                                  background: "var(--dtp-mustard)",
                                  color: "var(--dtp-ink)",
                                  border: "2px solid var(--dtp-border)",
                                }}
                              >
                                {v.coupon_code}
                              </code>
                              <button
                                type="button"
                                className="dtp-btn-cta"
                                style={{
                                  minHeight: 38,
                                  padding: "6px 14px",
                                  fontSize: 13,
                                  background: isCopied ? "var(--dtp-teal)" : "var(--dtp-cta)",
                                }}
                                onClick={() => void handleCopyVoucher(v)}
                              >
                                {isCopied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}
                                {isCopied ? "Đã sao chép" : "Sao chép mã"}
                              </button>
                            </>
                          ) : (
                            <>
                              <span style={{ fontSize: 12, color: "var(--dtp-muted)" }}>Ưu đãi áp tự động khi mở link</span>
                              {targetHref && (
                                <a
                                  href={targetHref}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="dtp-btn-cta"
                                  style={{ minHeight: 38, padding: "6px 14px", fontSize: 13 }}
                                >
                                  Mở ưu đãi <ExternalLink size={13} aria-hidden="true" />
                                </a>
                              )}
                            </>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      </main>

      {/* Compact 1-Line Production Footer */}
      <footer className="dtp-footer">
        <div className="dtp-container dtp-footer-inner">
          <span>DealTruth VN đối chiếu giá công khai tự động • Liên kết đối tác không tăng giá người mua</span>
          <div className="dtp-footer-links">
            <a href="/cong-cu">Máy tính &amp; Radar</a>
            <a href="/chinh-sach">Phương pháp &amp; Minh bạch</a>
            <a href="https://t.me/affconsole" target="_blank" rel="noopener noreferrer">
              Kênh Telegram
            </a>
          </div>
        </div>
      </footer>

      {/* Mobile Sticky Bottom Navigation */}
      <nav className="dtp-bottom-nav" aria-label="Điều hướng di động">
        <button
          type="button"
          className={`dtp-bottom-btn ${tab === "deals" ? "active" : ""}`}
          onClick={() => setTab("deals")}
        >
          <Tag size={18} aria-hidden="true" />
          <span>Bảng giá</span>
        </button>
        <button
          type="button"
          className={`dtp-bottom-btn ${tab === "compare" ? "active" : ""}`}
          onClick={() => setTab("compare")}
        >
          <GitCompare size={18} aria-hidden="true" />
          <span>So sánh sàn</span>
        </button>
        <button
          type="button"
          className={`dtp-bottom-btn ${tab === "vouchers" ? "active" : ""}`}
          onClick={() => setTab("vouchers")}
        >
          <Ticket size={18} aria-hidden="true" />
          <span>Mã giảm</span>
        </button>
      </nav>

      {/* Slide-Over Detail Drawer */}
      <PreviewDetailDrawer
        item={selectedItem}
        detail={detail}
        loading={detailLoading}
        errorMsg={detailError}
        simMode={simMode}
        alertEnabled={Boolean(selectedItem && alerts[selectedItem.sku_id])}
        onToggleAlert={handleToggleAlert}
        onCompareLive={(q) => {
          setSelectedItem(null);
          void runLiveCompare(q);
        }}
        onClose={() => setSelectedItem(null)}
      />

      {/* Polite Toast */}
      {toastMsg && (
        <div className="dtp-toast" role="status" aria-live="polite">
          {toastMsg}
        </div>
      )}
    </div>
  );
}
