"""Unit tests for Pillow Telegram voucher/deal card renderer and HTML caption/button formatting."""

import json
from io import BytesIO
from types import SimpleNamespace

import httpx
from PIL import Image

from dealtruth.notifier.card_renderer import (
    is_allowed_image_host,
    png_bytes_to_data_url,
    render_deal_card,
    render_voucher_roundup_card,
)
from dealtruth.notifier.telegram import (
    format_deal_card_html,
    format_voucher_roundup_html,
    send_telegram_message_detailed,
    send_telegram_photo_detailed,
)


def test_allowed_image_host_filters_untrusted_and_private_hosts() -> None:
    assert is_allowed_image_host("https://salt.tikicdn.com/cache/280x280/ts/product/1.jpg") is True
    assert is_allowed_image_host("https://cdn2.cellphones.com.vn/x.png") is True
    assert is_allowed_image_host("http://salt.tikicdn.com/a.jpg") is False
    assert is_allowed_image_host("https://127.0.0.1/x.png") is False
    assert is_allowed_image_host("https://evil.com/tikicdn.com/x.png") is False


def test_render_voucher_roundup_card_produces_valid_1200x675_png() -> None:
    sample_vouchers = [
        SimpleNamespace(
            platform="shopee",
            scope="shop_public",
            shop_name="Kemei Official Store",
            coupon_code="KEMEI175",
            title="Giảm 175K cho đơn từ 2 triệu",
            description="",
            discount_type="fixed_vnd",
            discount_value=175_000,
            max_discount_vnd=None,
            min_spend_vnd=2_000_000,
            aff_link="https://go.isclix.com/deep_link/123",
            link="",
            end_time="2026-12-31",
        ),
        SimpleNamespace(
            platform="tiki",
            scope="shop_public",
            shop_name="Long Hưng Official Store",
            coupon_code="ER8Z4NMG28",
            title="Giảm 100K cho loa JBL",
            description="",
            discount_type="fixed_vnd",
            discount_value=100_000,
            max_discount_vnd=None,
            min_spend_vnd=999_000,
            aff_link="https://go.isclix.com/deep_link/456",
            link="",
            end_time="2027-03-31",
        ),
        SimpleNamespace(
            platform="shopee",
            scope="platform_public",
            shop_name="",
            coupon_code="SPALL15",
            title="Mã toàn sàn giảm 15% tối đa 80K",
            description="",
            discount_type="percent",
            discount_value=15.0,
            max_discount_vnd=80_000,
            min_spend_vnd=300_000,
            aff_link="https://go.isclix.com/deep_link/789",
            link="",
            end_time="",
        ),
    ]

    png_bytes = render_voucher_roundup_card(sample_vouchers, heading="MÃ ĐA DẠNG SHOP HÔM NAY", platform="ALL")
    assert png_bytes_to_data_url(png_bytes).startswith("data:image/png;base64,")
    with Image.open(BytesIO(png_bytes)) as im:
        assert im.format == "PNG"
        assert im.size == (1200, 675)

    empty_png = render_voucher_roundup_card([], heading="Trống", platform="ALL")
    with Image.open(BytesIO(empty_png)) as im_empty:
        assert im_empty.format == "PNG"
        assert im_empty.size == (1200, 675)


def test_render_deal_card_with_and_without_thumbnail() -> None:
    thumb_buf = BytesIO()
    Image.new("RGB", (300, 300), (20, 120, 220)).save(thumb_buf, format="PNG")

    png_with_thumb = render_deal_card(
        title="Loa Bluetooth JBL Go 4 JBLGO4 - Hàng chính hãng Việt Nam",
        platform="tiki",
        shop_name="Long Hưng Official Store",
        selling_price_vnd=1_160_000,
        effective_price_vnd=1_060_000,
        original_price_vnd=1_690_000,
        voucher_discount_vnd=100_000,
        top_voucher_code="ER8Z4NMG28",
        top_voucher_label="Shop giảm -100.000đ [ER8Z4NMG28]",
        product_image_bytes=thumb_buf.getvalue(),
    )
    with Image.open(BytesIO(png_with_thumb)) as im:
        assert im.format == "PNG"
        assert im.size == (1200, 630)

    png_no_thumb = render_deal_card(
        title="Sản phẩm Shopee <Đặc Biệt>",
        platform="shopee",
        shop_name="Shopee",
        selling_price_vnd=None,
        effective_price_vnd=None,
        original_price_vnd=None,
        voucher_discount_vnd=0,
        top_voucher_code="SP50K",
        top_voucher_label="Giảm 50K đơn từ 300K",
        product_image_bytes=None,
    )
    with Image.open(BytesIO(png_no_thumb)) as im2:
        assert im2.format == "PNG"
        assert im2.size == (1200, 630)


