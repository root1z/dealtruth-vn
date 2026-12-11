"""Notification services for DealTruth VN."""

from dealtruth.notifier.telegram import (
    DigestCandidate,
    format_instant_alert,
    format_pre_0h_digest,
    send_telegram_message,
    should_trigger_instant_alert,
)

__all__ = [
    "DigestCandidate",
    "format_instant_alert",
    "format_pre_0h_digest",
    "send_telegram_message",
    "should_trigger_instant_alert",
]
