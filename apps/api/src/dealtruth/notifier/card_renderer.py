"""Pillow-based visual card renderer for Telegram Deals & Coupon Roundups."""

import base64
import ipaddress
import logging
import re
from datetime import datetime
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger("dealtruth.cards")
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

_ALLOWED_IMAGE_HOSTS: frozenset[str] = frozenset(
    {
        "tikicdn.com",
        "salt.tikicdn.com",
        "cellphones.com.vn",
        "cdn2.cellphones.com.vn",
        "fptshop.com.vn",
        "cdn2.fptshop.com.vn",
        "tgdd.vn",
        "cdn.tgdd.vn",
        "thegioididong.com",
        "lazcdn.com",
        "slatic.net",
        "susercontent.com",
        "cf.shopee.vn",
        "down-vn.img.susercontent.com",
        "shopee.vn",
    }
)

_PLATFORM_THEME: dict[str, tuple[str, str]] = {
    "shopee": ("SHOPEE", "#EE4D2D"),
    "tiki": ("TIKI", "#0A68FF"),
    "lazada": ("LAZADA", "#F57224"),
    "tiktok_shop": ("TIKTOK SHOP", "#E11D48"),
    "cellphones": ("CELLPHONES", "#D70018"),
    "fptshop": ("FPT SHOP", "#CB1C22"),
    "tgdd": ("TGDĐ", "#D97706"),
    "all": ("TỔNG HỢP SÀN", "#EE4D2D"),
}


def _hex(value: str) -> tuple[int, int, int]:
    h = value.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _load_font(size: int, *, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if mono:
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/freefont/FreeMonoBold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        )
    elif bold:
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        )
    else:
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _fmt_vnd_short(amount: int) -> str:
    return f"{amount:,.0f}₫".replace(",", ".")


def _fmt_compact_k(amount: int) -> str:
    if amount >= 1_000_000:
        m = amount / 1_000_000
        return f"{m:g}TR".replace(".", ",")
    if amount >= 1_000:
        k = amount / 1_000
        return f"{k:g}K".replace(".", ",")
    return f"{amount}₫"


def _truncate_text(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont | ImageFont.FreeTypeFont, max_w: int
) -> str:
    clean = " ".join((text or "").split())
    if not clean:
        return ""
    if draw.textlength(clean, font=font) <= max_w:
        return clean
    ell = "…"
    lo, hi = 0, len(clean)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(clean[:mid].rstrip() + ell, font=font) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return (clean[:lo].rstrip() + ell) if lo > 0 else ell


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    max_w: int,
    max_lines: int = 3,
) -> list[str]:
    words = " ".join((text or "").split()).split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        if not word:
            continue
        trial = f"{cur} {word}".strip() if cur else word
        if draw.textlength(trial, font=font) <= max_w:
            cur = trial
            continue
        if cur:
            lines.append(cur)
            cur = word
        else:
            lines.append(_truncate_text(draw, word, font, max_w))
            cur = ""
        if len(lines) >= max_lines:
            if cur:
                lines[-1] = _truncate_text(draw, f"{lines[-1]} {cur}", font, max_w)
                cur = ""
            break
    if cur and len(lines) < max_lines:
        lines.append(_truncate_text(draw, cur, font, max_w))
    return lines[:max_lines]


def _draw_dashed_vline(
    draw: ImageDraw.ImageDraw, x: int, y0: int, y1: int, fill: tuple[int, int, int], dash: int = 5, gap: int = 5
) -> None:
    y = y0
    while y < y1:
        draw.line([(x, y), (x, min(y + dash, y1))], fill=fill, width=2)
        y += dash + gap


def _draw_dashed_rect(
    draw: ImageDraw.ImageDraw,
    box: tuple[int, int, int, int],
    outline: tuple[int, int, int],
    fill: tuple[int, int, int] | None = None,
    radius: int = 8,
) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=2)


