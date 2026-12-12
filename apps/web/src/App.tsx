import { lazy, Suspense, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  Bell,
  BookOpen,
  Bot,
  Calculator,
  FlaskConical,
  GitCompare,
  KeyRound,
  Moon,
  Plus,
  RefreshCw,
  Scale,
  Search,
  Sun,
  Ticket,
  X,
} from "lucide-react";
import { api } from "./api";
import type { AffiliateLinkDraft } from "./components/AffiliateHubView";
import { DeepDiveView } from "./components/DeepDiveView";
import type { DiscoverTab } from "./components/DiscoverModal";
import { WatchlistView } from "./components/WatchlistView";
import { useTheme } from "./theme";
import type { AffiliateViabilityReport, BenchmarkReport, SkuDeepDive, WatchlistItem } from "./types";
import { safeGetStorage, safeSetStorage } from "./utils/browser";

const LazyCompareLiveView = lazy(() =>
  import("./components/CompareLiveView").then((m) => ({ default: m.CompareLiveView }))
);
const LazyVoucherVaultView = lazy(() =>
  import("./components/VoucherVaultView").then((m) => ({ default: m.VoucherVaultView }))
);
const LazyAffiliateHubView = lazy(() =>
  import("./components/AffiliateHubView").then((m) => ({ default: m.AffiliateHubView }))
);
const LazyResearchLabView = lazy(() =>
  import("./components/ResearchLabView").then((m) => ({ default: m.ResearchLabView }))
);
const LazyDiscoverModal = lazy(() =>
  import("./components/DiscoverModal").then((m) => ({ default: m.DiscoverModal }))
);

type Section = "ledger" | "compare" | "vouchers" | "affiliate" | "research";

function isSectionAllowed(sec: string | null, isOpsMode: boolean): sec is Section {
  if (!sec) return false;
  if (sec === "ledger" || sec === "compare" || sec === "vouchers") return true;
  if (isOpsMode && (sec === "affiliate" || sec === "research")) return true;
  return false;
}

function readInitialRouteState(isOpsMode: boolean): {
  section: Section;
  skuId: number | null;
  mobileDossierOpen: boolean;
  compareQuery: string;
} {
  if (typeof window === "undefined") {
    return {
      section: isOpsMode ? "affiliate" : "ledger",
      skuId: null,
      mobileDossierOpen: false,
      compareQuery: "",
    };
  }
  const params = new URLSearchParams(window.location.search);
  const rawTab = params.get("tab");
  const defaultTab: Section = isOpsMode ? "affiliate" : "ledger";
  const section = isSectionAllowed(rawTab, isOpsMode) ? rawTab : defaultTab;
  const rawSku = params.get("sku");
  const parsedSku = rawSku ? Number.parseInt(rawSku, 10) : NaN;
  const skuId = Number.isFinite(parsedSku) && parsedSku > 0 ? parsedSku : null;
  const mobileDossierOpen = params.get("dossier") === "1" && skuId !== null;
  const compareQuery = params.get("q") || "";
  return { section, skuId, mobileDossierOpen, compareQuery };
}

const SUSPENSE_FALLBACK = (
  <div className="sheet sheet-pad" style={{ textAlign: "center", padding: 36, color: "var(--ink-muted)" }}>
    Đang tải giao diện...
  </div>
);

