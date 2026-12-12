"""Telegram instant deal alert (6h cooldown) and 23:30 Pre-0h double-day digest."""

import asyncio
import html
import json
import logging
import re
from dataclasses import dataclass

import httpx

from dealtruth.engine.models import DealAnalysisResult, DealVerdict, TrapCode

logger = logging.getLogger("dealtruth.telegram")
_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
_BOT_TOKEN_URL_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _make_telegram_client(timeout: float) -> httpx.AsyncClient:
    """Create an httpx client preferring IPv4 to avoid Docker IPv6 ENETUNREACH delays."""
    try:
        return httpx.AsyncClient(
            timeout=timeout,
            transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0"),
        )
    except OSError:
        return httpx.AsyncClient(timeout=timeout)


def _sanitize_telegram_error(raw: str, bot_token: str) -> str:
    """Extract Telegram error description and strip any bot token before logging or returning."""
    msg = (raw or "").strip()
    if msg:
        try:
            parsed = json.loads(msg)
            if isinstance(parsed, dict) and isinstance(parsed.get("description"), str):
                msg = parsed["description"]
        except ValueError:
            pass
    clean_tok = bot_token.strip()
    if clean_tok:
        msg = msg.replace(clean_tok, "[REDACTED]")
    msg = _BOT_TOKEN_URL_RE.sub("bot[REDACTED]", msg)
    return re.sub(r"\s+", " ", msg).strip()[:240]


def _looks_like_html_markup(text: str) -> bool:
    low = (text or "").lower()
    return ("<b>" in low and "</b>" in low) or ("<code>" in low and "</code>" in low)


def _strip_html_tags(text: str) -> str:
    return html.unescape(_HTML_TAG_RE.sub("", text or ""))


async def _post_telegram_with_retry(
    *,
    bot_token: str,
    endpoint: str,
    timeout: float,
    client: httpx.AsyncClient | None,
    has_parse_mode: bool,
    build_request_kwargs,
) -> tuple[bool, str]:
    clean_token = bot_token.strip()
    url = f"https://api.telegram.org/bot{clean_token}/{endpoint}"
    owns_client = client is None
    http = client or _make_telegram_client(timeout)
    last_error = "Không thể kết nối Telegram API."

    try:
        for attempt in range(2):
            try:
                resp = await http.post(url, **build_request_kwargs(False))
                if resp.status_code == 200:
                    return True, ""

                err_raw = resp.text
                if (
                    resp.status_code == 400
                    and has_parse_mode
                    and "can't parse entities" in err_raw.lower()
                ):
                    resp_plain = await http.post(url, **build_request_kwargs(True))
                    if resp_plain.status_code == 200:
                        return True, ""
                    last_error = (
                        _sanitize_telegram_error(resp_plain.text, clean_token)
                        or f"Telegram HTTP {resp_plain.status_code}"
                    )
                    logger.warning(
                        "Telegram %s HTTP %s (plain fallback): %s",
                        endpoint,
                        resp_plain.status_code,
                        last_error,
                    )
                    break

                last_error = _sanitize_telegram_error(err_raw, clean_token) or f"Telegram HTTP {resp.status_code}"
                if resp.status_code >= 500 and attempt == 0:
                    logger.warning(
                        "Telegram %s transient HTTP %s (attempt %s): %s",
                        endpoint,
                        resp.status_code,
                        attempt + 1,
                        last_error,
                    )
                    await asyncio.sleep(0.6)
                    continue

                logger.warning("Telegram %s HTTP %s: %s", endpoint, resp.status_code, last_error)
                break
            except (
                httpx.TimeoutException,
                httpx.ConnectError,
                httpx.RemoteProtocolError,
                httpx.ReadError,
            ) as exc:
                last_error = _sanitize_telegram_error(f"{type(exc).__name__}: {exc}", clean_token) or type(exc).__name__
                logger.warning(
                    "Telegram %s network error (attempt %s): %s",
                    endpoint,
                    attempt + 1,
                    last_error,
                )
                if attempt == 0:
                    await asyncio.sleep(0.6)
                    continue
            except Exception as exc:  # noqa: BLE001
                last_error = _sanitize_telegram_error(f"{type(exc).__name__}: {exc}", clean_token) or type(exc).__name__
                logger.warning("Telegram %s unexpected error: %s", endpoint, last_error)
                break
        return False, last_error
    finally:
        if owns_client:
            await http.aclose()


def _fmt_vnd(amount: int) -> str:
    return f"{amount:,.0f}đ".replace(",", ".")


@dataclass
class DigestCandidate:
    sku_id: int
    title: str
    sku_name: str
    platform: str
    shop_name: str
    url: str
    poll_mode: str
    analysis: DealAnalysisResult


def should_trigger_instant_alert(
    analysis: DealAnalysisResult,
    target_price_vnd: int | None = None,
    min_discount_pct: float = 8.0,
) -> bool:
    """Return True only for genuine deals meeting target price, 90d low, or min discount %."""
    if analysis.verdict not in (DealVerdict.GENUINE_DEEP_DEAL, DealVerdict.GENUINE_MODEST_DEAL):
        return False
    eff = analysis.current_breakdown.effective_public_price_vnd
    if target_price_vnd is not None and eff <= target_price_vnd:
        return True
    if analysis.is_at_90d_low:
        return True
    return analysis.delta_vs_old_pct is not None and abs(analysis.delta_vs_old_pct) >= min_discount_pct


def format_instant_alert(
    title: str,
    sku_name: str,
    platform: str,
    shop_name: str,
    url: str,
    analysis: DealAnalysisResult,
) -> str:
    bd = analysis.current_breakdown
    old_p = analysis.baseline.old_normal_price_vnd if analysis.baseline else bd.effective_public_price_vnd
    delta_v = abs(analysis.delta_vs_old_vnd or 0)
    delta_p = analysis.delta_vs_old_pct or 0.0
    tag = "SALE THẬT SÂU" if analysis.verdict == DealVerdict.GENUINE_DEEP_DEAL else "SALE THẬT"

    lines = [
        f"[{tag} {delta_p:.1f}%] {title} ({sku_name})",
        f"- Nơi bán: {shop_name} ({platform.upper()})",
        f"- Giá thực trả: {_fmt_vnd(bd.effective_public_price_vnd)} (Giá bán {_fmt_vnd(bd.selling_price_vnd)})",
        f"- Giá cũ chuẩn: {_fmt_vnd(old_p)} -> Rẻ hơn {_fmt_vnd(delta_v)} ({delta_p:.1f}%)",
    ]
    if analysis.baseline and analysis.baseline.min_90d_price_vnd is not None:
        low_note = "Đang chạm đáy 90 ngày!" if analysis.is_at_90d_low else f"Đáy 90 ngày: {_fmt_vnd(analysis.baseline.min_90d_price_vnd)}"
        lines.append(f"- Mốc đáy: {low_note}")
    if bd.personal_extra_discount_vnd > 0:
        lines.append(
            f"- Ưu đãi thêm ({bd.applied_conditional_offer or 'Live/Thẻ'}): tối ưu còn {_fmt_vnd(bd.conditional_promo_price_vnd)}"
        )
    if analysis.gift_or_bundle_changed:
        lines.append("- Lưu ý: Quy cách / quà tặng có thay đổi so với ngày thường.")
    lines.append(f"- Link: {url}")
    return "\n".join(lines)