def is_allowed_image_host(url: str) -> bool:
    parsed = urlparse((url or "").strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return any(host == a or host.endswith(f".{a}") for a in _ALLOWED_IMAGE_HOSTS)


async def fetch_product_image_bytes(
    url: str, client: httpx.AsyncClient | None = None
) -> bytes | None:
    """Safely download HTTPS product thumbnail from trusted CDN hosts."""
    if not is_allowed_image_host(url):
        return None
    owns_client = client is None
    http = client or httpx.AsyncClient(
        timeout=6.0,
        follow_redirects=True,
        headers={"User-Agent": "Mozilla/5.0 DealTruthVN/1.0"},
    )
    try:
        resp = await http.get(url.strip())
        if resp.status_code != 200:
            return None
        final_url = str(resp.url)
        if not is_allowed_image_host(final_url):
            return None
        content = resp.content
        if not content or len(content) > 3_000_000:
            return None
        ctype = (resp.headers.get("content-type") or "").lower()
        if ctype and not ctype.startswith("image/"):
            return None
        return content
    except Exception:  # noqa: BLE001
        return None
    finally:
        if owns_client:
            await http.aclose()


def png_bytes_to_data_url(png_bytes: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(png_bytes).decode('ascii')}"


def _describe_voucher_hero(v) -> tuple[str, str]:
    dtype = str(getattr(v, "discount_type", "fixed_vnd") or "fixed_vnd")
    val = float(getattr(v, "discount_value", 0) or 0)
    max_d = getattr(v, "max_discount_vnd", None)
    min_sp = int(getattr(v, "min_spend_vnd", 0) or 0)

    if dtype == "percent":
        hero = f"-{val:g}%"
        cond = f"Tối đa {_fmt_compact_k(int(max_d))}" if max_d else "Ưu đãi theo %"
    elif dtype == "coins":
        hero = f"+{_fmt_compact_k(round(val))} XU"
        cond = "Hoàn Xu vào ví"
    else:
        hero = f"-{_fmt_compact_k(round(val))}"
        cond = f"Đơn từ {_fmt_compact_k(min_sp)}" if min_sp > 0 else "Áp mọi đơn hàng"

    if dtype in ("percent", "coins") and min_sp > 0:
        cond = f"{cond} • Từ {_fmt_compact_k(min_sp)}"
    return hero, cond


def render_voucher_roundup_card(
    vouchers: list,
    *,
    heading: str = "",
    platform: str = "ALL",
    deals_count: int = 0,
) -> bytes:
    """Render a 1200x675 crisp multi-ticket coupon banner as PNG bytes."""
    w, h = 1200, 675
    bg = _hex("#121520")
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    plat_key = (platform or "ALL").lower()
    plat_title, accent_hex = _PLATFORM_THEME.get(plat_key, _PLATFORM_THEME["all"])
    accent = _hex(accent_hex)
    gold = _hex("#F59E0B")

    # Top accent bar
    draw.rectangle([0, 0, w, 7], fill=accent)

    f_kicker = _load_font(15, bold=True)
    f_head = _load_font(30, bold=True)
    f_pill = _load_font(14, bold=True)
    f_tag = _load_font(12, bold=True)
    f_hero_lg = _load_font(33, bold=True)
    f_hero_sm = _load_font(26, bold=True)
    f_shop = _load_font(17, bold=True)
    f_desc = _load_font(14, bold=False)
    f_cond = _load_font(13, bold=False)
    f_code = _load_font(15, bold=True, mono=True)
    f_foot = _load_font(14, bold=False)

    kicker = f"DEALTRUTH VN  •  KHO MÃ {plat_title}"
    if deals_count > 0:
        kicker += f"  •  +{deals_count} DEAL THẬT"
    draw.text((42, 24), kicker, font=f_kicker, fill=gold)

    main_heading = heading.strip() or (
        f"MÃ GIẢM GIÁ {plat_title} CHỌN LỌC HÔM NAY" if plat_key != "all" else "MÃ GIẢM GIÁ SÀN ĐA DẠNG SHOP HÔM NAY"
    )
    draw.text((42, 49), _truncate_text(draw, main_heading, f_head, 840), font=f_head, fill=_hex("#FFFFFF"))

    ts_label = datetime.now(VN_TZ).strftime("CẬP NHẬT %d/%m • %H:%M")
    pill_w = max(210, int(draw.textlength(ts_label, font=f_pill)) + 32)
    pill_x0 = w - 42 - pill_w
    draw.rounded_rectangle([pill_x0, 42, w - 42, 80], radius=18, fill=_hex("#1D2233"), outline=_hex("#323B54"), width=1)
    draw.text((pill_x0 + 16, 52), ts_label, font=f_pill, fill=_hex("#CBD5E1"))

    draw.line([(42, 108), (w - 42, 108)], fill=_hex("#252B3D"), width=1)

    cards = list(vouchers[:6])
    if not cards:
        draw.rounded_rectangle([42, 150, w - 42, 560], radius=14, fill=_hex("#1A1F2E"), outline=_hex("#2E3548"), width=2)
        empty_msg = "Chưa có mã hiệu lực — bấm Đồng bộ ACCESSTRADE hoặc Dán mã ở Kho Voucher"
        draw.text((80, 330), _truncate_text(draw, empty_msg, f_head, w - 160), font=f_head, fill=_hex("#94A3B8"))
    else:
        col_w = 544
        row_h = 146
        gap_x = 28
        gap_y = 16
        start_y = 128

        for idx, v in enumerate(cards):
            col = idx % 2
            row = idx // 2
            x0 = 42 + col * (col_w + gap_x)
            y0 = start_y + row * (row_h + gap_y)
            x1 = x0 + col_w
            y1 = y0 + row_h

            v_plat = str(getattr(v, "platform", "shopee") or "shopee").lower()
            v_label, v_hex = _PLATFORM_THEME.get(v_plat, ("SÀN TMĐT", "#EE4D2D"))
            v_color = _hex(v_hex)

            # Physical paper coupon body
            draw.rounded_rectangle([x0, y0, x1, y1], radius=10, fill=_hex("#FFFDF8"))
            # Colored left accent ribbon inset
            draw.rounded_rectangle([x0 + 10, y0 + 12, x0 + 17, y1 - 12], radius=3, fill=v_color)

            # Ticket semicircle notches on left & right edges
            cy = (y0 + y1) // 2
            draw.ellipse([x0 - 8, cy - 8, x0 + 8, cy + 8], fill=bg)
            draw.ellipse([x1 - 8, cy - 8, x1 + 8, cy + 8], fill=bg)

            # Left hero discount zone
            hero_str, cond_str = _describe_voucher_hero(v)
            tag_w = max(68, int(draw.textlength(v_label, font=f_tag)) + 18)
            draw.rounded_rectangle([x0 + 30, y0 + 14, x0 + 30 + tag_w, y0 + 36], radius=4, fill=v_color)
            draw.text((x0 + 39, y0 + 18), v_label, font=f_tag, fill=_hex("#FFFFFF"))

            hero_font = f_hero_lg if draw.textlength(hero_str, font=f_hero_lg) <= 172 else f_hero_sm
            draw.text((x0 + 30, y0 + 48), _truncate_text(draw, hero_str, hero_font, 178), font=hero_font, fill=v_color)
            draw.text((x0 + 30, y0 + 102), _truncate_text(draw, cond_str, f_cond, 178), font=f_cond, fill=_hex("#475569"))

            # Dashed tear line
            _draw_dashed_vline(draw, x0 + 216, y0 + 16, y1 - 16, _hex("#CBD5E1"))

            # Right shop & code zone
            rx = x0 + 232
            rw = x1 - rx - 18
            shop = str(getattr(v, "shop_name", "") or "").strip()
            scope = str(getattr(v, "scope", "") or "")
            shop_title = shop if shop else (f"Mã Toàn Sàn {v_label.title()}" if scope == "platform_public" else f"Ưu đãi {v_label.title()}")
            draw.text((rx, y0 + 16), _truncate_text(draw, shop_title, f_shop, rw), font=f_shop, fill=_hex("#0F172A"))

            raw_desc = str(getattr(v, "title", "") or getattr(v, "description", "") or "")
            raw_desc = re.sub(r"^\[[^\]]+\]\s*[-:–—]*\s*", "", raw_desc).strip()
            end_t = str(getattr(v, "end_time", "") or "").strip()
            detail_line = f"{raw_desc}" if raw_desc else f"Hiệu lực tới {end_t}" if end_t else "Áp dụng theo điều kiện sàn"
            draw.text((rx, y0 + 44), _truncate_text(draw, detail_line, f_desc, rw), font=f_desc, fill=_hex("#475569"))

            code = str(getattr(v, "coupon_code", "") or "").strip()
            code_box = (rx, y0 + 82, x1 - 18, y0 + 124)
            if code:
                _draw_dashed_rect(draw, code_box, outline=v_color, fill=_hex("#FFF7ED"), radius=6)
                code_txt = _truncate_text(draw, f"MÃ: {code}", f_code, rw - 16)
                tw = draw.textlength(code_txt, font=f_code)
                tx = rx + max(8, (rw - tw) / 2)
                draw.text((tx, y0 + 94), code_txt, font=f_code, fill=v_color)
            else:
                _draw_dashed_rect(draw, code_box, outline=_hex("#94A3B8"), fill=_hex("#F1F5F9"), radius=6)
                no_code_txt = "ÁP TỰ ĐỘNG TRÊN LINK"
                tw = draw.textlength(no_code_txt, font=f_code)
                tx = rx + max(8, (rw - tw) / 2)
                draw.text((tx, y0 + 94), no_code_txt, font=f_code, fill=_hex("#334155"))

    # Footer CTA strip
    draw.rectangle([0, h - 52, w, h], fill=_hex("#181C2A"))
    draw.line([(0, h - 52), (w, h - 52)], fill=_hex("#272D42"), width=1)
    foot_text = "Chạm trực tiếp vào mã bôi đậm bên dưới để Copy 1 chạm  •  Bấm nút Lấy Mã để mở sàn  |  @affconsole"
    fw = draw.textlength(foot_text, font=f_foot)
    draw.text(((w - fw) / 2, h - 34), foot_text, font=f_foot, fill=_hex("#CBD5E1"))

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def render_deal_card(
    *,
    title: str,
    platform: str,
    shop_name: str,
    selling_price_vnd: int | None,
    effective_price_vnd: int | None,
    original_price_vnd: int | None = None,
    voucher_discount_vnd: int = 0,
    top_voucher_code: str = "",
    top_voucher_label: str = "",
    product_image_bytes: bytes | None = None,
    verdict_label: str = "",
) -> bytes:
    """Render a 1200x630 single-product Deal + Voucher card as PNG bytes."""
    w, h = 1200, 630
    bg = _hex("#121520")
    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    plat_key = (platform or "shopee").lower()
    plat_label, accent_hex = _PLATFORM_THEME.get(plat_key, ("SÀN TMĐT", "#EE4D2D"))
    accent = _hex(accent_hex)
    emerald = _hex("#34D399")
    amber = _hex("#F59E0B")

    draw.rectangle([0, 0, w, 7], fill=accent)

    f_plat = _load_font(14, bold=True)
    f_shop = _load_font(17, bold=True)
    f_verdict = _load_font(14, bold=True)
    f_title = _load_font(28, bold=True)
    f_label = _load_font(14, bold=True)
    f_price_big = _load_font(46, bold=True)
    f_price_alt = _load_font(26, bold=True)
    f_old = _load_font(20, bold=False)
    f_save = _load_font(15, bold=True)
    f_code = _load_font(20, bold=True, mono=True)
    f_desc = _load_font(15, bold=False)
    f_foot = _load_font(14, bold=False)

    # Top bar
    pw = max(78, int(draw.textlength(plat_label, font=f_plat)) + 26)
    draw.rounded_rectangle([40, 26, 40 + pw, 58], radius=6, fill=accent)
    plat_tx = 40 + (pw - draw.textlength(plat_label, font=f_plat)) / 2
    draw.text((plat_tx, 33), plat_label, font=f_plat, fill=_hex("#FFFFFF"))

    shop_display = shop_name if shop_name and shop_name.upper() != plat_label else f"Gian hàng {plat_label}"
    draw.text((40 + pw + 14, 32), _truncate_text(draw, shop_display, f_shop, 640), font=f_shop, fill=_hex("#E2E8F0"))

    badge_txt = verdict_label.strip() or ("KÈO ÁP MÃ NGON" if voucher_discount_vnd > 0 else "SĂN DEAL CHỌN LỌC")
    bw = max(160, int(draw.textlength(badge_txt, font=f_verdict)) + 28)
    draw.rounded_rectangle([w - 40 - bw, 24, w - 40, 58], radius=16, fill=_hex("#064E3B"), outline=emerald, width=1)
    draw.text((w - 40 - bw + 14, 32), badge_txt, font=f_verdict, fill=emerald)

    # Left Showcase Box (420x476)
    frame_box = (40, 80, 460, 556)
    draw.rounded_rectangle(frame_box, radius=14, fill=_hex("#FFFFFF"))

    pasted_photo = False
    if product_image_bytes:
        try:
            with Image.open(BytesIO(product_image_bytes)) as raw_im:
                rgba = raw_im.convert("RGBA")
                white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                composited = Image.alpha_composite(white_bg, rgba).convert("RGB")
                contained = ImageOps.contain(composited, (376, 424), method=Image.Resampling.LANCZOS)
                px = 40 + (420 - contained.width) // 2
                py = 80 + (476 - contained.height) // 2
                img.paste(contained, (px, py))
                pasted_photo = True
        except Exception:  # noqa: BLE001
            pasted_photo = False

    if not pasted_photo:
        # Clean stylized fallback artwork when product photo isn't accessible from server
        draw.rounded_rectangle([58, 98, 442, 538], radius=10, fill=_hex("#F8FAFC"), outline=_hex("#E2E8F0"), width=2)
        draw.rounded_rectangle([140, 190, 360, 260], radius=10, fill=accent)
        ptw = draw.textlength(plat_label, font=f_price_alt)
        draw.text((250 - ptw / 2, 210), plat_label, font=f_price_alt, fill=_hex("#FFFFFF"))
        sub_fallback = "DEAL + MÃ GIẢM GIÁ"
        sfw = draw.textlength(sub_fallback, font=f_shop)
        draw.text((250 - sfw / 2, 290), sub_fallback, font=f_shop, fill=_hex("#334155"))
        cta_fb = "Mở link để xem ảnh & đặt đơn"
        cfw = draw.textlength(cta_fb, font=f_desc)
        draw.text((250 - cfw / 2, 326), cta_fb, font=f_desc, fill=_hex("#64748B"))

    # Top-left discount percent pill if measurable
    final_p = effective_price_vnd or selling_price_vnd
    ref_p = original_price_vnd if (original_price_vnd and final_p and original_price_vnd > final_p) else selling_price_vnd
    if final_p and ref_p and ref_p > final_p:
        pct = round((1 - final_p / ref_p) * 100)
        if pct > 0:
            pct_str = f"-{pct}%"
            pw_badge = max(72, int(draw.textlength(pct_str, font=f_shop)) + 22)
            draw.rounded_rectangle([54, 94, 54 + pw_badge, 128], radius=8, fill=_hex("#DC2626"))
            draw.text((65, 101), pct_str, font=f_shop, fill=_hex("#FFFFFF"))

    # Right Detail Panel (x: 498..1160)
    rx = 498
    rw = w - 40 - rx

    title_lines = _wrap_text(draw, title, f_title, rw, max_lines=3)
    ty = 84
    for ln in title_lines:
        draw.text((rx, ty), ln, font=f_title, fill=_hex("#FFFFFF"))
        ty += 38

    # Price Box (y: 220..388)
    draw.rounded_rectangle([rx, 222, w - 40, 388], radius=12, fill=_hex("#1A1E2D"), outline=_hex("#2D344C"), width=2)
    if final_p and selling_price_vnd:
        price_kicker = "GIÁ SAU ÁP MÃ ƯU ĐÃI" if voucher_discount_vnd > 0 else "GIÁ CÔNG KHAI HIỆN TẠI"
        draw.text((rx + 22, 240), price_kicker, font=f_label, fill=_hex("#94A3B8"))

        final_str = _fmt_vnd_short(final_p)
        draw.text((rx + 22, 266), final_str, font=f_price_big, fill=emerald)

        old_cmp = original_price_vnd if (original_price_vnd and original_price_vnd > final_p) else (
            selling_price_vnd if selling_price_vnd > final_p else None
        )
        line_y = 334
        cur_x = rx + 22
        if old_cmp:
            old_str = f"Giá trước giảm: {_fmt_vnd_short(old_cmp)}"
            draw.text((cur_x, line_y), old_str, font=f_old, fill=_hex("#94A3B8"))
            num_start = cur_x + draw.textlength("Giá trước giảm: ", font=f_old)
            num_end = cur_x + draw.textlength(old_str, font=f_old)
            draw.line([(num_start, line_y + 12), (num_end, line_y + 12)], fill=_hex("#94A3B8"), width=2)
            cur_x = int(num_end) + 18

        if voucher_discount_vnd > 0:
            sav_txt = f"MÃ GIẢM -{_fmt_vnd_short(voucher_discount_vnd)}"
            sw = int(draw.textlength(sav_txt, font=f_save)) + 20
            draw.rounded_rectangle([cur_x, line_y - 3, min(w - 58, cur_x + sw), line_y + 25], radius=6, fill=_hex("#064E3B"))
            draw.text((cur_x + 10, line_y + 2), sav_txt, font=f_save, fill=emerald)
    else:
        draw.text((rx + 22, 244), "SĂN GIÁ FLASH SALE & MÃ GIẢM GIÁ", font=f_price_alt, fill=amber)
        draw.text(
            (rx + 22, 294),
            "Sàn chặn quét giá tự động từ server — bấm MUA NGAY bên dưới",
            font=f_desc,
            fill=_hex("#CBD5E1"),
        )
        draw.text(
            (rx + 22, 326),
            "để xem giá checkout thực tế & áp dụng voucher kèm theo.",
            font=f_desc,
            fill=_hex("#94A3B8"),
        )

    # Voucher Strip (y: 410..520)
    v_box = (rx, 410, w - 40, 520)
    _draw_dashed_rect(draw, v_box, outline=amber if (top_voucher_code or top_voucher_label) else _hex("#334155"), fill=_hex("#1F1B18") if (top_voucher_code or top_voucher_label) else _hex("#181C2A"), radius=10)
    if top_voucher_code or top_voucher_label:
        draw.text((rx + 22, 424), "MÃ GIẢM GIÁ GỢI Ý CHO ĐƠN NÀY", font=f_label, fill=amber)
        if top_voucher_code:
            cw = max(140, int(draw.textlength(top_voucher_code, font=f_code)) + 28)
            draw.rounded_rectangle([rx + 22, 454, rx + 22 + cw, 498], radius=6, fill=_hex("#B45309"))
            draw.text((rx + 36, 464), top_voucher_code, font=f_code, fill=_hex("#FFFBEB"))
            lbl_x = rx + 22 + cw + 16
            lbl_max_w = w - 60 - lbl_x
            if lbl_max_w > 60:
                draw.text((lbl_x, 468), _truncate_text(draw, top_voucher_label, f_shop, lbl_max_w), font=f_shop, fill=_hex("#F8FAFC"))
        else:
            draw.text((rx + 22, 464), _truncate_text(draw, top_voucher_label, f_shop, rw - 44), font=f_shop, fill=_hex("#F8FAFC"))
    else:
        draw.text((rx + 22, 434), "LIÊN KẾT ĐÃ GẮN TRACKING AFFILIATE", font=f_label, fill=_hex("#94A3B8"))
        draw.text((rx + 22, 464), "Nhấn nút MUA NGAY bên dưới để mở sản phẩm trên sàn", font=f_shop, fill=_hex("#E2E8F0"))

    # Footer line
    draw.text((rx, 538), "DealTruth VN • Kiểm toán giảm giá & Săn mã chuẩn xác  |  @affconsole", font=f_foot, fill=_hex("#94A3B8"))

    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
