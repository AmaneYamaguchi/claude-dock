"""利用の上限で止まったときの自動の再開（2026-12-09）．

Claude Code は上限に当たると，返事を error="rate_limit" にして「You've hit your 5-hour limit · resets 5am (Asia/Tokyo)」のような
知らせを返す．その時刻を読み，少し余裕を見て「つづけて」と送る（session.Chat._schedule_resume）．
時刻が読めなければ RETRY 秒あとに試す．もう一度当たれば，また次の時刻を待つ．
月の支払いの上限（monthly spend limit）は時刻では解けないので，自動では再開しない．
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MARGIN = 120          # 解ける時刻から少し待つ（秒）
RETRY = 30 * 60       # 時刻が読めないときに試す間隔（秒）
RESUME_PROMPT = "つづけて（利用の上限が解けたので，止まっていた作業を続けてください．終わっていたら何もしなくてよい）"

_RESET = re.compile(r"resets\s+(?:(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2}),?\s+(?:at\s+)?)?"
                    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)\s*(?:\((?P<tz>[^)]+)\))?", re.IGNORECASE)
_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def is_spend_limit(text: str) -> bool:
    return "spend limit" in text.lower()


def reset_time(text: str, now: float | None = None) -> float | None:
    """知らせの文から上限が解ける時刻（epoch 秒）を読む．読めなければ None．"""
    m = _RESET.search(text or "")
    if not m:
        return None
    try:
        tz = ZoneInfo(m.group("tz")) if m.group("tz") else datetime.now().astimezone().tzinfo
    except (ZoneInfoNotFoundError, ValueError):
        tz = datetime.now().astimezone().tzinfo
    h = int(m.group("h")) % 12 + (12 if m.group("ap").lower() == "pm" else 0)
    mi = int(m.group("m") or 0)
    base = datetime.fromtimestamp(now if now is not None else time.time(), tz)
    if m.group("mon"):
        mon = _MONTHS.get(m.group("mon").lower())
        if not mon:
            return None
        t = base.replace(month=mon, day=int(m.group("day")), hour=h, minute=mi, second=0, microsecond=0)
        if t < base - timedelta(days=1):  # 年をまたぐ
            t = t.replace(year=t.year + 1)
    else:
        t = base.replace(hour=h, minute=mi, second=0, microsecond=0)
        if t <= base:
            t += timedelta(days=1)
    return t.timestamp()


def resume_at(reset: float | None, now: float | None = None) -> float:
    now = time.time() if now is None else now
    return (reset + MARGIN) if reset else now + RETRY


def fmt(t: float) -> str:
    d = datetime.fromtimestamp(t).astimezone()
    today = datetime.now().astimezone().date()
    return d.strftime("%H:%M") if d.date() == today else d.strftime("%m/%d %H:%M")