def format_pre_0h_digest(sale_label: str, candidates: list[DigestCandidate]) -> str:
    """Format the 23:30 T-1 pre-0h double-day summary grouped by actionability."""
    good_deals: list[str] = []
    pump_warnings: list[str] = []
    need_ext: list[str] = []

    for c in candidates:
        bd = c.analysis.current_breakdown
        old_p = c.analysis.baseline.old_normal_price_vnd if c.analysis.baseline else None
        has_pump = any(t.code == TrapCode.T2_PUMP_AND_DROP for t in c.analysis.traps)

        if c.poll_mode == "needs_extension_capture":
            need_ext.append(f"  * {c.title} ({c.platform}): cần mở tab Extension cập nhật giá")
        elif c.analysis.verdict in (DealVerdict.GENUINE_DEEP_DEAL, DealVerdict.GENUINE_MODEST_DEAL):
            pct = c.analysis.delta_vs_old_pct or 0.0
            diff = abs(c.analysis.delta_vs_old_vnd or 0)
            good_deals.append(
                f"  * {c.title} ({c.shop_name}): {_fmt_vnd(bd.effective_public_price_vnd)} "
                f"({pct:.1f}% / -{_fmt_vnd(diff)} vs giá cũ {_fmt_vnd(old_p or 0)})"
            )
        elif c.analysis.verdict == DealVerdict.FAKE_DISCOUNT_PUMP_AND_DROP or has_pump or c.analysis.verdict == DealVerdict.OVERPRICED_VS_HISTORY:
            pct = c.analysis.delta_vs_old_pct or 0.0
            pump_warnings.append(
                f"  * {c.title} ({c.shop_name}): hiện {_fmt_vnd(bd.effective_public_price_vnd)} "
                f"({pct:+.1f}% vs giá cũ {_fmt_vnd(old_p or 0)})"
            )

    sections = [f"[BẢN TIN TRƯỚC GIỜ VÀNG 0H — {sale_label}]"]
    sections.append(f"1. Đáng săn lúc 0h ({len(good_deals)}):")
    sections.extend(good_deals or ["  * Chưa có SKU nào đạt ngưỡng giảm thật trước 0h."])
    sections.append(f"2. Đang bơm giá / Đắt hơn thường ngày cần né ({len(pump_warnings)}):")
    sections.extend(pump_warnings or ["  * Không phát hiện sản phẩm bơm giá."])
    if need_ext:
        sections.append(f"3. Cần mở bằng Chrome Extension trước 0h ({len(need_ext)}):")
        sections.extend(need_ext)
    return "\n".join(sections)


async def send_telegram_message_detailed(
    bot_token: str,
    chat_id: str,
    text: str,
    client: httpx.AsyncClient | None = None,
    *,
    parse_mode: str | None = None,
    reply_markup: dict | None = None,
) -> tuple[bool, str]:
    """Send Telegram Bot message and return (ok, sanitized_error_detail)."""
    if not bot_token.strip() or not chat_id.strip():
        return False, "Chưa cấu hình TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID."

    clean_chat = chat_id.strip()
    effective_parse_mode = parse_mode
    if effective_parse_mode is None and _looks_like_html_markup(text):
        effective_parse_mode = "HTML"

    def _build_kwargs(plain_fallback: bool) -> dict:
        payload: dict = {
            "chat_id": clean_chat,
            "text": _strip_html_tags(text) if plain_fallback else text,
            "disable_web_page_preview": True,
        }
        if not plain_fallback and effective_parse_mode:
            payload["parse_mode"] = effective_parse_mode
        if reply_markup:
            payload["reply_markup"] = reply_markup
        return {"json": payload}

    return await _post_telegram_with_retry(
        bot_token=bot_token,
        endpoint="sendMessage",
        timeout=20.0,
        client=client,
        has_parse_mode=bool(effective_parse_mode),
        build_request_kwargs=_build_kwargs,
    )


async def send_telegram_message(
    bot_token: str,
    chat_id: str,
    text: str,
    client: httpx.AsyncClient | None = None,
    *,
    parse_mode: str | None = None,
    reply_markup: dict | None = None,
) -> bool:
    """Send Telegram Bot message; returns False cleanly when unconfigured (dry-run)."""
    ok, _ = await send_telegram_message_detailed(
        bot_token,
        chat_id,
        text,
        client=client,
        parse_mode=parse_mode,
        reply_markup=reply_markup,
    )
    return ok


async def send_telegram_photo_detailed(
    bot_token: str,
    chat_id: str,
    photo_bytes: bytes,
    caption: str,
    *,
    parse_mode: str = "HTML",
    reply_markup: dict | None = None,
    filename: str = "dealtruth_card.png",
    client: httpx.AsyncClient | None = None,
) -> tuple[bool, str]:
    """Send a PNG visual card with optional HTML caption and inline keyboard buttons."""
    if not bot_token.strip() or not chat_id.strip():
        return False, "Chưa cấu hình TELEGRAM_BOT_TOKEN hoặc TELEGRAM_CHAT_ID."
    if not photo_bytes:
        return False, "Dữ liệu ảnh PNG rỗng."

    clean_chat = chat_id.strip()
    safe_caption = caption
    effective_parse_mode = parse_mode
    if len(safe_caption) > 1020 and effective_parse_mode == "HTML":
        # Prefer dropping trailing lines at newline boundary rather than breaking an HTML tag
        while len(safe_caption) > 1020 and "\n" in safe_caption:
            safe_caption = safe_caption.rsplit("\n", 1)[0]
        if len(safe_caption) > 1020:
            safe_caption = _strip_html_tags(safe_caption)[:1000]
            effective_parse_mode = ""

    def _build_kwargs(plain_fallback: bool) -> dict:
        cap = _strip_html_tags(safe_caption)[:1000] if plain_fallback else safe_caption
        data: dict[str, str] = {"chat_id": clean_chat, "caption": cap}
        if not plain_fallback and effective_parse_mode:
            data["parse_mode"] = effective_parse_mode
        if reply_markup:
            data["reply_markup"] = json.dumps(reply_markup)
        return {
            "data": data,
            "files": {"photo": (filename, photo_bytes, "image/png")},
        }

    return await _post_telegram_with_retry(
        bot_token=bot_token,
        endpoint="sendPhoto",
        timeout=30.0,
        client=client,
        has_parse_mode=bool(effective_parse_mode),
        build_request_kwargs=_build_kwargs,
    )


async def send_telegram_photo(
    bot_token: str,
    chat_id: str,
    photo_bytes: bytes,
    caption: str,
    *,
    parse_mode: str = "HTML",
    reply_markup: dict | None = None,
    filename: str = "dealtruth_card.png",
    client: httpx.AsyncClient | None = None,
) -> bool:
    """Send a PNG visual card; returns True on success and False otherwise."""
    ok, _ = await send_telegram_photo_detailed(
        bot_token,
        chat_id,
        photo_bytes,
        caption,
        parse_mode=parse_mode,
        reply_markup=reply_markup,
        filename=filename,
        client=client,
    )
    return ok