export function App() {
  const isOpsMode =
    typeof window !== "undefined" && window.location.pathname.startsWith("/ops");
  const initialRoute = readInitialRouteState(isOpsMode);

  const { theme, toggleTheme } = useTheme();
  const [section, setSection] = useState<Section>(initialRoute.section);
  const [compareInitialQuery, setCompareInitialQuery] = useState(initialRoute.compareQuery);
  const [voucherPlatformFilter, setVoucherPlatformFilter] = useState("ALL");
  const [affiliateDraft, setAffiliateDraft] = useState<AffiliateLinkDraft | null>(null);
  const [watchlist, setWatchlist] = useState<WatchlistItem[]>([]);
  const [watchlistLoading, setWatchlistLoading] = useState(true);
  const [watchlistError, setWatchlistError] = useState("");
  const [selectedSkuId, setSelectedSkuId] = useState<number | null>(initialRoute.skuId);
  const [mobileDossierOpen, setMobileDossierOpen] = useState(initialRoute.mobileDossierOpen);
  const [isDesktop, setIsDesktop] = useState(() =>
    typeof window !== "undefined" ? window.matchMedia("(min-width: 1080px)").matches : true
  );
  const [deepDive, setDeepDive] = useState<SkuDeepDive | null>(null);
  const [deepDiveLoading, setDeepDiveLoading] = useState(false);
  const [deepDiveError, setDeepDiveError] = useState("");

  const [benchmark, setBenchmark] = useState<BenchmarkReport | null>(null);
  const [viabilityReport, setViabilityReport] = useState<AffiliateViabilityReport | null>(null);
  const [researchLoading, setResearchLoading] = useState(false);
  const [researchError, setResearchError] = useState("");

  const [token, setToken] = useState(() => safeGetStorage("dealtruth_token"));
  const [authValid, setAuthValid] = useState(false);
  const [showTokenModal, setShowTokenModal] = useState(false);
  const [tokenDraft, setTokenDraft] = useState("");
  const [tokenChecking, setTokenChecking] = useState(false);
  const [tokenError, setTokenError] = useState("");
  const [digestText, setDigestText] = useState<string | null>(null);
  const [discoverTab, setDiscoverTab] = useState<DiscoverTab | null>(null);
  const [pollingAll, setPollingAll] = useState(false);
  const [statusBanner, setStatusBanner] = useState("");

  const deepDiveAbortRef = useRef<AbortController | null>(null);
  const lastFocusedRef = useRef<HTMLElement | null>(null);
  const anyModalOpen = digestText !== null || discoverTab !== null || showTokenModal;
  const prevModalOpenRef = useRef(false);

  const pushHistory = useCallback(
    (nextSection: Section, nextSkuId: number | null, nextDossier: boolean, extraQuery = "") => {
      if (typeof window === "undefined") return;
      const defaultTab: Section = isOpsMode ? "affiliate" : "ledger";
      const params = new URLSearchParams();
      if (nextSection !== defaultTab) {
        params.set("tab", nextSection);
      }
      if (nextSection === "ledger" && nextSkuId !== null) {
        params.set("sku", String(nextSkuId));
        if (nextDossier) {
          params.set("dossier", "1");
        }
      }
      if (nextSection === "compare" && extraQuery.trim()) {
        params.set("q", extraQuery.trim());
      }
      const qs = params.toString();
      const targetUrl = `${window.location.pathname}${qs ? `?${qs}` : ""}`;
      if (targetUrl !== `${window.location.pathname}${window.location.search}`) {
        window.history.pushState({ section: nextSection, skuId: nextSkuId, dossier: nextDossier }, "", targetUrl);
      }
    },
    [isOpsMode]
  );

  const loadSkuDossier = useCallback(async (skuId: number) => {
    deepDiveAbortRef.current?.abort();
    const controller = new AbortController();
    deepDiveAbortRef.current = controller;
    setDeepDiveLoading(true);
    setDeepDiveError("");
    try {
      const dd = await api.fetchSkuAnalysis(skuId, controller.signal);
      if (!controller.signal.aborted) {
        setDeepDive(dd);
      }
    } catch (err) {
      if (controller.signal.aborted) return;
      setDeepDive(null);
      setDeepDiveError(`Không tải được hồ sơ kiểm toán: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      if (!controller.signal.aborted) {
        setDeepDiveLoading(false);
      }
    }
  }, []);

  const refreshAll = useCallback(
    async (skuToLoad?: number | null, shouldFetchDossier?: boolean) => {
      setWatchlistLoading(true);
      setWatchlistError("");
      try {
        const wl = await api.fetchWatchlist({ noStore: isOpsMode });
        setWatchlist(wl);
        const preferredId = skuToLoad === undefined ? selectedSkuId : skuToLoad;
        const targetId =
          preferredId !== null && wl.some((item) => item.sku_id === preferredId)
            ? preferredId
            : (wl[0]?.sku_id ?? null);
        setSelectedSkuId(targetId);

        const needDossier = shouldFetchDossier ?? (isDesktop || mobileDossierOpen);
        if (targetId !== null && needDossier) {
          await loadSkuDossier(targetId);
        } else if (targetId === null) {
          setDeepDive(null);
        }
      } catch (err) {
        const msg = `Không kết nối được API: ${err instanceof Error ? err.message : String(err)}`;
        setWatchlistError(msg);
        setStatusBanner(msg);
      } finally {
        setWatchlistLoading(false);
      }
    },
    [isDesktop, isOpsMode, loadSkuDossier, mobileDossierOpen, selectedSkuId]
  );

  const loadResearchData = useCallback(async () => {
    const cleaned = token.trim();
    if (!cleaned) {
      setResearchError("Cần nhập Bearer Token quản trị để tải Phòng Nghiên Cứu.");
      return;
    }
    setResearchLoading(true);
    setResearchError("");
    try {
      const [benchRes, viabRes] = await Promise.all([
        api.fetchBenchmark(cleaned),
        api.fetchAffiliateViability(cleaned),
      ]);
      setBenchmark(benchRes);
      setViabilityReport(viabRes);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      const low = msg.toLowerCase();
      if (low.includes("bearer") || low.includes("401") || low.includes("token")) {
        setAuthValid(false);
      }
      setResearchError(`Không tải được dữ liệu Nghiên cứu: ${msg}`);
    } finally {
      setResearchLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const mq = window.matchMedia("(min-width: 1080px)");
    const onChange = (e: MediaQueryListEvent) => setIsDesktop(e.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    refreshAll(initialRoute.skuId, isDesktop || initialRoute.mobileDossierOpen);
    if (isOpsMode) {
      const saved = safeGetStorage("dealtruth_token");
      if (saved) {
        api
          .verifyToken(saved)
          .then(() => setAuthValid(true))
          .catch(() => setAuthValid(false));
      }
    }
    return () => deepDiveAbortRef.current?.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (
      isOpsMode &&
      section === "research" &&
      token.trim() &&
      !benchmark &&
      !researchLoading &&
      !researchError
    ) {
      loadResearchData();
    }
  }, [isOpsMode, section, token, benchmark, researchLoading, researchError, loadResearchData]);

  useEffect(() => {
    if (typeof window === "undefined") return;
    const onPopState = () => {
      const state = readInitialRouteState(isOpsMode);
      setSection(state.section);
      setMobileDossierOpen(state.mobileDossierOpen);
      if (state.compareQuery) setCompareInitialQuery(state.compareQuery);
      if (state.skuId !== null) {
        setSelectedSkuId(state.skuId);
        if (isDesktop || state.mobileDossierOpen) {
          loadSkuDossier(state.skuId);
        }
      }
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [isOpsMode, isDesktop, loadSkuDossier]);

  useEffect(() => {
    if (anyModalOpen && !prevModalOpenRef.current) {
      lastFocusedRef.current = document.activeElement as HTMLElement | null;
    } else if (!anyModalOpen && prevModalOpenRef.current) {
      lastFocusedRef.current?.focus();
      lastFocusedRef.current = null;
    }
    prevModalOpenRef.current = anyModalOpen;
  }, [anyModalOpen]);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setDigestText(null);
        setDiscoverTab(null);
        setShowTokenModal(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    if (!statusBanner) return;
    const timer = window.setTimeout(() => setStatusBanner(""), 6500);
    return () => window.clearTimeout(timer);
  }, [statusBanner]);

  function handleNavigateSection(nextSec: Section) {
    setSection(nextSec);
    if (nextSec !== "ledger") {
      setMobileDossierOpen(false);
    }
    pushHistory(nextSec, selectedSkuId, false, nextSec === "compare" ? compareInitialQuery : "");
  }

  async function handleSelectSku(skuId: number) {
    setSelectedSkuId(skuId);
    const openingMobile = !isDesktop;
    if (openingMobile) {
      setMobileDossierOpen(true);
    }
    pushHistory("ledger", skuId, openingMobile);
    await loadSkuDossier(skuId);
  }

  function handleBackMobile() {
    setMobileDossierOpen(false);
    pushHistory("ledger", selectedSkuId, false);
  }

  function openTokenModal() {
    setTokenDraft(token);
    setTokenError("");
    setShowTokenModal(true);
  }

  async function handlePollAllNow() {
    setPollingAll(true);
    setStatusBanner("Đang quét giá thật toàn bộ danh sách Tiki / TGDĐ / CellphoneS / FPT Shop...");
    try {
      const res = await api.pollAllNow(token);
      await refreshAll(undefined, isDesktop || mobileDossierOpen);
      setStatusBanner(
        `Đã quét ${res.polled} link: ${res.ok} thành công, ${res.waf_handoff} chuyển Extension, ${res.errors} lỗi.`
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      const low = msg.toLowerCase();
      if (low.includes("bearer") || low.includes("401") || low.includes("token")) {
        setAuthValid(false);
        openTokenModal();
        setStatusBanner("Cần nhập Bearer Token quản trị để kích hoạt Quét giá ngay.");
      } else {
        setStatusBanner(`Lỗi quét giá: ${msg}`);
      }
    } finally {
      setPollingAll(false);
    }
  }

  function handleTokenChange(nextToken: string) {
    setToken(nextToken);
    safeSetStorage("dealtruth_token", nextToken);
    if (!nextToken.trim()) {
      setAuthValid(false);
      return;
    }
    api
      .verifyToken(nextToken.trim())
      .then(() => {
        setAuthValid(true);
        setResearchError("");
      })
      .catch(() => setAuthValid(false));
  }

  async function handleVerifyAndSaveToken(e: FormEvent) {
    e.preventDefault();
    const cleaned = tokenDraft.trim();
    if (!cleaned) {
      setTokenError("Vui lòng nhập Bearer Token quản trị (EXT_INGEST_TOKEN).");
      return;
    }
    setTokenChecking(true);
    setTokenError("");
    try {
      await api.verifyToken(cleaned);
      setToken(cleaned);
      safeSetStorage("dealtruth_token", cleaned);
      setAuthValid(true);
      setResearchError("");
      setShowTokenModal(false);
      setStatusBanner("Đã xác thực Bearer Token — bạn có thể Quét giá ngay và Quản lý Watchlist.");
    } catch {
      setAuthValid(false);
      setTokenError("Token chưa đúng, vui lòng kiểm tra lại giá trị EXT_INGEST_TOKEN trong cấu hình hệ thống.");
    } finally {
      setTokenChecking(false);
    }
  }

  async function handlePreviewDigest() {
    const cleaned = token.trim();
    if (!cleaned) {
      openTokenModal();
      setStatusBanner("Cần nhập Bearer Token quản trị để xem trước Bản tin 23:30.");
      return;
    }
    try {
      const res = await api.fetchDigestPreview(cleaned);
      setDigestText(res.digest_text);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      const low = msg.toLowerCase();
      if (low.includes("bearer") || low.includes("401") || low.includes("token")) {
        setAuthValid(false);
        openTokenModal();
        setStatusBanner("Cần nhập Bearer Token quản trị hợp lệ để xem trước Bản tin 23:30.");
      } else {
        setStatusBanner(`Lỗi tải bản tin 23:30: ${msg}`);
      }
    }
  }

  const genuineCount = watchlist.filter(
    (i) => i.verdict === "GENUINE_DEEP_DEAL" || i.verdict === "GENUINE_MODEST_DEAL"
  ).length;
  const fakeCount = watchlist.filter(
    (i) => i.verdict === "FAKE_DISCOUNT_PUMP_AND_DROP" || i.verdict === "OVERPRICED_VS_HISTORY"
  ).length;
  const needExtCount = watchlist.filter(
    (i) => i.poll_mode === "extension_only" || i.poll_mode === "needs_extension_capture"
  ).length;

  const shouldMountDossier = isDesktop || mobileDossierOpen;

  return (
    <div className="shell">
      <header className="masthead">
        <div className="masthead-top">
          <div className="brand">
            <div className="brand-mark" aria-hidden="true">
              <Scale size={20} strokeWidth={1.75} />
            </div>
            <div>
              {isOpsMode ? (
                <>
                  <h1>DealTruth OPS</h1>
                  <p className="brand-sub">Bàn Điều Hành Nội Bộ — Quản trị Watchlist, Link Affiliate &amp; Thí Nghiệm A/B</p>
                </>
              ) : (
                <>
                  <h1>DealTruth VN</h1>
                  <p className="brand-sub">Kiểm chứng giảm giá thực — đối chiếu lịch sử ngày thường 30–90 ngày</p>
                </>
              )}
            </div>
          </div>

          <div className="masthead-controls">
            {isOpsMode ? (
              <nav className="editorial-nav" aria-label="Điều hướng vận hành">
                <button
                  type="button"
                  className={`nav-item ${section === "affiliate" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("affiliate")}
                >
                  <Bot size={15} aria-hidden="true" /> Kiếm Tiền &amp; Bot
                </button>
                <button
                  type="button"
                  className={`nav-item ${section === "ledger" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("ledger")}
                >
                  <BookOpen size={15} aria-hidden="true" /> Quản Lý Sổ Deal
                </button>
                <button
                  type="button"
                  className={`nav-item ${section === "compare" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("compare")}
                >
                  <GitCompare size={15} aria-hidden="true" /> So Sánh &amp; Lưu
                </button>
                <button
                  type="button"
                  className={`nav-item ${section === "vouchers" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("vouchers")}
                >
                  <Ticket size={15} aria-hidden="true" /> Kho Voucher
                </button>
                <button
                  type="button"
                  className={`nav-item ${section === "research" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("research")}
                >
                  <FlaskConical size={15} aria-hidden="true" /> Phòng Nghiên Cứu
                </button>
              </nav>
            ) : (
              <nav className="editorial-nav public-nav-desktop" aria-label="Điều hướng chính">
                <button
                  type="button"
                  className={`nav-item ${section === "ledger" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("ledger")}
                >
                  <BookOpen size={15} aria-hidden="true" /> Sổ Deal
                </button>
                <button
                  type="button"
                  className={`nav-item ${section === "compare" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("compare")}
                >
                  <GitCompare size={15} aria-hidden="true" /> So Sánh Giá
                </button>
                <button
                  type="button"
                  className={`nav-item ${section === "vouchers" ? "active" : ""}`}
                  onClick={() => handleNavigateSection("vouchers")}
                >
                  <Ticket size={15} aria-hidden="true" /> Kho Voucher
                </button>
                <a
                  className="nav-item"
                  href="/cong-cu"
                  style={{ textDecoration: "none" }}
                >
                  <Calculator size={15} aria-hidden="true" /> Máy Tính Giá
                </a>
              </nav>
            )}

            <div className="toolbar">
              <button
                type="button"
                className="btn"
                onClick={toggleTheme}
                aria-label={theme === "paper" ? "Chuyển sang chế độ Đêm Ấm" : "Chuyển sang chế độ Giấy Ấm"}
              >
                {theme === "paper" ? <Moon size={14} aria-hidden="true" /> : <Sun size={14} aria-hidden="true" />}
                {theme === "paper" ? "Đêm Ấm" : "Giấy Ấm"}
              </button>

              {isOpsMode && (
                <>
                  <a className="btn" href="/" style={{ textDecoration: "none" }}>
                    ← Trang Công Khai
                  </a>
                  <button
                    type="button"
                    className="btn"
                    onClick={openTokenModal}
                    style={{
                      borderColor: authValid ? "var(--audit-real)" : "var(--audit-amber)",
                      color: authValid ? "var(--audit-real)" : "var(--audit-amber)",
                    }}
                    aria-label="Cấu hình Bearer Token quản trị"
                  >
                    <KeyRound size={14} aria-hidden="true" />
                    {authValid ? "Đã mở khóa" : "Nhập Token"}
                  </button>
                  <button type="button" className="btn" onClick={() => setDiscoverTab("search")}>
                    <Search size={14} aria-hidden="true" /> Khám phá &amp; Lấy giá
                  </button>
                  <button type="button" className="btn" disabled={pollingAll} onClick={handlePollAllNow}>
                    <RefreshCw size={14} className={pollingAll ? "spin" : ""} aria-hidden="true" />{" "}
                    {pollingAll ? "Đang quét..." : "Quét giá ngay"}
                  </button>
                  <button type="button" className="btn" onClick={handlePreviewDigest}>
                    <Bell size={14} aria-hidden="true" /> Bản tin 23:30
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => setDiscoverTab("url")}
                  >
                    <Plus size={14} aria-hidden="true" /> Theo dõi mới
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      </header>

      {statusBanner && (
        <div className="status-strip" role="status" aria-live="polite">
          <span>{statusBanner}</span>
          <button
            type="button"
            className="status-close"
            onClick={() => setStatusBanner("")}
            aria-label="Đóng thông báo"
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      )}

      <main>
        {section === "ledger" ? (
          <>
            <div
              className={`metrics-rail ${!isOpsMode ? "metrics-3" : ""}`}
              aria-label="Tổng hợp sổ kiểm toán"
            >
              <div className="metric-cell">
                <span className="metric-label">Sản phẩm theo dõi</span>
                <span className="metric-val">{watchlist.length}</span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Đang giảm giá thật</span>
                <span className="metric-val" style={{ color: "var(--audit-real)" }}>
                  {genuineCount}
                </span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Cảnh báo giá ảo / đắt</span>
                <span className="metric-val" style={{ color: "var(--audit-fake)" }}>
                  {fakeCount}
                </span>
              </div>
              {isOpsMode && (
                <div className="metric-cell">
                  <span className="metric-label">Cần quét Extension</span>
                  <span className="metric-val" style={{ color: "var(--audit-amber)" }}>
                    {needExtCount}
                  </span>
                </div>
              )}
            </div>

            <div className={`split-ledger ${mobileDossierOpen ? "mobile-dossier-open" : ""}`}>
              <WatchlistView
                items={watchlist}
                selectedSkuId={selectedSkuId}
                onSelectSku={handleSelectSku}
                loading={watchlistLoading}
                errorMsg={watchlistError}
                onRetry={() => refreshAll(undefined, isDesktop || mobileDossierOpen)}
                isOpsMode={isOpsMode}
              />
              {shouldMountDossier && (
                <DeepDiveView
                  detail={deepDive}
                  token={token}
                  onRefresh={(nextId) =>
                    refreshAll(nextId === undefined ? selectedSkuId : nextId, isDesktop || mobileDossierOpen)
                  }
                  onBackMobile={handleBackMobile}
                  onAuthError={openTokenModal}
                  isOpsMode={isOpsMode}
                  loading={deepDiveLoading}
                  errorMsg={deepDiveError}
                  onRetry={() => selectedSkuId !== null && loadSkuDossier(selectedSkuId)}
                />
              )}
            </div>
          </>
        ) : section === "compare" ? (
          <Suspense fallback={SUSPENSE_FALLBACK}>
            <LazyCompareLiveView
              token={token}
              onTokenChange={handleTokenChange}
              onAuthError={openTokenModal}
              isOpsMode={isOpsMode}
              initialQuery={compareInitialQuery}
              onOpenVouchers={(plat) => {
                setVoucherPlatformFilter(plat || "ALL");
                handleNavigateSection("vouchers");
              }}
              onConvertLink={
                isOpsMode
                  ? (item) => {
                      setAffiliateDraft({
                        url: item.url,
                        title: item.title,
                        shop_name: item.shop_name,
                        price_vnd: item.selling_price_vnd,
                        thumbnail_url: item.thumbnail_url,
                      });
                      handleNavigateSection("affiliate");
                    }
                  : undefined
              }
              onTracked={async (skuId, msg) => {
                setStatusBanner(msg);
                await refreshAll(skuId, isDesktop || mobileDossierOpen);
              }}
            />
          </Suspense>
        ) : section === "vouchers" ? (
          <Suspense fallback={SUSPENSE_FALLBACK}>
            <LazyVoucherVaultView
              token={token}
              initialPlatform={voucherPlatformFilter}
              onAuthError={openTokenModal}
              isOpsMode={isOpsMode}
            />
          </Suspense>
        ) : isOpsMode && section === "affiliate" ? (
          <Suspense fallback={SUSPENSE_FALLBACK}>
            <LazyAffiliateHubView
              token={token}
              initialDraft={affiliateDraft}
              onAuthError={openTokenModal}
            />
          </Suspense>
        ) : isOpsMode ? (
          <Suspense fallback={SUSPENSE_FALLBACK}>
            <LazyResearchLabView
              report={benchmark}
              viability={viabilityReport}
              loading={researchLoading}
              errorMsg={researchError}
              onRetry={loadResearchData}
            />
          </Suspense>
        ) : null}
      </main>

      {!isOpsMode && (
        <footer className="site-footer">
          <div>DealTruth VN — Kiểm chứng giảm giá thật 3 lớp &amp; đối chiếu 30–90 ngày.</div>
          <div style={{ display: "flex", gap: 12, flexWrap: "wrap" }}>
            <a href="/cong-cu">Máy Tính &amp; Radar Tech</a>
            <a href="/chinh-sach">Phương Pháp &amp; Công Bố Affiliate</a>
            <a href="https://t.me/affconsole" target="_blank" rel="noopener noreferrer">
              Kênh Telegram @affconsole
            </a>
          </div>
        </footer>
      )}

      {!isOpsMode && (
        <nav className="mobile-bottom-nav" aria-label="Điều hướng nhanh trên di động">
          <button
            type="button"
            className={`mobile-nav-tab ${section === "ledger" ? "active" : ""}`}
            onClick={() => handleNavigateSection("ledger")}
          >
            <BookOpen size={17} aria-hidden="true" />
            <span>Sổ Deal</span>
          </button>
          <button
            type="button"
            className={`mobile-nav-tab ${section === "compare" ? "active" : ""}`}
            onClick={() => handleNavigateSection("compare")}
          >
            <GitCompare size={17} aria-hidden="true" />
            <span>So Sánh</span>
          </button>
          <button
            type="button"
            className={`mobile-nav-tab ${section === "vouchers" ? "active" : ""}`}
            onClick={() => handleNavigateSection("vouchers")}
          >
            <Ticket size={17} aria-hidden="true" />
            <span>Voucher</span>
          </button>
          <a className="mobile-nav-tab" href="/cong-cu">
            <Calculator size={17} aria-hidden="true" />
            <span>Máy Tính</span>
          </a>
        </nav>
      )}

      {isOpsMode && digestText !== null && (
        <div className="modal-backdrop" onClick={() => setDigestText(null)}>
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="digest-modal-title"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 id="digest-modal-title" className="serif" style={{ marginTop: 0, fontSize: 19 }}>
              Xem trước Bản tin Telegram 23:30 Trước Giờ Vàng 0h
            </h3>
            <pre className="digest-box">{digestText}</pre>
            <button type="button" className="btn" style={{ marginTop: 12 }} onClick={() => setDigestText(null)}>
              Đóng
            </button>
          </div>
        </div>
      )}

      {isOpsMode && discoverTab !== null && (
        <Suspense fallback={null}>
          <LazyDiscoverModal
            initialTab={discoverTab}
            token={token}
            onTokenChange={handleTokenChange}
            onAuthError={openTokenModal}
            onClose={() => setDiscoverTab(null)}
            onAdded={async (skuId, msg) => {
              if (!isDesktop) setMobileDossierOpen(true);
              setStatusBanner(msg);
              await refreshAll(skuId, true);
            }}
            onSeedLiveComplete={async (msg) => {
              setStatusBanner(msg);
              await refreshAll(null, isDesktop);
            }}
          />
        </Suspense>
      )}

      {isOpsMode && showTokenModal && (
        <div className="modal-backdrop" onClick={() => setShowTokenModal(false)}>
          <div
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="token-modal-title"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 id="token-modal-title" className="serif" style={{ marginTop: 0, fontSize: 19 }}>
              Mở khóa Thao tác Quản Trị
            </h3>
            <p style={{ margin: "0 0 12px", fontSize: 13, color: "var(--ink-secondary)", lineHeight: 1.5 }}>
              Các thao tác ghi dữ liệu, quét giá hàng loạt và gửi bản tin yêu cầu mã Bearer Token quản trị.
            </p>
            <form onSubmit={handleVerifyAndSaveToken} style={{ display: "grid", gap: 10 }}>
              <label style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                Bearer Token quản trị
                <input
                  className="input"
                  type="password"
                  autoFocus
                  style={{ marginTop: 4 }}
                  placeholder="Dán EXT_INGEST_TOKEN..."
                  value={tokenDraft}
                  onChange={(e) => setTokenDraft(e.target.value)}
                />
              </label>
              {tokenError && (
                <div style={{ fontSize: 12.5, color: "var(--audit-fake)" }}>{tokenError}</div>
              )}
              <div style={{ display: "flex", gap: 10, marginTop: 4 }}>
                <button type="submit" className="btn btn-primary" disabled={tokenChecking}>
                  {tokenChecking ? "Đang kiểm tra..." : "Kiểm tra & Lưu"}
                </button>
                <button type="button" className="btn" onClick={() => setShowTokenModal(false)}>
                  Đóng
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
