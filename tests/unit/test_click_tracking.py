"""Unit tests for /go/ bot filtering, proxy IP extraction, and 1-hour click deduplication."""

from dealtruth.api.tracking import ClickDeduplicator, extract_client_ip, is_bot_user_agent


def test_is_bot_user_agent_filters_preview_bots_but_allows_browsers_and_testclient() -> None:
    for ua in (
        "TelegramBot (like TwitterBot)",
        "WhatsApp/2.24.10 A",
        "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
        "Twitterbot/1.0",
        "Discordbot/2.0",
        "Slackbot-LinkExpanding 1.0",
        "ZaloPC-WebPreview/1.0",
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
    ):
        assert is_bot_user_agent(ua) is True, ua

    for ua in (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148",
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148 Zalo/24.10",
        "testclient",
        "",
    ):
        assert is_bot_user_agent(ua) is False, ua

    assert is_bot_user_agent("ZaloBot/1.0") is True


def test_extract_client_ip_precedence_and_missing_fallback() -> None:
    assert (
        extract_client_ip(
            {"CF-Connecting-IP": "203.113.1.10", "X-Forwarded-For": "1.2.3.4, 5.6.7.8", "X-Real-IP": "9.9.9.9"},
            "172.18.0.5",
        )
        == "203.113.1.10"
    )
    assert extract_client_ip({"x-forwarded-for": "118.70.12.34, 172.18.0.5"}, "172.18.0.5") == "118.70.12.34"
    assert extract_client_ip({"X-Real-IP": "14.232.9.8"}, "172.18.0.5") == "14.232.9.8"
    assert extract_client_ip({}, "127.0.0.1") == "127.0.0.1"
    assert extract_client_ip({}, None) == "unknown"


def test_click_deduplicator_1h_window_privacy_and_bounded_size() -> None:
    dedup = ClickDeduplicator(window_seconds=3600, max_entries=3)
    ua = "Mozilla/5.0 Mobile"

    assert dedup.should_count("abc123", "118.70.12.34", "TelegramBot (like TwitterBot)", now_mono=100.0) is False
    assert dedup.should_count("abc123", "118.70.12.34", ua, now_mono=100.0) is True
    assert dedup.should_count("abc123", "118.70.12.34", ua, now_mono=1200.0) is False
    assert dedup.should_count("abc123", "14.232.9.8", ua, now_mono=1200.0) is True
    assert dedup.should_count("abc123", "118.70.12.34", ua, now_mono=3701.0) is True

    # Never store raw IP strings as keys
    assert all("118.70.12.34" not in k for k in dedup._seen)

    # Bounded size eviction
    dedup.reset()
    for i in range(5):
        assert dedup.should_count(f"code{i}", f"10.0.0.{i}", ua, now_mono=float(i)) is True
    assert len(dedup._seen) <= 3