def test_html_caption_and_inline_buttons_format_cleanly() -> None:
    vouchers = [
        SimpleNamespace(
            platform="shopee",
            shop_name="Shop <A&B>",
            coupon_code="TEST100K",
            discount_type="fixed_vnd",
            discount_value=100_000,
            max_discount_vnd=None,
            min_spend_vnd=500_000,
            aff_link="https://go.isclix.com/deep_link/123?a=1&b=2",
            link="",
        )
    ]
    caption, buttons = format_voucher_roundup_html(vouchers, [], heading="Kèo <Hot> & Ngon")
    assert len(caption) <= 1024
    assert "<code>TEST100K</code>" in caption
    assert "Shop &lt;A&amp;B&gt;" in caption
    assert "&amp;lt;" not in caption
    # Visible text outside href="..." should NOT expose raw go.isclix.com links
    visible_only = caption.split("href=")[0]
    assert "go.isclix.com" not in visible_only
    assert len(buttons) == 1
    assert buttons[0][0]["url"] == "https://go.isclix.com/deep_link/123?a=1&b=2"

    deal_cap, deal_btns = format_deal_card_html(
        title="Loa <JBL> & Bass",
        platform="tiki",
        shop_name="Long Hưng",
        selling_price_vnd=1_160_000,
        effective_price_vnd=1_060_000,
        voucher_discount_vnd=100_000,
        matched_vouchers=[
            {
                "code": "ER8Z4NMG28",
                "label": "Giảm 100K",
                "aff_link": "https://go.isclix.com/deep_link/v1",
            }
        ],
        buy_link="https://shorten.asia/jbl",
    )
    assert len(deal_cap) <= 1024
    assert "<code>ER8Z4NMG28</code>" in deal_cap
    assert "&lt;JBL&gt; &amp; Bass" in deal_cap
    assert deal_btns[0][0]["url"] == "https://shorten.asia/jbl"
    assert deal_btns[0][1]["url"] == "https://go.isclix.com/deep_link/v1"


async def test_send_telegram_message_retries_on_read_timeout() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        ok, err = await send_telegram_message_detailed(
            "999999:TEST_SECRET_TOKEN",
            "@affconsole",
            "Hello DealTruth",
            client=client,
        )
    assert ok is True
    assert err == ""
    assert calls == 2


async def test_send_telegram_message_falls_back_to_plain_on_entity_error() -> None:
    seen_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_payloads.append(body)
        if body.get("parse_mode") == "HTML":
            return httpx.Response(
                400,
                json={"ok": False, "description": "Bad Request: can't parse entities: Unclosed end tag"},
            )
        return httpx.Response(200, json={"ok": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        ok, err = await send_telegram_message_detailed(
            "999999:TEST_SECRET_TOKEN",
            "@affconsole",
            "<b>Deal</b> & <code>CODE100K</code>",
            client=client,
        )
    assert ok is True
    assert err == ""
    assert len(seen_payloads) == 2
    assert seen_payloads[0].get("parse_mode") == "HTML"
    assert "parse_mode" not in seen_payloads[1]
    assert seen_payloads[1]["text"] == "Deal & CODE100K"


async def test_send_telegram_photo_redacts_bot_token_in_error() -> None:
    token = "9212505672:AAFakeTokenNeverLeak123456"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            403,
            json={
                "ok": False,
                "description": f"Forbidden: https://api.telegram.org/bot{token}/sendPhoto failed",
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        ok, err = await send_telegram_photo_detailed(
            token,
            "@affconsole",
            b"\x89PNG\r\n\x1a\n",
            "Caption",
            client=client,
        )
    assert ok is False
    assert token not in err
    assert "[REDACTED]" in err
    assert "Forbidden:" in err