def extract_first_url(text: str) -> str | None:
    """Extract first HTTP/HTTPS URL from a user message."""
    if not text:
        return None
    m = _URL_RE.search(text.strip())
    if not m:
        return None
    return m.group(0).rstrip(".,);!?]>")


def format_affiliate_posts(
    title: str,
    platform: str,
    shop_name: str,
    selling_price_vnd: int | None,
    effective_price_vnd: int | None,
    voucher_discount_vnd: int,
    matched_vouchers: list[dict],
    buy_link: str,
    original_price_vnd: int | None = None,
) -> tuple[str, str]:
    """Generate ready-to-share Telegram & Facebook deal post templates with affiliate link."""
    plat_label = platform.upper()
    tg_lines = [f"[DEAL {plat_label}] {title}"]
    if shop_name and shop_name.upper() != plat_label:
        tg_lines.append(f"- Shop: {shop_name}")

    if effective_price_vnd and selling_price_vnd:
        if voucher_discount_vnd > 0 and effective_price_vnd < selling_price_vnd:
            tg_lines.append(
                f"- Giá còn: {_fmt_vnd(effective_price_vnd)} (đã trừ mã -{_fmt_vnd(voucher_discount_vnd)} từ {_fmt_vnd(selling_price_vnd)})"
            )
        else:
            tg_lines.append(f"- Giá bán: {_fmt_vnd(selling_price_vnd)}")
        if original_price_vnd and original_price_vnd > selling_price_vnd:
            pct = round((1 - selling_price_vnd / original_price_vnd) * 100)
            tg_lines.append(f"- Niêm yết: {_fmt_vnd(original_price_vnd)} (giảm ~{pct}%)")
    else:
        tg_lines.append("- Mở link bên dưới để xem giá flash sale & áp mã trực tiếp tại sàn.")

    code_lines: list[str] = []
    for hint in matched_vouchers[:3]:
        code = str(hint.get("code") or "").strip()
        label = str(hint.get("label") or "").strip()
        if code:
            code_lines.append(f"  + {code}: {label}")
        elif label:
            code_lines.append(f"  + {label}")
    if code_lines:
        tg_lines.append("- Mã giảm giá gợi ý:")
        tg_lines.extend(code_lines)

    tg_lines.append(f"- Mua ngay: {buy_link}")
    tg_post = "\n".join(tg_lines)

    fb_lines = [f"🔥 KÈO SĂN SALE {plat_label}: {title}"]
    if effective_price_vnd and selling_price_vnd:
        if voucher_discount_vnd > 0 and effective_price_vnd < selling_price_vnd:
            fb_lines.append(
                f"💸 Giá sau mã chỉ còn {_fmt_vnd(effective_price_vnd)} (tiết kiệm thêm {_fmt_vnd(voucher_discount_vnd)})"
            )
        else:
            fb_lines.append(f"💸 Giá hiện tại: {_fmt_vnd(selling_price_vnd)}")
    if matched_vouchers:
        codes = [str(h.get("code") or "").strip() for h in matched_vouchers[:3] if h.get("code")]
        if codes:
            fb_lines.append(f"🎟️ Nhập nhanh mã: {' | '.join(codes)}")
    fb_lines.append(f"👉 Link săn hàng + áp mã: {buy_link}")
    fb_post = "\n".join(fb_lines)
    return tg_post, fb_post


def format_voucher_roundup_post(
    vouchers: list,
    genuine_deals: list[dict],
    heading: str = "",
) -> str:
    """Compose a multi-section deal & active voucher roundup post for Telegram/Facebook."""
    header = heading.strip() or "TỔNG HỢP DEAL THẬT & MÃ GIẢM GIÁ SÀN"
    lines = [f"[{header}]"]

    if genuine_deals:
        lines.append("")
        lines.append(f"1. Deal giảm giá thật nổi bật ({len(genuine_deals)}):")
        for d in genuine_deals:
            price_s = _fmt_vnd(int(d.get("effective_price_vnd") or 0))
            delta_s = f" ({d['delta_pct']:.1f}%)" if d.get("delta_pct") is not None else ""
            lines.append(f"- [{str(d.get('platform', '')).upper()}] {d.get('title', '')}")
            lines.append(f"  Giá: {price_s}{delta_s} -> {d.get('buy_link', d.get('url', ''))}")

    if vouchers:
        lines.append("")
        lines.append(f"2. Kho mã đang hiệu lực ({len(vouchers)}):")
        for v in vouchers:
            plat = str(getattr(v, "platform", "") or "").upper()
            code = str(getattr(v, "coupon_code", "") or "").strip()
            min_v = int(getattr(v, "min_spend_vnd", 0) or 0)
            disc_type = getattr(v, "discount_type", "fixed_vnd")
            disc_val = float(getattr(v, "discount_value", 0) or 0)
            if disc_type == "percent":
                cap = getattr(v, "max_discount_vnd", None)
                desc = f"Giảm {disc_val:g}%" + (f" tối đa {_fmt_vnd(cap)}" if cap else "")
            elif disc_type == "coins":
                desc = f"Hoàn {round(disc_val):,} Xu".replace(",", ".")
            else:
                desc = f"Giảm {_fmt_vnd(round(disc_val))}"
            shop = getattr(v, "shop_name", "") or ""
            shop_s = f" [{shop}]" if shop else ""
            code_s = f"Mã `{code}`" if code else "Áp trên link"
            link_s = getattr(v, "aff_link", "") or getattr(v, "link", "")
            min_s = f" đơn từ {_fmt_vnd(min_v)}" if min_v > 0 else ""
            lines.append(f"- [{plat}]{shop_s} {code_s}: {desc}{min_s}")
            if link_s:
                lines.append(f"  Lấy mã: {link_s}")

    return "\n".join(lines)


def _parse_vnd_arg(raw: str, default_vnd: int = 18_990_000) -> int:
    s = (raw or "").strip().lower().replace("đ", "").replace("vnd", "").strip()
    if not s:
        return default_vnd
    m_tr = re.match(r"^(\d+(?:[.,]\d+)?)\s*tr(?:\s*(\d+))?$", s)
    if m_tr:
        base_m = float(m_tr.group(1).replace(",", "."))
        val = round(base_m * 1_000_000)
        tail = m_tr.group(2)
        if tail:
            val += round(int(tail) * (10 ** max(0, 6 - len(tail))))
        return max(100_000, val)
    m_k = re.match(r"^(\d+(?:[.,]\d+)?)\s*k$", s)
    if m_k:
        return max(10_000, round(float(m_k.group(1).replace(",", ".")) * 1_000))
    digits = re.sub(r"[^\d]", "", s)
    if digits:
        parsed = int(digits)
        return parsed if parsed >= 10_000 else default_vnd
    return default_vnd


