from datetime import datetime
from zoneinfo import ZoneInfo

from claude_dock import limit

TOKYO = ZoneInfo("Asia/Tokyo")


def at(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=TOKYO).timestamp()


def test_reset_time_next_occurrence():
    now = at(2026, 12, 9, 3, 10)
    assert limit.reset_time("You've hit your 5-hour limit · resets 5am (Asia/Tokyo)", now) == at(2026, 12, 9, 5)
    assert limit.reset_time("resets 2:30pm (Asia/Tokyo)", now) == at(2026, 12, 9, 14, 30)
    late = at(2026, 12, 9, 23, 0)
    assert limit.reset_time("resets 5am (Asia/Tokyo)", late) == at(2026, 12, 10, 5)  # 明日の 5 時
    assert limit.reset_time("resets Dec 12, 9am (Asia/Tokyo)", now) == at(2026, 12, 12, 9)
    assert limit.reset_time("no time here", now) is None


def test_spend_limit_and_resume_at():
    t = "You've hit your org's monthly spend limit · run /usage-credits to raise it · your 5-hour limit resets 7am (Asia/Tokyo)"
    assert limit.is_spend_limit(t)
    assert not limit.is_spend_limit("You've hit your 5-hour limit · resets 5am (Asia/Tokyo)")
    assert limit.resume_at(1000.0, now=0) == 1000.0 + limit.MARGIN
    assert limit.resume_at(None, now=0) == limit.RETRY
