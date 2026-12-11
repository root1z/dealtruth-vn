"""Vietnamese e-commerce campaign calendar (Double Days, Paydays, Black Friday)."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def to_vn_time(dt: datetime) -> datetime:
    """Normalize a datetime to Asia/Ho_Chi_Minh timezone."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=VN_TZ)
    return dt.astimezone(VN_TZ)


def _black_friday_date(year: int) -> date:
    """Return the 4th Friday of November (day after US Thanksgiving)."""
    nov_1 = date(year, 11, 1)
    # weekday(): Monday=0 ... Thursday=3, Friday=4
    days_until_thursday = (3 - nov_1.weekday()) % 7
    fourth_thursday = nov_1 + timedelta(days=days_until_thursday + 21)
    return fourth_thursday + timedelta(days=1)


def is_double_day(dt: datetime) -> bool:
    """Return True when the local VN calendar date is a double-day (1.1 .. 12.12)."""
    local_dt = to_vn_time(dt)
    return local_dt.month == local_dt.day


def is_campaign_day(dt: datetime) -> bool:
    """Return True for double-days, VN Paydays (15th, 25th), and Black Friday weekend."""
    local_dt = to_vn_time(dt)
    d = local_dt.date()
    if d.month == d.day:
        return True
    if d.day in (15, 25):
        return True
    bf = _black_friday_date(d.year)
    return bf <= d <= bf + timedelta(days=2)


def is_pre_double_day_digest_date(dt: datetime) -> bool:
    """Return True if tomorrow (local VN date) is a double-day (used for 23:30 digest)."""
    local_dt = to_vn_time(dt)
    tomorrow = local_dt.date() + timedelta(days=1)
    return tomorrow.month == tomorrow.day