async def _build_bot_tech_radar_lines(session, settings, limit: int = 5) -> list[dict]:
    from sqlalchemy import select

    from dealtruth.adapters.affiliate import (
        batch_tracked_affiliate_urls,
        build_tracked_click_spec,
        select_best_campaigns_by_platform,
    )
    from dealtruth.db.repository import (
        discover_accesstrade_pub_id,
        load_approved_campaigns,
        load_sku_observations,
    )
    from dealtruth.db.schema import TrackedListing, TrackedSku
    from dealtruth.engine.baseline import split_current_and_history
    from dealtruth.engine.detector import evaluate_sku_deal

    rows = (
        await session.execute(
            select(
                TrackedSku.id.label("sku_id"),
                TrackedListing.platform,
                TrackedListing.title,
                TrackedListing.shop_name,
                TrackedListing.url,
            )
            .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
            .where(
                TrackedSku.watch_active.is_(True),
                TrackedListing.platform.in_(("cellphones", "fptshop", "tgdd", "tiki")),
            )
            .order_by(TrackedSku.id.desc())
            .limit(40)
        )
    ).all()
    pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
    best_camps = select_best_campaigns_by_platform(await load_approved_campaigns(session))

    scored: list[tuple[int, float, dict]] = []
    for r in rows:
        hist = await load_sku_observations(session, r.sku_id)
        if not hist:
            continue
        cur, prior, eval_ts = split_current_and_history(hist)
        res = evaluate_sku_deal(cur, prior, now_ts=eval_ts)
        eff = res.current_breakdown.effective_public_price_vnd
        camp = best_camps.get(r.platform)
        cid = str(getattr(camp, "campaign_id", "") or "")
        approved_prio = 2 if cid else 1
        delta_score = -(res.delta_vs_old_pct or 0.0)
        scored.append(
            (
                approved_prio,
                delta_score,
                {
                    "sku_id": r.sku_id,
                    "platform": r.platform,
                    "title": r.title,
                    "shop_name": r.shop_name or r.platform.upper(),
                    "effective_price_vnd": eff,
                    "delta_pct": res.delta_vs_old_pct,
                    "verdict": res.verdict.value,
                    "url": r.url,
                    "buy_link": r.url,
                },
            )
        )
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    picks = [item[2] for item in scored[:limit]]
    if picks:
        specs = [
            spec
            for idx, d in enumerate(picks)
            if (
                spec := build_tracked_click_spec(
                    key=str(idx),
                    target_url=d["url"],
                    platform=d["platform"],
                    pub_id=pub_id,
                    best_camps=best_camps,
                    source_channel="telegram_bot",
                    medium="telegram_bot",
                    experiment_group="exp_opp04_tech_cpa",
                    title=d["title"],
                    utm_campaign="exp_opp04_tech_cpa",
                    utm_content="exp_opp04_tech_cpa",
                )
            )
            is not None
        ]
        tracked = await batch_tracked_affiliate_urls(
            session,
            specs,
            public_base_url=settings.public_base_url,
            absolute_required=True,
        )
        for idx, d in enumerate(picks):
            d["buy_link"] = tracked.get(str(idx)) or d["url"]
    return picks


_MA_PLATFORMS = ("shopee", "tiki", "lazada", "tiktok_shop", "fptshop", "cellphones", "tgdd")

_START_HELP_TEXT = (
    "DealTruth VN Bot — Kiểm toán giá thực 3 lớp & Radar Công nghệ:\n"
    "• Dán trực tiếp link sản phẩm (Shopee, Tiki, Lazada, TikTok Shop, CellphoneS, FPT, TGDĐ) -> Bot tự tìm mã & trả link đã bọc.\n"
    "• /congnghe -> Top kèo đồ công nghệ chính hãng (CellphoneS/FPT/TGDĐ) đã kiểm toán.\n"
    "• /tragop <giá> (VD: /tragop 18tr9) -> So sánh thanh toán Ví QR vs Thẻ hoàn tiền vs Trả góp 0%.\n"
    "• /tim <tên sản phẩm> -> So sánh giá Tiki + Lazada kèm mã giảm giá.\n"
    "• /ma [shopee|tiki|cellphones] -> Lấy danh sách mã giảm giá mới nhất trong Kho."
)


async def _build_start_watch_reply(target_sku_id: int, session, settings) -> str:
    """Build 3-layer price audit + tracked /go/ buy link reply for `/start watch_<sku_id>`."""
    from sqlalchemy import select

    from dealtruth.adapters.affiliate import (
        batch_tracked_affiliate_urls,
        build_tracked_click_spec,
        select_best_campaigns_by_platform,
    )
    from dealtruth.db.repository import (
        discover_accesstrade_pub_id,
        load_approved_campaigns,
        load_sku_observations,
    )
    from dealtruth.db.schema import SkuDealSnapshot, TrackedListing, TrackedSku
    from dealtruth.engine.baseline import split_current_and_history
    from dealtruth.engine.detector import evaluate_sku_deal

    row = (
        await session.execute(
            select(
                TrackedSku.id.label("sku_id"),
                TrackedSku.sku_name,
                TrackedListing.platform,
                TrackedListing.title,
                TrackedListing.shop_name,
                TrackedListing.url,
            )
            .join(TrackedListing, TrackedListing.id == TrackedSku.listing_id)
            .where(TrackedSku.id == target_sku_id)
            .limit(1)
        )
    ).first()
    if row is None:
        return (
            f"Không tìm thấy sản phẩm #{target_sku_id} trong Sổ Kiểm Toán (có thể đã ngừng theo dõi).\n\n"
            + _START_HELP_TEXT
        )

    pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
    best_camps = select_best_campaigns_by_platform(await load_approved_campaigns(session))
    spec = build_tracked_click_spec(
        key="watch",
        target_url=row.url,
        platform=row.platform,
        pub_id=pub_id,
        best_camps=best_camps,
        source_channel="telegram_bot",
        medium="telegram_bot",
        experiment_group="exp_web_to_tg_watch",
        title=row.title,
        utm_campaign="exp_web_to_tg_watch",
        utm_content="exp_web_to_tg_watch",
    )
    tracked = (
        await batch_tracked_affiliate_urls(
            session,
            [spec],
            public_base_url=settings.public_base_url,
            absolute_required=True,
        )
        if spec is not None
        else {}
    )
    buy_link = tracked.get("watch") or row.url

    orig_p: int | None = None
    sell_p: int | None = None
    eff_p: int | None = None
    old_normal: int | None = None
    min_90d: int | None = None
    delta_pct: float | None = None

    hist = await load_sku_observations(session, row.sku_id)
    if hist:
        cur, prior, eval_ts = split_current_and_history(hist)
        res = evaluate_sku_deal(cur, prior, now_ts=eval_ts)
        bd = res.current_breakdown
        orig_p = bd.original_price_vnd
        sell_p = bd.selling_price_vnd
        eff_p = bd.effective_public_price_vnd
        old_normal = res.baseline.old_normal_price_vnd if res.baseline else None
        min_90d = res.baseline.min_90d_price_vnd if res.baseline else None
        delta_pct = res.delta_vs_old_pct
    else:
        snap = (
            await session.execute(
                select(
                    SkuDealSnapshot.original_price_vnd,
                    SkuDealSnapshot.selling_price_vnd,
                    SkuDealSnapshot.effective_public_price_vnd,
                    SkuDealSnapshot.old_normal_price_vnd,
                    SkuDealSnapshot.min_90d_price_vnd,
                    SkuDealSnapshot.delta_vs_old_pct,
                ).where(SkuDealSnapshot.sku_id == row.sku_id)
            )
        ).first()
        if snap is not None:
            orig_p = snap.original_price_vnd
            sell_p = snap.selling_price_vnd
            eff_p = snap.effective_public_price_vnd
            old_normal = snap.old_normal_price_vnd
            min_90d = snap.min_90d_price_vnd
            delta_pct = snap.delta_vs_old_pct

    plat_up = row.platform.upper()
    shop_label = row.shop_name or plat_up
    sku_suffix = f" ({row.sku_name})" if row.sku_name and row.sku_name.lower() != "mặc định" else ""
    lines = [
        f"[KIỂM TOÁN 3 LỚP] {row.title}{sku_suffix}",
        f"- Nơi bán: {shop_label} ({plat_up})",
    ]
    if eff_p is not None and sell_p is not None and orig_p is not None:
        lines.append(f"- Lớp 1 — Giá niêm yết: {_fmt_vnd(orig_p)}")
        lines.append(f"- Lớp 2 — Giá bán tại shop: {_fmt_vnd(sell_p)}")
        lines.append(f"- Lớp 3 — Giá thực sau mã công khai: {_fmt_vnd(eff_p)}")
        if old_normal is not None:
            delta_s = f" ({delta_pct:+.1f}%)" if delta_pct is not None else ""
            lines.append(f"- Giá cũ 90 ngày: {_fmt_vnd(old_normal)}{delta_s}")
        if min_90d is not None:
            lines.append(f"- Đáy 90 ngày: {_fmt_vnd(min_90d)}")
    else:
        lines.append("- Dữ liệu biến động giá đang được thu thập tự động.")
    lines.append(f"- Link mua đã kiểm toán: {buy_link}")
    lines.append("Tham gia kênh @affconsole để nhận báo động khi giá rớt đáy thực.")
    return "\n".join(lines)


