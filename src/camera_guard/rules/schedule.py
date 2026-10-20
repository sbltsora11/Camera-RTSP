from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("Asia/Ho_Chi_Minh")


def active(now: datetime, periods: list[dict]) -> bool:
    if not periods:
        return True
    local = now.astimezone(LOCAL_TZ)
    minute = local.hour * 60 + local.minute
    weekday = local.weekday()
    for item in periods:
        start_h, start_m = map(int, item["start"].split(":"))
        end_h, end_m = map(int, item["end"].split(":"))
        start, end = start_h * 60 + start_m, end_h * 60 + end_m
        days = item.get("days", list(range(7)))
        if start < end and weekday in days and start <= minute < end:
            return True
        if start > end and ((weekday in days and minute >= start) or ((weekday - 1) % 7 in days and minute < end)):
            return True
    return False
