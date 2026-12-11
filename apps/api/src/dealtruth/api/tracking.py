"""Lightweight bot filtering and 1-hour IP-hashed click deduplication for /go/ redirects."""

import hashlib
import secrets
import time
from collections.abc import Mapping

_BOT_UA_TOKENS: tuple[str, ...] = (
    "telegrambot",
    "whatsapp",
    "facebookexternalhit",
    "facebot",
    "twitterbot",
    "discordbot",
    "slackbot",
    "linkedinbot",
    "googlebot",
    "bingbot",
    "yandexbot",
    "applebot",
    "zalopc-webpreview",
    "zalobot",
    "zalo-preview",
    "zalolinkpreview",
    "crawler",
    "spider",
    "preview",
)


def is_bot_user_agent(user_agent: str) -> bool:
    """Return True if User-Agent identifies a known link-preview bot or crawler."""
    ua = (user_agent or "").strip().lower()
    if not ua:
        return False
    return any(tok in ua for tok in _BOT_UA_TOKENS)


def extract_client_ip(headers: Mapping[str, str], fallback_host: str | None) -> str:
    """Extract client IP respecting Cloudflare and Nginx proxy forwarding headers."""
    lowered = {str(k).lower(): str(v) for k, v in headers.items()}

    cf_ip = lowered.get("cf-connecting-ip", "").strip()
    if cf_ip:
        return cf_ip

    xff = lowered.get("x-forwarded-for", "").strip()
    if xff:
        first_hop = xff.split(",", 1)[0].strip()
        if first_hop:
            return first_hop

    real_ip = lowered.get("x-real-ip", "").strip()
    if real_ip:
        return real_ip

    fb = (fallback_host or "").strip()
    return fb or "unknown"


class ClickDeduplicator:
    """Bounded in-memory 1-hour deduplicator using salted SHA-256 hashes (no raw IP storage)."""

    def __init__(self, window_seconds: int = 3600, max_entries: int = 10_000) -> None:
        self.window_seconds = window_seconds
        self.max_entries = max(1, max_entries)
        self._salt = secrets.token_hex(8)
        self._seen: dict[str, float] = {}

    def reset(self) -> None:
        """Clear tracked click hashes (primarily for test isolation)."""
        self._seen.clear()

    def _hash_key(self, click_code: str, client_ip: str) -> str:
        raw = f"{self._salt}:{click_code}:{client_ip}".encode()
        return hashlib.sha256(raw).hexdigest()

    def should_count(
        self,
        click_code: str,
        client_ip: str,
        user_agent: str,
        *,
        now_mono: float | None = None,
    ) -> bool:
        """Return True iff the click is from a non-bot UA and unseen for this IP in the active window."""
        if is_bot_user_agent(user_agent):
            return False

        now = time.monotonic() if now_mono is None else float(now_mono)
        key = self._hash_key(click_code.strip(), client_ip)
        prev = self._seen.get(key)
        if prev is not None and (now - prev) < self.window_seconds:
            return False

        if key not in self._seen and len(self._seen) >= self.max_entries:
            expired = [k for k, ts in self._seen.items() if (now - ts) >= self.window_seconds]
            for k in expired:
                del self._seen[k]
            while len(self._seen) >= self.max_entries:
                oldest_key = min(self._seen, key=self._seen.__getitem__)
                del self._seen[oldest_key]

        self._seen[key] = now
        return True


click_deduplicator = ClickDeduplicator()