def _parse_ma_platform_filter(clean: str) -> str | None:
    arg = clean[3:].strip().lower()
    return arg if arg in _MA_PLATFORMS else None


def _unapproved_ma_notice(plat_filter: str) -> str:
    return (
        f"Sàn {plat_filter.upper()} hiện chưa mở chương trình đối tác chính thức trên hệ thống. "
        "Dùng /congnghe để xem kèo công nghệ chính hãng đang kiểm toán."
    )


async def handle_telegram_bot_text(text: str, session, settings) -> str:
    """Process incoming Telegram message (/start, /ma, /tim, /congnghe, /tragop, or pasted marketplace URL)."""
    from dealtruth.adapters.accesstrade import match_vouchers_for_product
    from dealtruth.adapters.affiliate import (
        batch_tracked_affiliate_urls,
        build_tracked_click_spec,
        convert_product_link_core,
        resolve_tracked_buy_link,
        select_best_campaigns_by_platform,
    )
    from dealtruth.adapters.discovery import (
        infer_category_from_query,
        search_lazada_catalog,
        search_tiki_catalog,
    )
    from dealtruth.db.repository import (
        discover_accesstrade_pub_id,
        load_active_vouchers_for_platforms,
        load_approved_campaigns,
        query_voucher_offers,
        resolve_approved_voucher_platforms,
    )
    from dealtruth.opp04_05 import compute_opp05_checkout_optimization, ensure_approved_opp05_offers

    clean = (text or "").strip()
    low = clean.lower()

    watch_match = re.match(r"^/start(?:@[a-z0-9_]+)?\s+watch_(\d+)$", low)
    if watch_match:
        return await _build_start_watch_reply(int(watch_match.group(1)), session, settings)

    if low in ("/start", "/help") or low.startswith("/start ") or low.startswith("/help "):
        return _START_HELP_TEXT

    if low == "/congnghe" or low.startswith("/congnghe "):
        picks = await _build_bot_tech_radar_lines(session, settings, limit=5)
        if not picks:
            return "Hiện chưa có SKU công nghệ nào trong Sổ Kiểm Toán."
        lines = ["[RADAR KÈO CÔNG NGHỆ CHÍNH HÃNG — KIỂM TOÁN 3 LỚP]"]
        for d in picks:
            delta_s = f" ({d['delta_pct']:+.1f}% vs giá thường ngày)" if d["delta_pct"] is not None else ""
            lines.append(
                f"• [{d['platform'].upper()}] {d['title']}\n  Giá thực: {_fmt_vnd(d['effective_price_vnd'])}{delta_s}\n  {d['buy_link']}"
            )
        return "\n".join(lines)

    if low == "/tragop" or low.startswith("/tragop "):
        price_arg = clean[7:].strip()
        price_vnd = _parse_vnd_arg(price_arg, default_vnd=18_990_000)
        calc = compute_opp05_checkout_optimization(item_price_vnd=price_vnd)
        offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
        base = settings.public_base_url.strip().rstrip("/")
        lines = [f"[SO SÁNH THANH TOÁN CHO ĐƠN {_fmt_vnd(price_vnd)}]"]
        for opt in calc["options"]:
            star = " (TỐI ƯU NHẤT)" if opt["id"] == calc["recommended_option_id"] else ""
            lines.append(f"• {opt['label_vi']}{star}: {_fmt_vnd(opt['net_outlay_vnd'])}\n  {opt['note_vi']}")
        if offers:
            lines.append("\nƯu đãi Ví & Ngân hàng số chính thức:")
            for off in offers[:2]:
                href = f"{base}{off['tracked_go_path']}" if base.startswith(("http://", "https://")) else off["affiliate_url"]
                lines.append(f"• {off['title_vi']} -> {href}")
        return "\n".join(lines)

    if low == "/ma" or low.startswith("/ma "):
        plat_filter = _parse_ma_platform_filter(clean)
        approved_plats = await resolve_approved_voucher_platforms(session, settings)
        if plat_filter is not None and plat_filter not in approved_plats:
            return _unapproved_ma_notice(plat_filter)
        vouchers = await query_voucher_offers(
            session, platform=plat_filter, limit=6, allowed_platforms=approved_plats
        )
        if not vouchers:
            return "Hiện chưa có mã nào phù hợp trong Kho Voucher."
        return format_voucher_roundup_post(vouchers, [], heading=f"MÃ HOT {(plat_filter or 'TỔNG HỢP').upper()}")

    if low.startswith("/tim "):
        query = clean[5:].strip()
        if len(query) < 2:
            return "Vui lòng nhập từ khóa dài hơn 2 ký tự. VD: /tim loa jbl"
        cat = infer_category_from_query(query)
        tiki_res, laz_res = await asyncio.gather(
            search_tiki_catalog(query, limit=3, category=cat, enrich_top=1),
            search_lazada_catalog(query, limit=3, category=cat),
            return_exceptions=True,
        )
        items = []
        if isinstance(tiki_res, list):
            items.extend(tiki_res)
        if isinstance(laz_res, list):
            items.extend(laz_res)
        if not items:
            return f"Không tìm thấy sản phẩm nào cho '{query}'."

        approved_plats = await resolve_approved_voucher_platforms(session, settings)
        vouchers = await load_active_vouchers_for_platforms(
            session, ["tiki", "lazada"], allowed_platforms=approved_plats
        )
        pub_id = await discover_accesstrade_pub_id(session, settings.accesstrade_pub_id)
        best_camps = select_best_campaigns_by_platform(await load_approved_campaigns(session))

        candidates: list[tuple[int, dict]] = []
        for it in items:
            hints, best_disc = match_vouchers_for_product(
                it.platform.value, it.shop_name, it.selling_price_vnd, cat, vouchers
            )
            eff = max(0, it.selling_price_vnd - best_disc)
            top_code = str(hints[0]["code"]) if hints and best_disc > 0 else ""
            code_note = f" | Mã {top_code} (-{_fmt_vnd(best_disc)})" if top_code else ""
            candidates.append(
                (
                    eff,
                    {
                        "platform": it.platform.value,
                        "title": it.title,
                        "url": it.url,
                        "eff": eff,
                        "code_note": code_note,
                        "voucher_code": top_code,
                    },
                )
            )
        candidates.sort(key=lambda x: x[0])
        top_entries = [entry for _, entry in candidates[:4]]
        tim_specs = [
            spec
            for idx, entry in enumerate(top_entries)
            if (
                spec := build_tracked_click_spec(
                    key=str(idx),
                    target_url=entry["url"],
                    platform=entry["platform"],
                    pub_id=pub_id,
                    best_camps=best_camps,
                    source_channel="telegram_bot",
                    medium="telegram_bot",
                    experiment_group="exp_bot_tim",
                    title=entry["title"],
                    utm_campaign="exp_bot_tim",
                    utm_content="exp_bot_tim",
                    voucher_code=entry["voucher_code"],
                )
            )
            is not None
        ]
        tracked = await batch_tracked_affiliate_urls(
            session,
            tim_specs,
            public_base_url=settings.public_base_url,
            absolute_required=True,
        )
        lines = [
            f"- [{entry['platform'].upper()}] {entry['title']}\n"
            f"  Còn: {_fmt_vnd(entry['eff'])}{entry['code_note']}\n"
            f"  {tracked.get(str(idx)) or entry['url']}"
            for idx, entry in enumerate(top_entries)
        ]
        return f"Top giá tốt cho '{query}':\n" + "\n".join(lines)

    found_url = extract_first_url(clean)
    if found_url:
        try:
            approved_plats = await resolve_approved_voucher_platforms(session, settings)
            conv = await convert_product_link_core(
                session,
                settings,
                url=found_url,
                source_channel="telegram_bot",
                experiment_group="exp_bot_direct",
                create_short_link=True,
                allowed_voucher_platforms=approved_plats,
            )
            await session.commit()
        except ValueError as exc:
            return f"Không xử lý được link: {exc}"

        buy_link = resolve_tracked_buy_link(
            settings.public_base_url,
            tracked_go_path=conv["tracked_go_path"],
            short_link=conv["short_link"],
            affiliate_url=conv["affiliate_url"],
        )
        tg_post, _ = format_affiliate_posts(
            title=conv["title"],
            platform=conv["platform"],
            shop_name=conv["shop_name"],
            selling_price_vnd=conv["selling_price_vnd"],
            effective_price_vnd=conv["effective_price_vnd"],
            voucher_discount_vnd=conv["voucher_discount_vnd"],
            matched_vouchers=conv["matched_vouchers"],
            buy_link=buy_link,
            original_price_vnd=conv["original_price_vnd"],
        )
        if conv["warning_vi"]:
            tg_post += f"\n\n[Lưu ý] {conv['warning_vi']}"
        return tg_post

    return "Dán link sản phẩm (Shopee/Tiki/Lazada/TikTok/CellphoneS/FPT) hoặc dùng lệnh /tim <tên> hay /ma."


