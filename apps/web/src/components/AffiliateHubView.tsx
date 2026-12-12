import { useEffect, useState, type FormEvent } from "react";
import {
  AlertTriangle,
  Bot,
  Check,
  ChevronDown,
  ChevronUp,
  Copy,
  ExternalLink,
  Link2,
  Loader2,
  RefreshCw,
  Send,
  TrendingUp,
} from "lucide-react";
import { api, fmtVnd } from "../api";
import { copyTextSafe } from "../utils/browser";
import type {
  AffiliateConvertResponse,
  AffiliateOrdersResponse,
  AffiliateSummaryResponse,
  InlineKeyboardButton,
} from "../types";

export interface AffiliateLinkDraft {
  url: string;
  title?: string;
  shop_name?: string;
  price_vnd?: number;
  thumbnail_url?: string;
}

interface Props {
  token: string;
  initialDraft?: AffiliateLinkDraft | null;
  onAuthError?: () => void;
}

function isAuthErr(msg: string): boolean {
  const low = msg.toLowerCase();
  return low.includes("bearer") || low.includes("401") || low.includes("token");
}

export function AffiliateHubView({ token, initialDraft, onAuthError }: Props) {
  const [summary, setSummary] = useState<AffiliateSummaryResponse | null>(null);
  const [loading, setLoading] = useState(() => Boolean(token.trim()));
  const [syncingCamps, setSyncingCamps] = useState(false);
  const [seedingOpp04, setSeedingOpp04] = useState(false);
  const [banner, setBanner] = useState("");
  const [errMsg, setErrMsg] = useState("");

  // Link converter form
  const [convertUrl, setConvertUrl] = useState("");
  const [convertPrice, setConvertPrice] = useState("");
  const [convertShop, setConvertShop] = useState("");
  const [convertTitle, setConvertTitle] = useState("");
  const [convertThumb, setConvertThumb] = useState("");
  const [convertChannel, setConvertChannel] = useState("link_converter");
  const [convertExp, setConvertExp] = useState("exp_audit_card");
  const [converting, setConverting] = useState(false);
  const [convertRes, setConvertRes] = useState<AffiliateConvertResponse | null>(null);
  const [postTab, setPostTab] = useState<"telegram" | "facebook">("telegram");
  const [editablePost, setEditablePost] = useState("");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Roundup broadcast composer
  const [broadcastPlat, setBroadcastPlat] = useState("ALL");
  const [broadcastExp, setBroadcastExp] = useState("exp_audit_card");
  const [broadcastText, setBroadcastText] = useState("");
  const [broadcastImg, setBroadcastImg] = useState("");
  const [broadcastBtns, setBroadcastBtns] = useState<InlineKeyboardButton[][]>([]);
  const [buildingBroadcast, setBuildingBroadcast] = useState(false);
  const [sendingTg, setSendingTg] = useState(false);

  // AccessTrade orders report
  const [orderDays, setOrderDays] = useState(14);
  const [orders, setOrders] = useState<AffiliateOrdersResponse | null>(null);
  const [loadingOrders, setLoadingOrders] = useState(false);

  // Collapsible Telegram setup guide
  const [showBotGuide, setShowBotGuide] = useState(false);

  async function loadSummary(activeToken: string = token) {
    const cleaned = activeToken.trim();
    if (!cleaned) {
      setSummary(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrMsg("");
    try {
      const res = await api.fetchAffiliateSummary(cleaned);
      setSummary(res);
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      if (isAuthErr(msg)) {
        setErrMsg("Cần nhập Bearer Token quản trị để tải dữ liệu Affiliate.");
        onAuthError?.();
      } else {
        setErrMsg(`Không tải được dữ liệu Affiliate: ${msg}`);
      }
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!token.trim()) {
      setSummary(null);
      setLoading(false);
      return;
    }
    loadSummary(token);
  }, [token]);

  useEffect(() => {
    if (initialDraft?.url) {
      setConvertUrl(initialDraft.url);
      setConvertTitle(initialDraft.title || "");
      setConvertShop(initialDraft.shop_name || "");
      setConvertThumb(initialDraft.thumbnail_url || "");
      setConvertPrice(initialDraft.price_vnd ? String(initialDraft.price_vnd) : "");
      setConvertRes(null);
      setErrMsg("");
      setBanner("Đã điền sẵn link từ So Sánh Đa Sàn — bấm \"Tìm Mã & Bọc Link\" để tạo link affiliate.");
    }
  }, [initialDraft]);

  useEffect(() => {
    if (!convertRes) {
      setEditablePost("");
      return;
    }
    setEditablePost(
      postTab === "telegram"
        ? convertRes.post_html_telegram || convertRes.post_template_telegram
        : convertRes.post_template_facebook
    );
  }, [convertRes, postTab]);

  function handleWriteError(err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    if (isAuthErr(msg)) {
      setErrMsg("Cần nhập Bearer Token quản trị để thực hiện thao tác này.");
      onAuthError?.();
    } else {
      setErrMsg(msg);
    }
  }

  async function handleCopy(key: string, textVal: string) {
    if (!textVal) return;
    const ok = await copyTextSafe(textVal);
    if (ok) {
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(null), 1600);
    } else {
      setErrMsg("Trình duyệt chặn Clipboard tự động — vui lòng copy thủ công nội dung bên dưới.");
    }
  }

  async function handleSyncCampaigns() {
    setSyncingCamps(true);
    setErrMsg("");
    setBanner("");
    try {
      const res = await api.syncAffiliateCampaigns(token);
      setBanner(
        `Đã đồng bộ ${res.total_approved} chiến dịch AccessTrade đã duyệt (${res.inserted} mới, ${res.updated} cập nhật).`
      );
      await loadSummary();
    } catch (err) {
      handleWriteError(err);
    } finally {
      setSyncingCamps(false);
    }
  }

  async function handleSeedOpp04() {
    setSeedingOpp04(true);
    setErrMsg("");
    setBanner("");
    try {
      const res = await api.seedOpp04TechCatalog(token);
      setBanner(
        `Đã nạp ${res.saved}/${res.attempted} SKU công nghệ CellphoneS chính hãng (OPP_04) và khởi tạo ${res.opp05_links_ready} link ưu đãi Ví/Ngân hàng số (OPP_05).`
      );
      await loadSummary();
    } catch (err) {
      handleWriteError(err);
    } finally {
      setSeedingOpp04(false);
    }
  }

  async function handleConvert(e: FormEvent) {
    e.preventDefault();
    if (!convertUrl.trim()) {
      setErrMsg("Hãy dán link sản phẩm Shopee, Tiki, Lazada, TikTok Shop hoặc CellphoneS/FPT.");
      return;
    }
    setConverting(true);
    setErrMsg("");
    setBanner("");
    try {
      const parsedPrice = convertPrice.trim() ? Number(convertPrice.trim().replace(/[.,]/g, "")) : undefined;
      const res = await api.convertAffiliateLink(token, {
        url: convertUrl.trim(),
        title: convertTitle.trim(),
        shop_name: convertShop.trim(),
        price_vnd: parsedPrice && parsedPrice > 0 ? parsedPrice : undefined,
        thumbnail_url: convertThumb.trim(),
        source_channel: convertChannel,
        experiment_group: convertExp,
        create_short_link: true,
      });
      setConvertRes(res);
      setPostTab("telegram");
      setBanner(`Đã bọc link ${res.platform.toUpperCase()} (${res.tracked_go_path}) [${res.experiment_group}] và tìm thấy ${res.matched_vouchers.length} mã gợi ý.`);
      await loadSummary();
    } catch (err) {
      handleWriteError(err);
    } finally {
      setConverting(false);
    }
  }

  async function handlePreviewBroadcast() {
    setBuildingBroadcast(true);
    setErrMsg("");
    try {
      const res = await api.previewAffiliateBroadcast(token, {
        platform: broadcastPlat,
        voucher_limit: 6,
        deal_limit: 3,
        experiment_group: broadcastExp,
      });
      setBroadcastText(res.html_caption || res.message_text);
      setBroadcastImg(res.card_image_data_url || "");
      setBroadcastBtns(res.inline_buttons || []);
      const modeLabel =
        (res.experiment_group || broadcastExp) === "exp_voucher_plain"
          ? "bản tin đối chứng văn bản thuần (Control)"
          : "poster PNG + bản tin kiểm toán";
      setBanner(`Đã soạn ${modeLabel} gồm ${res.deal_count} deal thật và ${res.voucher_count} mã đa dạng shop.`);
    } catch (err) {
      handleWriteError(err);
    } finally {
      setBuildingBroadcast(false);
    }
  }

  async function handleSendTelegram(
    textToSend: string,
    cardImage?: string,
    inlineButtons?: InlineKeyboardButton[][],
    useHtml: boolean = true,
    expGroup: string = "exp_audit_card"
  ) {
    if (!textToSend.trim()) return;
    if (!window.confirm("Xác nhận gửi bản tin này trực tiếp lên kênh Telegram?")) {
      return;
    }
    setSendingTg(true);
    setErrMsg("");
    try {
      const res = await api.sendAffiliateBroadcast(token, {
        message_text: textToSend,
        parse_mode: useHtml ? "HTML" : undefined,
        card_image_data_url: cardImage || undefined,
        inline_buttons: inlineButtons && inlineButtons.length ? inlineButtons : undefined,
        experiment_group: expGroup,
      });
      if (res.sent) {
        setBanner(res.detail);
      } else {
        setErrMsg(res.detail);
      }
    } catch (err) {
      handleWriteError(err);
    } finally {
      setSendingTg(false);
    }
  }

  async function handleLoadOrders(daysVal: number) {
    setOrderDays(daysVal);
    setLoadingOrders(true);
    setErrMsg("");
    try {
      const res = await api.fetchAffiliateOrders(token, daysVal);
      setOrders(res);
    } catch (err) {
      handleWriteError(err);
    } finally {
      setLoadingOrders(false);
    }
  }

  const fullTrackedUrl = convertRes
    ? `${window.location.origin}${convertRes.tracked_go_path}`
    : "";

  return (
    <div style={{ display: "grid", gap: 16 }}>
      <div className="metrics-rail" aria-label="Tổng quan kiếm tiền Affiliate">
        <div className="metric-cell">
          <span className="metric-label">Link Affiliate đã tạo</span>
          <span className="metric-val">{summary?.total_links ?? 0}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Tổng lượt click (/go/...)</span>
          <span className="metric-val" style={{ color: "var(--audit-real)" }}>
            {summary?.total_clicks ?? 0}
          </span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Chiến dịch đã duyệt</span>
          <span className="metric-val">{summary?.approved_campaigns.length ?? 0}</span>
        </div>
        <div className="metric-cell">
          <span className="metric-label">Telegram Bot &amp; Kênh</span>
          <span
            className="metric-val"
            style={{
              fontSize: 15,
              color: summary?.telegram_bot_configured ? "var(--audit-real)" : "var(--audit-amber)",
            }}
          >
            {summary?.telegram_bot_configured ? "Đang bật" : "Chưa gắn Token"}
          </span>
        </div>
      </div>

      {/* Short-term Field Execution Panel: OPP_04 + OPP_05 + Fixed Domain + Shopee XTRA */}
      <section className="sheet sheet-pad" aria-label="Bảng điều khiển thực địa ngắn hạn OPP_04 kết hợp OPP_05">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
          <div>
            <div className="ledger-meta">Thực Thi Thực Địa Ngắn Hạn • Tận Dụng 92% Code Sẵn Có</div>
            <h2 className="serif" style={{ margin: "2px 0 0", fontSize: 20 }}>
              Tổ Hợp OPP_04 (Radar Tech Không Trần) + OPP_05 (Tối Ưu Ví / Thẻ / Trả Góp CPA)
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--ink-muted)" }}>
              Tập trung chiến dịch <code>cellphones_cps</code> + <code>tiktok_cps</code> đã duyệt, trang công khai SSR để nộp hồ sơ Shopee XTRA và gắn kèm ưu đãi thanh toán Ví ShopeePay / MB Bank.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <a
              href="/cong-cu"
              target="_blank"
              rel="noopener noreferrer"
              className="btn btn-sm"
              style={{ textDecoration: "none" }}
            >
              Mở Máy Tính 3 Lớp &amp; Radar SSR <ExternalLink size={12} />
            </a>
            <a
              href="/chinh-sach"
              target="_blank"
              rel="noopener noreferrer"
              className="btn btn-sm"
              style={{ textDecoration: "none" }}
            >
              Chính Sách &amp; Disclosure <ExternalLink size={12} />
            </a>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={seedingOpp04}
              onClick={handleSeedOpp04}
            >
              {seedingOpp04 ? <Loader2 size={13} className="spin" /> : <RefreshCw size={13} />}
              {seedingOpp04 ? "Đang nạp SKU Tech..." : "Nạp 8 SKU Công Nghệ CellphoneS (1–31tr)"}
            </button>
          </div>
        </div>

        <div className="readiness-grid" style={{ marginTop: 12 }}>
          <div className={`readiness-chip ${summary?.fixed_domain_configured ? "approved" : "pending"}`}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <strong style={{ fontSize: 13 }}>1. Domain Cố Định (PUBLIC_BASE_URL)</strong>
              <span
                className="mono"
                style={{
                  fontSize: 12,
                  fontWeight: 700,
                  color: summary?.fixed_domain_configured ? "var(--audit-real)" : "var(--audit-amber)",
                }}
              >
                {summary?.fixed_domain_configured ? "ĐÃ GẮN DOMAIN" : "TUNNEL TẠM"}
              </span>
            </div>
            <div style={{ fontSize: 12, color: "var(--ink-muted)", lineHeight: 1.4 }}>
              {summary?.fixed_domain_configured
                ? `Đang chạy trên ${summary.public_base_url} — link /go/... bền vững & sẵn sàng xét duyệt sàn.`
                : "Điền PUBLIC_BASE_URL và CLOUDFLARE_TUNNEL_TOKEN trong cấu hình môi trường để cố định link /go/... & nộp đơn Shopee."}
            </div>
          </div>

          <div className={`readiness-chip ${summary?.shopee_direct_configured ? "approved" : "pending"}`}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <strong style={{ fontSize: 13 }}>2. Shopee XTRA Open GraphQL</strong>
              <span
                className="mono"
                style={{
                  fontSize: 12,
                  fontWeight: 700,
                  color: summary?.shopee_direct_configured ? "var(--audit-real)" : "var(--audit-amber)",
                }}
              >
                {summary?.shopee_direct_configured ? "XTRA TRỰC TIẾP" : "CHỜ APP ID"}
              </span>
            </div>
            <div style={{ fontSize: 12, color: "var(--ink-muted)", lineHeight: 1.4 }}>
              {summary?.shopee_direct_configured
                ? "Tự động tạo shortlink s.shopee.vn gắn subIds mở khóa hoa hồng Seller XTRA không trần."
                : "Adapter GraphQL đã sẵn sàng. Gửi URL /cong-cu và /chinh-sach khi đăng ký affiliate.shopee.vn."}
            </div>
          </div>

          <div className="readiness-chip approved">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
              <strong style={{ fontSize: 13 }}>3. CellphoneS &amp; TikTok Shop CPS</strong>
              <span className="mono" style={{ fontSize: 12, fontWeight: 700, color: "var(--audit-real)" }}>
                CHẠY NGAY
              </span>
            </div>
            <div style={{ fontSize: 12, color: "var(--ink-muted)", lineHeight: 1.4 }}>
              Chiến dịch <code>cellphones_cps</code> (không trần 35k) và <code>tiktok_cps</code> đã duyệt; Bot hỗ trợ <code>/congnghe</code> và <code>/tragop</code>.
            </div>
          </div>
        </div>

        {summary?.opp05_offers && summary.opp05_offers.length > 0 && (
          <div style={{ marginTop: 12, display: "grid", gap: 6 }}>
            <div className="ledger-meta">
              Link /go/... Ưu Đãi Thanh Toán Ví &amp; Ngân Hàng Số Đã Duyệt (OPP_05 • exp_opp05_finance)
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 8 }}>
              {summary.opp05_offers.map((off) => {
                const fullUrl = `${window.location.origin}${off.tracked_go_path}`;
                const key = `opp05-${off.click_code}`;
                return (
                  <div
                    key={off.click_code}
                    style={{
                      padding: "8px 10px",
                      border: "1px solid var(--border-hair)",
                      background: "var(--bg-inset)",
                      borderRadius: 2,
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                    }}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 12.5, fontWeight: 700, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {off.title_vi}
                      </div>
                      <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                        {off.tracked_go_path} • {off.click_count} click
                      </div>
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => handleCopy(key, fullUrl)}
                    >
                      {copiedKey === key ? <Check size={12} /> : <Copy size={12} />}
                      {copiedKey === key ? "Đã copy" : "Copy /go"}
                    </button>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* Platform readiness & campaign sync */}
      <section className="sheet sheet-pad" aria-label="Trạng thái chiến dịch AccessTrade">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="serif" style={{ margin: 0, fontSize: 20 }}>
              Tình Trạng Ghi Nhận Hoa Hồng Theo Sàn (PUB ID: {summary?.pub_id_masked || "Chưa có"})
            </h2>
            <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--ink-muted)" }}>
              Các sàn báo xanh đã có chiến dịch duyệt để ghi nhận hoa hồng và rút gọn link <code>shorten.asia</code>. Sàn báo hổ phách vẫn tạo được Deeplink nhưng cần đăng ký chiến dịch trên AccessTrade mới tính tiền.
            </p>
          </div>
          <button type="button" className="btn" disabled={syncingCamps} onClick={handleSyncCampaigns}>
            {syncingCamps ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <RefreshCw size={14} aria-hidden="true" />}
            {syncingCamps ? "Đang quét..." : "Đồng bộ chiến dịch AccessTrade"}
          </button>
        </div>

        <div className="readiness-grid" style={{ marginTop: 12 }}>
          {(summary?.platform_readiness ?? []).map((pr) => (
            <div key={pr.platform} className={`readiness-chip ${pr.approved ? "approved" : "pending"}`}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                <strong style={{ fontSize: 13 }}>{pr.label}</strong>
                <span
                  className="mono"
                  style={{
                    fontSize: 12,
                    fontWeight: 700,
                    color: pr.approved ? "var(--audit-real)" : "var(--audit-amber)",
                  }}
                >
                  {pr.approved ? "ĐÃ DUYỆT" : "CHƯA DUYỆT"}
                </span>
              </div>
              <div style={{ fontSize: 12, color: "var(--ink-muted)", lineHeight: 1.4 }}>
                {pr.approved ? pr.campaign_name : "Cần bấm Đăng ký trên pub2.accesstrade.vn"}
              </div>
              {!pr.approved && pr.register_url && (
                <a
                  href={pr.register_url}
                  target="_blank"
                  rel="noreferrer"
                  className="mono"
                  style={{ fontSize: 12, color: "var(--audit-amber)", textDecoration: "underline", marginTop: 2 }}
                >
                  Mở đăng ký {pr.label} -&gt;
                </a>
              )}
            </div>
          ))}
        </div>

        {banner && (
          <div className="status-strip" role="status" style={{ marginTop: 12 }}>
            {banner}
          </div>
        )}
        {errMsg && (
          <div className="mono" style={{ marginTop: 10, fontSize: 12.5, color: "var(--audit-fake)" }}>
            {errMsg}
          </div>
        )}
      </section>

      {/* Hero: Link Converter + Voucher Finder + Post Generator */}
      <section className="sheet sheet-pad" aria-label="Dán link tìm mã và bọc link affiliate">
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Link2 size={18} aria-hidden="true" />
          <h2 className="serif" style={{ margin: 0, fontSize: 21 }}>
            Dán Link Sản Phẩm -&gt; Tìm Mã &amp; Bọc Link Affiliate
          </h2>
        </div>
        <p style={{ margin: "4px 0 0", fontSize: 13, color: "var(--ink-muted)" }}>
          Hỗ trợ link Shopee (cả link rút gọn <code>shope.ee</code> / <code>vn.shp.ee</code>), Tiki, Lazada, TikTok Shop, CellphoneS, FPT Shop, TGDĐ.
        </p>

        <form onSubmit={handleConvert} style={{ display: "grid", gap: 10, marginTop: 12 }}>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <input
              className="input"
              aria-label="Link sản phẩm cần bọc Affiliate"
              style={{ flex: "1 1 380px" }}
              placeholder="Dán link sản phẩm (VD: https://cellphones.com.vn/... hoặc https://shopee.vn/...)"
              value={convertUrl}
              onChange={(e) => setConvertUrl(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={converting}>
              {converting ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <Link2 size={14} aria-hidden="true" />}
              {converting ? "Đang xử lý..." : "Tìm Mã & Bọc Link"}
            </button>
          </div>

          <div className="filter-pair">
            <input
              className="input"
              aria-label="Giá sản phẩm tùy chọn"
              placeholder="Giá sản phẩm (tuỳ chọn cho Shopee/Lazada, VD: 595000)"
              value={convertPrice}
              onChange={(e) => setConvertPrice(e.target.value)}
            />
            <input
              className="input"
              aria-label="Tên cửa hàng tùy chọn"
              placeholder="Tên shop (tuỳ chọn để lọc mã Shop, VD: Anessa Official)"
              value={convertShop}
              onChange={(e) => setConvertShop(e.target.value)}
            />
            <select
              aria-label="Kênh chia sẻ"
              value={convertChannel}
              onChange={(e) => setConvertChannel(e.target.value)}
            >
              <option value="link_converter">Web Công Cụ</option>
              <option value="telegram_channel">Kênh Telegram</option>
              <option value="fb_post">Group / Page Facebook</option>
              <option value="zalo">Nhóm Zalo</option>
            </select>
            <select
              aria-label="Nhóm thí nghiệm A/B"
              value={convertExp}
              onChange={(e) => setConvertExp(e.target.value)}
            >
              <option value="exp_opp04_tech_cpa">OPP_04+05: Tech Không Trần + Ví/Thẻ</option>
              <option value="exp_opp05_finance">OPP_05: Tài Chính / Ví CPA</option>
              <option value="exp_audit_card">A/B: Deal Kiểm Toán + Poster</option>
              <option value="exp_voucher_plain">Control: Mã Thuần (Text)</option>
              <option value="exp_golden_hour">A/B: Giờ Vàng (23:30–00:15)</option>
              <option value="exp_bot_direct">Bot Telegram</option>
              <option value="organic">Organic Web</option>
            </select>
          </div>
        </form>

        {convertRes && (
          <div
            style={{
              marginTop: 16,
              paddingTop: 16,
              borderTop: "1px dashed var(--border-hair)",
              display: "grid",
              gap: 12,
            }}
          >
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap" }}>
              <div>
                <div className="ledger-meta">
                  {convertRes.platform.toUpperCase()} • {convertRes.shop_name} • {convertRes.tracking_mode}
                </div>
                <h3 className="serif" style={{ margin: "3px 0 0", fontSize: 18 }}>{convertRes.title}</h3>
              </div>
              {convertRes.selling_price_vnd && (
                <div style={{ textAlign: "right" }}>
                  <div className="mono" style={{ fontSize: 17, fontWeight: 700, color: "var(--audit-real)" }}>
                    {fmtVnd(convertRes.effective_price_vnd ?? convertRes.selling_price_vnd)}
                  </div>
                  {convertRes.voucher_discount_vnd > 0 && (
                    <div className="mono" style={{ fontSize: 12, color: "var(--audit-real)" }}>
                      Đã áp mã -{fmtVnd(convertRes.voucher_discount_vnd)} (từ {fmtVnd(convertRes.selling_price_vnd)})
                    </div>
                  )}
                </div>
              )}
            </div>

            {convertRes.warning_vi && (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  padding: "8px 11px",
                  background: "var(--bg-inset)",
                  border: "1px solid var(--audit-amber)",
                  color: "var(--audit-amber)",
                  fontSize: 12.5,
                }}
              >
                <AlertTriangle size={15} aria-hidden="true" />
                <span>{convertRes.warning_vi}</span>
              </div>
            )}

            <div style={{ display: "grid", gap: 8 }}>
              {convertRes.short_link && (
                <div className="aff-link-box">
                  <div style={{ minWidth: 0, flex: "1 1 260px" }}>
                    <div className="ledger-meta">Link rút gọn AccessTrade (ưu tiên chia sẻ)</div>
                    <div className="mono" style={{ fontSize: 13, fontWeight: 700, wordBreak: "break-all" }}>
                      {convertRes.short_link}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    onClick={() => handleCopy("short", convertRes.short_link)}
                  >
                    {copiedKey === "short" ? <Check size={13} /> : <Copy size={13} />}
                    {copiedKey === "short" ? "Đã copy" : "Copy link gọn"}
                  </button>
                </div>
              )}

              <div className="aff-link-box">
                <div style={{ minWidth: 0, flex: "1 1 260px" }}>
                  <div className="ledger-meta">Link đo Click nội bộ (/go/{convertRes.click_code})</div>
                  <div className="mono" style={{ fontSize: 12.5, wordBreak: "break-all" }}>
                    {fullTrackedUrl}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => handleCopy("go", fullTrackedUrl)}
                >
                  {copiedKey === "go" ? <Check size={13} /> : <Copy size={13} />}
                  {copiedKey === "go" ? "Đã copy" : "Copy /go"}
                </button>
              </div>

              <div className="aff-link-box">
                <div style={{ minWidth: 0, flex: "1 1 260px" }}>
                  <div className="ledger-meta">AccessTrade Deeplink đầy đủ</div>
                  <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)", wordBreak: "break-all" }}>
                    {convertRes.affiliate_url}
                  </div>
                </div>
                <div style={{ display: "flex", gap: 6 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => handleCopy("aff", convertRes.affiliate_url)}
                  >
                    {copiedKey === "aff" ? <Check size={13} /> : <Copy size={13} />}
                    {copiedKey === "aff" ? "Đã copy" : "Copy Deeplink"}
                  </button>
                  <a
                    href={convertRes.short_link || convertRes.affiliate_url}
                    target="_blank"
                    rel="noreferrer"
                    className="btn btn-sm"
                    style={{ textDecoration: "none" }}
                  >
                    Mở thử <ExternalLink size={12} />
                  </a>
                </div>
              </div>
            </div>

            {convertRes.matched_vouchers.length > 0 && (
              <div style={{ display: "grid", gap: 6 }}>
                <div className="ledger-meta">Mã giảm giá khớp được từ Kho Voucher ({convertRes.matched_vouchers.length})</div>
                <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                  {convertRes.matched_vouchers.map((mv, idx) => (
                    <button
                      key={`${mv.code}-${idx}`}
                      type="button"
                      className={`matched-voucher-pill ${mv.missing_vnd > 0 ? "matched-voucher-near" : ""}`}
                      onClick={() => handleCopy(`mv-${idx}`, mv.code || mv.aff_link)}
                    >
                      <span>{mv.label}</span>
                      {mv.code && <Copy size={11} aria-hidden="true" />}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {convertRes.card_image_data_url && (
              <div style={{ display: "grid", gap: 8 }}>
                <div className="ledger-meta">Xem trước Poster bài đăng Telegram (tự vẽ từ dữ liệu thật)</div>
                <img
                  src={convertRes.card_image_data_url}
                  alt="Xem trước ảnh Deal Card Telegram"
                  style={{ width: "100%", maxWidth: 560, borderRadius: 4, border: "1px solid var(--border-hair)" }}
                />
                {convertRes.inline_buttons && convertRes.inline_buttons.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {convertRes.inline_buttons.flat().map((btn, i) => (
                      <a
                        key={`${btn.text}-${i}`}
                        href={btn.url}
                        target="_blank"
                        rel="noreferrer"
                        className="btn btn-sm"
                        style={{ textDecoration: "none" }}
                      >
                        {btn.text}
                      </a>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div style={{ display: "grid", gap: 8 }}>
              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                <div style={{ display: "flex", gap: 6 }}>
                  <button
                    type="button"
                    className={`btn btn-sm ${postTab === "telegram" ? "btn-primary" : ""}`}
                    onClick={() => setPostTab("telegram")}
                  >
                    Mẫu đăng Telegram (HTML)
                  </button>
                  <button
                    type="button"
                    className={`btn btn-sm ${postTab === "facebook" ? "btn-primary" : ""}`}
                    onClick={() => setPostTab("facebook")}
                  >
                    Mẫu đăng Facebook
                  </button>
                </div>
                <div style={{ display: "flex", gap: 8 }}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => handleCopy("post", editablePost)}
                  >
                    {copiedKey === "post" ? <Check size={13} /> : <Copy size={13} />}
                    {copiedKey === "post" ? "Đã copy bài" : "Copy bài đăng"}
                  </button>
                  <button
                    type="button"
                    className="btn btn-primary btn-sm"
                    disabled={sendingTg}
                    onClick={() =>
                      handleSendTelegram(
                        editablePost,
                        convertRes.card_image_data_url,
                        convertRes.inline_buttons,
                        postTab === "telegram",
                        convertRes.experiment_group || convertExp
                      )
                    }
                  >
                    <Send size={13} aria-hidden="true" /> Bắn ảnh + bài sang Telegram
                  </button>
                </div>
              </div>
              <textarea
                rows={6}
                aria-label="Nội dung mẫu bài đăng chỉnh sửa được"
                className="post-template-box"
                value={editablePost}
                onChange={(e) => setEditablePost(e.target.value)}
              />
            </div>
          </div>
        )}
      </section>

      {/* Auto Broadcast Composer */}
      <section className="sheet sheet-pad" aria-label="Soạn bản tin săn sale tự động">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="serif" style={{ margin: 0, fontSize: 19 }}>
              Soạn Bản Tin Kèo Thơm + Mã Hot (Đăng Kênh Telegram / Group FB)
            </h2>
            <p style={{ margin: "3px 0 0", fontSize: 12.5, color: "var(--ink-muted)" }}>
              Tự gom các deal giảm giá thật trong Sổ Kiểm Toán + mã đang hiệu lực từ Kho Voucher kèm sẵn link Affiliate.
            </p>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <select
              aria-label="Lọc sàn cho bản tin"
              value={broadcastPlat}
              onChange={(e) => setBroadcastPlat(e.target.value)}
            >
              <option value="ALL">Tất cả sàn</option>
              <option value="cellphones">CellphoneS (Đã duyệt)</option>
              <option value="shopee">Shopee</option>
              <option value="tiki">Tiki</option>
            </select>
            <select
              aria-label="Nhóm thí nghiệm bản tin"
              value={broadcastExp}
              onChange={(e) => setBroadcastExp(e.target.value)}
            >
              <option value="exp_opp04_tech_cpa">OPP_04+05: Tech Không Trần + Ví/Thẻ</option>
              <option value="exp_audit_card">A/B: Poster + Kiểm Toán</option>
              <option value="exp_voucher_plain">Control: Mã Thuần (Text)</option>
              <option value="exp_golden_hour">A/B: Giờ Vàng</option>
            </select>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={buildingBroadcast}
              onClick={handlePreviewBroadcast}
            >
              {buildingBroadcast ? <Loader2 size={13} className="spin" /> : <Bot size={13} />}
              Tạo bản tin ngay
            </button>
          </div>
        </div>

        {broadcastText && (
          <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
            {broadcastImg && (
              <div style={{ display: "grid", gap: 8 }}>
                <div className="ledger-meta">Xem trước Poster Kho Mã Telegram (tối đa 1 mã / shop, chạm mã để copy)</div>
                <img
                  src={broadcastImg}
                  alt="Xem trước ảnh bản tin Telegram"
                  style={{ width: "100%", maxWidth: 620, borderRadius: 4, border: "1px solid var(--border-hair)" }}
                />
                {broadcastBtns.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {broadcastBtns.flat().map((btn, i) => (
                      <a
                        key={`${btn.text}-${i}`}
                        href={btn.url}
                        target="_blank"
                        rel="noreferrer"
                        className="btn btn-sm"
                        style={{ textDecoration: "none" }}
                      >
                        {btn.text}
                      </a>
                    ))}
                  </div>
                )}
              </div>
            )}
            <textarea
              rows={8}
              aria-label="Nội dung bản tin tổng hợp Telegram"
              className="post-template-box"
              value={broadcastText}
              onChange={(e) => setBroadcastText(e.target.value)}
            />
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => handleCopy("broadcast", broadcastText)}
              >
                {copiedKey === "broadcast" ? <Check size={13} /> : <Copy size={13} />}
                {copiedKey === "broadcast" ? "Đã copy" : "Copy nội dung"}
              </button>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={sendingTg}
                onClick={() =>
                  handleSendTelegram(
                    broadcastText,
                    broadcastImg,
                    broadcastBtns,
                    Boolean(broadcastImg),
                    broadcastExp
                  )
                }
              >
                <Send size={13} /> {broadcastImg ? "Gửi ảnh + bản tin lên Channel" : "Gửi bản tin đối chứng lên Channel"}
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Phase 2 A/B Experiment & Live EPC Tracking */}
      <section className="sheet sheet-pad" aria-label="Đo lường thí nghiệm A/B và EPC thực tế">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 10 }}>
          <div>
            <h3 className="serif" style={{ margin: 0, fontSize: 18 }}>
              Đo Lường Thí Nghiệm A/B &amp; EPC Thực Tế (Phase 2 Tracker)
            </h3>
            <p style={{ margin: "3px 0 0", fontSize: 12.5, color: "var(--ink-muted)" }}>
              Tách biệt nhóm Kiểm toán/Poster, nhóm Mã thuần đối chứng và Giờ vàng (23:30–00:15) để chấm cổng Go/Pivot/Stop.
            </p>
          </div>
          {orders && (
            <span
              className="promo-badge"
              style={{
                borderColor:
                  orders.epc_summary.gate_verdict === "GO"
                    ? "var(--audit-real)"
                    : orders.epc_summary.gate_verdict === "STOP"
                      ? "var(--audit-fake)"
                      : "var(--audit-amber)",
                color:
                  orders.epc_summary.gate_verdict === "GO"
                    ? "var(--audit-real)"
                    : orders.epc_summary.gate_verdict === "STOP"
                      ? "var(--audit-fake)"
                      : "var(--audit-amber)",
                fontWeight: 700,
              }}
            >
              Gate: {orders.epc_summary.gate_verdict}
            </span>
          )}
        </div>

        {orders && (
          <>
            <div className="metrics-rail" style={{ marginBottom: 10 }}>
              <div className="metric-cell">
                <span className="metric-label">EPC Thực Nhận (Approved)</span>
                <span className="metric-val" style={{ color: "var(--audit-real)" }}>
                  {orders.epc_summary.approved_epc_vnd.toFixed(1)}đ
                </span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">EPC Dự Kiến (+Pending)</span>
                <span className="metric-val">{orders.epc_summary.projected_epc_vnd.toFixed(1)}đ</span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Effective CVR</span>
                <span className="metric-val">{orders.epc_summary.effective_cvr_pct.toFixed(2)}%</span>
              </div>
              <div className="metric-cell">
                <span className="metric-label">Tỷ Lệ Duyệt Đơn</span>
                <span className="metric-val">{orders.epc_summary.approval_rate_pct.toFixed(1)}%</span>
              </div>
            </div>
            <div style={{ fontSize: 12.5, color: "var(--ink-secondary)", marginBottom: 10 }}>
              {orders.epc_summary.gate_rationale_vi}
            </div>
          </>
        )}

        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Nhóm Thí Nghiệm</th>
                <th>Số Link</th>
                <th>Tổng Click</th>
                <th>Giờ Vàng / Thường</th>
                {orders && <th>Đơn Duyệt / Tổng</th>}
                {orders && <th>EPC Duyệt</th>}
                {orders && <th>CVR Hiệu Dụng</th>}
              </tr>
            </thead>
            <tbody>
              {(orders?.by_experiment && orders.by_experiment.length > 0
                ? orders.by_experiment.map((row) => {
                    const clickMatch = summary?.clicks_by_experiment.find(
                      (c) => c.experiment_group === row.experiment_group
                    );
                    return (
                      <tr key={row.experiment_group}>
                        <td className="mono">{row.experiment_group}</td>
                        <td className="mono">{row.links_count}</td>
                        <td className="mono">{row.clicks}</td>
                        <td className="mono">
                          {clickMatch ? `${clickMatch.golden_hour_clicks} / ${clickMatch.regular_clicks}` : "—"}
                        </td>
                        <td className="mono">
                          {row.approved_orders} / {row.total_orders}
                        </td>
                        <td className="mono" style={{ color: "var(--audit-real)" }}>
                          {row.approved_epc_vnd.toFixed(1)}đ
                        </td>
                        <td className="mono">{row.effective_cvr_pct.toFixed(2)}%</td>
                      </tr>
                    );
                  })
                : (summary?.clicks_by_experiment || []).map((row) => (
                    <tr key={row.experiment_group}>
                      <td className="mono">{row.experiment_group}</td>
                      <td className="mono">{row.links_count}</td>
                      <td className="mono">{row.click_count}</td>
                      <td className="mono">
                        {row.golden_hour_clicks} / {row.regular_clicks}
                      </td>
                    </tr>
                  )))}
              {(!orders?.by_experiment?.length && !summary?.clicks_by_experiment?.length) && (
                <tr>
                  <td colSpan={orders ? 7 : 4} style={{ color: "var(--ink-muted)", fontSize: 12.5 }}>
                    Chưa có click thí nghiệm nào. Hãy bọc link hoặc gửi bản tin với nhóm thí nghiệm ở trên.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Click History & Orders Report */}
      <div className="dossier-subgrid">
        <section className="sheet sheet-pad" aria-label="Lịch sử link và lượt click">
          <h3 className="serif" style={{ margin: "0 0 10px", fontSize: 18 }}>
            Lịch Sử Bọc Link &amp; Đo Click ({summary?.total_links ?? 0})
          </h3>
          {loading ? (
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>Đang tải...</div>
          ) : !summary || summary.recent_links.length === 0 ? (
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>
              Chưa có link nào được tạo. Hãy dán một link sản phẩm ở trên để tạo link <code>/go/...</code> đầu tiên.
            </div>
          ) : (
            <div style={{ display: "grid", gap: 8, maxHeight: 380, overflowY: "auto" }}>
              {summary.recent_links.map((lk) => (
                <div
                  key={lk.id}
                  style={{
                    padding: "9px 10px",
                    border: "1px solid var(--border-hair)",
                    borderRadius: 2,
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    gap: 10,
                  }}
                >
                  <div style={{ minWidth: 0, flex: "1 1 200px" }}>
                    <div className="ledger-meta">
                      {lk.platform} • {lk.source_channel} • <span className="promo-badge">{lk.experiment_group}</span>
                      {lk.is_golden_hour ? " • Giờ vàng" : ""}
                      {lk.voucher_code ? ` • ${lk.voucher_code}` : ""}
                    </div>
                    <div style={{ fontSize: 13, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {lk.title || lk.target_url}
                    </div>
                    <div className="mono" style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                      {lk.tracked_go_path} {lk.short_link ? `-> ${lk.short_link}` : ""}
                    </div>
                  </div>
                  <div style={{ textAlign: "right", flexShrink: 0 }}>
                    <div className="mono" style={{ fontSize: 14, fontWeight: 700, color: "var(--audit-real)" }}>
                      {lk.click_count} click
                    </div>
                    <button
                      type="button"
                      className="btn btn-sm"
                      style={{ marginTop: 4 }}
                      onClick={() => handleCopy(`lk-${lk.id}`, `${window.location.origin}${lk.tracked_go_path}`)}
                    >
                      {copiedKey === `lk-${lk.id}` ? "Đã copy" : "Copy /go"}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="sheet sheet-pad" aria-label="Báo cáo đơn hàng AccessTrade">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 6 }}>
              <TrendingUp size={16} aria-hidden="true" />
              <h3 className="serif" style={{ margin: 0, fontSize: 18 }}>
                Đơn Hàng &amp; Hoa Hồng AccessTrade
              </h3>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <button type="button" className="btn btn-sm" disabled={loadingOrders} onClick={() => handleLoadOrders(14)}>
                14 ngày
              </button>
              <button type="button" className="btn btn-sm" disabled={loadingOrders} onClick={() => handleLoadOrders(29)}>
                29 ngày
              </button>
            </div>
          </div>

          {!orders ? (
            <div style={{ fontSize: 13, color: "var(--ink-muted)", lineHeight: 1.5 }}>
              Bấm <strong>14 ngày</strong> hoặc <strong>29 ngày</strong> (cần mở khóa Token) để kéo số liệu đơn hàng và hoa hồng thật từ AccessTrade Order API.
            </div>
          ) : (
            <div style={{ display: "grid", gap: 10 }}>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 8 }}>
                <div className="readiness-chip">
                  <span className="ledger-meta">Tổng đơn ({orderDays} ngày)</span>
                  <strong className="mono" style={{ fontSize: 16 }}>
                    {orders.total_orders} ({orders.approved_orders} duyệt / {orders.pending_orders} chờ)
                  </strong>
                </div>
                <div className="readiness-chip approved">
                  <span className="ledger-meta">Hoa hồng dự kiến + duyệt</span>
                  <strong className="mono" style={{ fontSize: 16, color: "var(--audit-real)" }}>
                    {fmtVnd(orders.approved_commission_vnd + orders.pending_commission_vnd)}
                  </strong>
                </div>
              </div>
              {orders.recent_orders.length === 0 ? (
                <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                  Chưa có đơn phát sinh trong {orderDays} ngày gần nhất. Khi người mua bấm link đã duyệt chiến dịch và đặt hàng, đơn sẽ hiện tại đây.
                </div>
              ) : (
                <div style={{ display: "grid", gap: 6, maxHeight: 260, overflowY: "auto" }}>
                  {orders.recent_orders.map((o, i) => (
                    <div
                      key={`${o.order_id}-${i}`}
                      className="mono"
                      style={{ fontSize: 12, padding: "6px 8px", borderBottom: "1px solid var(--border-hair)" }}
                    >
                      [{o.status.toUpperCase()}] {o.merchant} • Đơn {fmtVnd(o.billing_vnd)} • HH{" "}
                      <strong style={{ color: "var(--audit-real)" }}>{fmtVnd(o.pub_commission_vnd)}</strong>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>
      </div>

      {/* Collapsible Telegram Bot Setup Guide */}
      <section className="sheet sheet-pad" aria-label="Hướng dẫn bật Telegram Bot">
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setShowBotGuide((v) => !v)}
          aria-expanded={showBotGuide}
        >
          <Bot size={14} aria-hidden="true" />
          Hướng dẫn bật Bot Telegram Săn Sale 24/7 (2 phút)
          {showBotGuide ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>

        {showBotGuide && (
          <div style={{ marginTop: 12, fontSize: 13, lineHeight: 1.6, color: "var(--ink-secondary)" }}>
            <ol style={{ margin: 0, paddingLeft: 20, display: "grid", gap: 6 }}>
              <li>Mở Telegram, nhắn tin cho <code>@BotFather</code> lệnh <code>/newbot</code> để lấy <code>TELEGRAM_BOT_TOKEN</code>.</li>
              <li>Tạo một Telegram Channel săn sale (hoặc dùng chat cá nhân), thêm bot làm Admin của Channel rồi lấy ID kênh (ví dụ <code>@ten_kenh</code>) điền vào <code>TELEGRAM_CHAT_ID</code>.</li>
              <li>Cập nhật vào file cấu hình môi trường <code>.env</code> các biến <code>TELEGRAM_BOT_TOKEN</code>, <code>TELEGRAM_CHAT_ID</code> rồi khởi động lại dịch vụ worker/api.</li>
              <li>Sau khi bật, bất kỳ ai nhắn tin cho Bot bằng link sản phẩm hoặc lệnh <code>/tim loa jbl</code>, <code>/ma shopee</code> sẽ nhận lại mã giảm giá và link Affiliate tự động.</li>
            </ol>
          </div>
        )}
      </section>
    </div>
  );
}