async def poll_telegram_updates_once(
    bot_token: str,
    offset: int | None,
    session_factory,
    settings,
    client: httpx.AsyncClient | None = None,
) -> int | None:
    """Long-poll Telegram Bot getUpdates once and reply to incoming messages."""
    clean_token = bot_token.strip()
    if not clean_token:
        return offset

    params: dict[str, int] = {"timeout": 20}
    if offset is not None:
        params["offset"] = offset

    owns_client = client is None
    http = client or _make_telegram_client(30.0)
    next_offset = offset
    try:
        resp = await http.get(f"https://api.telegram.org/bot{clean_token}/getUpdates", params=params)
        if resp.status_code != 200:
            return next_offset
        payload = resp.json()
        updates = payload.get("result") if isinstance(payload, dict) else []
        if not isinstance(updates, list):
            return next_offset

        for upd in updates:
            if not isinstance(upd, dict):
                continue
            uid = upd.get("update_id")
            if isinstance(uid, int):
                next_offset = uid + 1
            msg = upd.get("message") or upd.get("edited_message")
            if not isinstance(msg, dict):
                continue
            text = msg.get("text")
            chat = msg.get("chat") or {}
            chat_id = chat.get("id")
            if not text or chat_id is None:
                continue
            try:
                async with session_factory() as session:
                    reply_text, photo_bytes, parse_mode, reply_markup = await handle_telegram_bot_rich(
                        str(text), session, settings
                    )
                if photo_bytes:
                    sent = await send_telegram_photo(
                        clean_token,
                        str(chat_id),
                        photo_bytes,
                        reply_text,
                        parse_mode=parse_mode or "HTML",
                        reply_markup=reply_markup,
                        client=http,
                    )
                    if not sent:
                        await send_telegram_message(clean_token, str(chat_id), reply_text, client=http, parse_mode=parse_mode)
                else:
                    await send_telegram_message(clean_token, str(chat_id), reply_text, client=http, parse_mode=parse_mode, reply_markup=reply_markup)
            except Exception:  # noqa: BLE001
                logger.exception("Error handling Telegram update_id=%s", uid)
    except Exception:  # noqa: BLE001
        logger.exception("Telegram getUpdates poll failed")
    finally:
        if owns_client:
            await http.aclose()
    return next_offset


_PLAT_EMOJI: dict[str, str] = {
    "shopee": "🟠",
    "tiki": "🔵",
    "lazada": "🟣",
    "tiktok_shop": "⚫",
    "cellphones": "🔴",
    "fptshop": "🔴",
    "tgdd": "🟡",
}


def _short_compact_money(amount: int) -> str:
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:g}tr".replace(".", ",")
    if amount >= 1_000:
        return f"{amount / 1_000:g}k".replace(".", ",")
    return _fmt_vnd(amount)


def _format_voucher_short_desc(v) -> tuple[str, str]:
    dtype = str(getattr(v, "discount_type", "fixed_vnd") or "fixed_vnd")
    val = float(getattr(v, "discount_value", 0) or 0)
    cap = getattr(v, "max_discount_vnd", None)
    min_sp = int(getattr(v, "min_spend_vnd", 0) or 0)
    if dtype == "percent":
        disc = f"Giảm {val:g}%" + (f" (max {_short_compact_money(int(cap))})" if cap else "")
        btn_val = f"-{val:g}%"
    elif dtype == "coins":
        disc = f"Hoàn {_short_compact_money(round(val))} Xu"
        btn_val = f"+{_short_compact_money(round(val))}Xu"
    else:
        disc = f"Giảm {_fmt_vnd(round(val))}"
        btn_val = f"-{_short_compact_money(round(val))}"
    if min_sp > 0:
        disc = f"{disc} đơn từ {_short_compact_money(min_sp)}"
    return disc, btn_val


def format_voucher_roundup_html(
    vouchers: list,
    genuine_deals: list[dict],
    heading: str = "",
    fallback_links: dict[str, str] | None = None,
) -> tuple[str, list[list[dict]]]:
    """Compose Telegram HTML caption (<= 960 chars, click-to-copy <code>) & 2-col inline buttons."""
    header = html.escape(heading.strip() or "MÃ GIẢM GIÁ SÀN CHỌN LỌC HÔM NAY")
    blocks: list[str] = [f"🔥 <b>{header}</b>"]
    buttons_flat: list[dict] = []

    if genuine_deals:
        deal_lines = ["", "⚡ <b>Deal giảm thật:</b>"]
        for d in genuine_deals[:2]:
            plat = str(d.get("platform", "") or "").upper()
            title = html.escape(str(d.get("title", "") or "")[:55])
            price = _fmt_vnd(int(d.get("effective_price_vnd") or 0))
            link = str(d.get("buy_link") or d.get("url") or "").strip()
            if link.startswith(("http://", "https://")):
                deal_lines.append(f"• [{plat}] {title} — <b>{price}</b> (<a href=\"{html.escape(link, quote=True)}\">Mua ngay</a>)")
                buttons_flat.append({"text": f"⚡ Deal {plat} {price}", "url": link})
            else:
                deal_lines.append(f"• [{plat}] {title} — <b>{price}</b>")
        blocks.extend(deal_lines)

    if vouchers:
        blocks.append("")
        blocks.append(f"🎟️ <b>Top {min(len(vouchers), 6)} mã đa dạng shop</b> (<i>chạm mã để copy</i>):")
        for v in vouchers[:6]:
            plat = str(getattr(v, "platform", "shopee") or "shopee").lower()
            emoji = _PLAT_EMOJI.get(plat, "🏷️")
            raw_shop = str(getattr(v, "shop_name", "") or "").strip()
            shop_short = html.escape(raw_shop[:24] if raw_shop else f"Sàn {plat.upper()}")
            code = str(getattr(v, "coupon_code", "") or "").strip()
            disc_desc, btn_val = _format_voucher_short_desc(v)
            link = str(getattr(v, "aff_link", "") or getattr(v, "link", "") or "").strip()
            if not link and fallback_links:
                link = str(fallback_links.get(plat) or "").strip()

            if code:
                safe_code = html.escape(code)
                line = f"{emoji} <b>{shop_short}</b>: {html.escape(disc_desc)} — <code>{safe_code}</code>"
            else:
                line = f"{emoji} <b>{shop_short}</b>: {html.escape(disc_desc)}"

            footer = "👇 <i>Bấm nút bên dưới để mở trang áp mã nhanh!</i>"
            candidate = "\n".join([*blocks, line, "", footer])
            if len(candidate) > 950:
                break
            blocks.append(line)
            if link.startswith(("http://", "https://")):
                btn_lbl = f"{emoji} {code} ({btn_val})" if code else f"{emoji} {plat.upper()} {btn_val}"
                buttons_flat.append({"text": btn_lbl[:36], "url": link})

        if buttons_flat:
            blocks.append("")
            blocks.append("👇 <i>Bấm nút bên dưới để mở trang áp mã nhanh!</i>")

    rows: list[list[dict]] = [buttons_flat[i : i + 2] for i in range(0, min(len(buttons_flat), 6), 2)]
    return "\n".join(blocks), rows


def format_deal_card_html(
    *,
    title: str,
    platform: str,
    shop_name: str,
    selling_price_vnd: int | None,
    effective_price_vnd: int | None,
    voucher_discount_vnd: int,
    matched_vouchers: list[dict],
    buy_link: str,
    original_price_vnd: int | None = None,
) -> tuple[str, list[list[dict]]]:
    """Compose Telegram HTML caption & inline CTA buttons for a single Deal card photo."""
    plat = platform.lower()
    emoji = _PLAT_EMOJI.get(plat, "🏷️")
    plat_up = html.escape(platform.upper())
    safe_title = html.escape((title or "")[:120])
    safe_shop = html.escape((shop_name or plat_up)[:40])

    lines: list[str] = [f"{emoji} <b>[{plat_up}] {safe_title}</b>"]
    if shop_name and shop_name.upper() != platform.upper():
        lines.append(f"🏪 <i>{safe_shop}</i>")

    final_p = effective_price_vnd or selling_price_vnd
    if final_p and selling_price_vnd:
        if voucher_discount_vnd > 0 and final_p < selling_price_vnd:
            lines.append(
                f"💸 <s>{_fmt_vnd(selling_price_vnd)}</s> ➔ <b>{_fmt_vnd(final_p)}</b> (tiết kiệm <b>{_fmt_vnd(voucher_discount_vnd)}</b>)"
            )
        elif original_price_vnd and original_price_vnd > selling_price_vnd:
            pct = round((1 - selling_price_vnd / original_price_vnd) * 100)
            lines.append(f"💸 <s>{_fmt_vnd(original_price_vnd)}</s> ➔ <b>{_fmt_vnd(selling_price_vnd)}</b> (-{pct}%)")
        else:
            lines.append(f"💸 Giá bán: <b>{_fmt_vnd(selling_price_vnd)}</b>")
    else:
        lines.append("💸 Mở nút <b>MUA NGAY</b> bên dưới để xem giá ưu đãi & áp mã tại sàn.")

    code_lines: list[str] = []
    voucher_btn: dict | None = None
    for mv in matched_vouchers[:3]:
        code = str(mv.get("code") or "").strip()
        lbl = html.escape(str(mv.get("label") or "")[:65])
        if code:
            code_lines.append(f"• <code>{html.escape(code)}</code> — {lbl}")
            if voucher_btn is None:
                aff = str(mv.get("aff_link") or "").strip()
                if aff.startswith(("http://", "https://")) and aff != buy_link:
                    voucher_btn = {"text": f"🎟️ Lưu mã {code[:14]}", "url": aff}
        elif lbl:
            code_lines.append(f"• {lbl}")

    if code_lines:
        lines.append("")
        lines.append("🎟️ <b>Mã gợi ý</b> (<i>chạm mã để copy</i>):")
        for cl in code_lines:
            if len("\n".join([*lines, cl])) <= 930:
                lines.append(cl)

    buttons: list[list[dict]] = []
    if buy_link.startswith(("http://", "https://")):
        row: list[dict] = [{"text": "🛒 MUA NGAY & ÁP MÃ", "url": buy_link}]
        if voucher_btn:
            row.append(voucher_btn)
        buttons.append(row)

    return "\n".join(lines), buttons


async def handle_telegram_bot_rich(
    text: str, session, settings
) -> tuple[str, bytes | None, str | None, dict | None]:
    """Process Bot command/URL and return rich photo card + HTML caption + inline keyboard when possible."""
    from dealtruth.adapters.affiliate import convert_product_link_core, resolve_tracked_buy_link
    from dealtruth.db.repository import (
        resolve_approved_voucher_platforms,
        select_diverse_vouchers_for_roundup,
    )
    from dealtruth.notifier.card_renderer import (
        fetch_product_image_bytes,
        render_deal_card,
        render_voucher_roundup_card,
    )

    clean = (text or "").strip()
    low = clean.lower()

    if low == "/congnghe" or low.startswith("/congnghe "):
        picks = await _build_bot_tech_radar_lines(session, settings, limit=5)
        if not picks:
            return "Hiện chưa có SKU công nghệ nào trong Sổ Kiểm Toán.", None, None, None
        lines = ["⚡ <b>RADAR KÈO CÔNG NGHỆ CHÍNH HÃNG (KIỂM TOÁN 3 LỚP)</b>"]
        btn_rows: list[list[dict]] = []
        for d in picks:
            plat_up = html.escape(d["platform"].upper())
            safe_t = html.escape(d["title"][:68])
            delta_s = f" (<i>{d['delta_pct']:+.1f}% vs thường ngày</i>)" if d["delta_pct"] is not None else ""
            lines.append(f"• <b>[{plat_up}]</b> {safe_t} — <b>{_fmt_vnd(d['effective_price_vnd'])}</b>{delta_s}")
            if str(d["buy_link"]).startswith(("http://", "https://")) and len(btn_rows) < 4:
                btn_rows.append(
                    [{"text": f"🛒 [{d['platform'].upper()}] {_fmt_vnd(d['effective_price_vnd'])} — {d['title'][:26]}", "url": d["buy_link"]}]
                )
        return "\n".join(lines), None, "HTML", ({"inline_keyboard": btn_rows} if btn_rows else None)

    if low == "/tragop" or low.startswith("/tragop "):
        from dealtruth.opp04_05 import compute_opp05_checkout_optimization, ensure_approved_opp05_offers

        price_vnd = _parse_vnd_arg(clean[7:].strip(), default_vnd=18_990_000)
        calc = compute_opp05_checkout_optimization(item_price_vnd=price_vnd)
        offers = await ensure_approved_opp05_offers(session, settings.accesstrade_pub_id)
        base = settings.public_base_url.strip().rstrip("/")
        lines = [f"💳 <b>TỐI ƯU THANH TOÁN ĐƠN {_fmt_vnd(price_vnd)}</b>"]
        for opt in calc["options"]:
            badge = " ✅ <i>Tối ưu nhất</i>" if opt["id"] == calc["recommended_option_id"] else ""
            lines.append(
                f"• <b>{html.escape(opt['label_vi'])}</b>: <code>{_fmt_vnd(opt['net_outlay_vnd'])}</code>{badge}\n"
                f"  <i>{html.escape(opt['note_vi'])}</i>"
            )
        btn_rows = []
        for off in offers[:2]:
            href = f"{base}{off['tracked_go_path']}" if base.startswith(("http://", "https://")) else off["affiliate_url"]
            if str(href).startswith(("http://", "https://")):
                btn_rows.append([{"text": f"🎁 {off['title_vi'][:38]}", "url": href}])
        if base.startswith(("http://", "https://")):
            btn_rows.append([{"text": "🧮 Mở Máy Tính 3 Lớp & Trả Góp Web", "url": f"{base}/cong-cu?sell={price_vnd}"}])
        return "\n".join(lines), None, "HTML", ({"inline_keyboard": btn_rows} if btn_rows else None)

    if low == "/ma" or low.startswith("/ma "):
        plat_filter = _parse_ma_platform_filter(clean)
        approved_plats = await resolve_approved_voucher_platforms(session, settings)
        if plat_filter is not None and plat_filter not in approved_plats:
            return _unapproved_ma_notice(plat_filter), None, None, None
        vouchers = await select_diverse_vouchers_for_roundup(
            session,
            platform=plat_filter,
            limit=6,
            max_per_shop=1,
            allowed_platforms=approved_plats,
        )
        if not vouchers:
            return "Hiện chưa có mã nào phù hợp trong Kho Voucher.", None, None, None
        head = f"TOP MÃ {(plat_filter or 'ĐA SÀN').upper()} CHỌN LỌC"
        png = render_voucher_roundup_card(vouchers, heading=head, platform=plat_filter or "ALL")
        caption, buttons = format_voucher_roundup_html(vouchers, [], heading=head)
        return caption, png, "HTML", ({"inline_keyboard": buttons} if buttons else None)

    found_url = extract_first_url(clean)
    if found_url:
        try:
            approved_plats = await resolve_approved_voucher_platforms(session, settings)
            conv = await convert_product_link_core(
                session,
                settings,
                url=found_url,
                source_channel="telegram_bot",
                experiment_group="exp_bot_direct",
                create_short_link=True,
                allowed_voucher_platforms=approved_plats,
            )
            await session.commit()
        except ValueError as exc:
            return f"Không xử lý được link: {exc}", None, None, None

        buy_link = resolve_tracked_buy_link(
            settings.public_base_url,
            tracked_go_path=conv["tracked_go_path"],
            short_link=conv["short_link"],
            affiliate_url=conv["affiliate_url"],
        )
        thumb_bytes = await fetch_product_image_bytes(conv.get("thumbnail_url") or "")
        top_mv = conv["matched_vouchers"][0] if conv["matched_vouchers"] else {}
        png = render_deal_card(
            title=conv["title"],
            platform=conv["platform"],
            shop_name=conv["shop_name"],
            selling_price_vnd=conv["selling_price_vnd"],
            effective_price_vnd=conv["effective_price_vnd"],
            original_price_vnd=conv["original_price_vnd"],
            voucher_discount_vnd=conv["voucher_discount_vnd"],
            top_voucher_code=str(top_mv.get("code") or ""),
            top_voucher_label=str(top_mv.get("label") or ""),
            product_image_bytes=thumb_bytes,
        )
        caption, buttons = format_deal_card_html(
            title=conv["title"],
            platform=conv["platform"],
            shop_name=conv["shop_name"],
            selling_price_vnd=conv["selling_price_vnd"],
            effective_price_vnd=conv["effective_price_vnd"],
            voucher_discount_vnd=conv["voucher_discount_vnd"],
            matched_vouchers=conv["matched_vouchers"],
            buy_link=buy_link,
            original_price_vnd=conv["original_price_vnd"],
        )
        return caption, png, "HTML", ({"inline_keyboard": buttons} if buttons else None)

    plain_reply = await handle_telegram_bot_text(clean, session, settings)
    return plain_reply, None, None, None
