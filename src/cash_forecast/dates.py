"""Business-day calendar, date rolling and 13-week buckets."""

from __future__ import annotations

import calendar as _stdcal
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")
ROLLS = ("none", "following", "preceding", "modified_following", "modified_preceding")


def parse_date(text: object) -> date:
    if isinstance(text, date):
        return text
    s = str(text).strip()
    try:
        return date.fromisoformat(s)
    except ValueError as exc:
        raise ValueError(f"bad date {s!r}, expected YYYY-MM-DD") from exc


def weekday_index(name: str | int) -> int:
    if isinstance(name, int):
        if not 0 <= name <= 6:
            raise ValueError(f"weekday out of range: {name}")
        return name
    key = str(name).strip().upper()[:3]
    if key not in WEEKDAYS:
        raise ValueError(f"unknown weekday {name!r}")
    return WEEKDAYS.index(key)


def month_end(year: int, month: int) -> date:
    return date(year, month, _stdcal.monthrange(year, month)[1])


def day_in_month(year: int, month: int, day: int | str) -> date:
    """Day of month, clamped to the month end; 'last' means the month end."""
    last = _stdcal.monthrange(year, month)[1]
    if str(day).strip().lower() == "last":
        return date(year, month, last)
    d = int(day)
    if d < 1:
        raise ValueError(f"day of month must be >= 1, got {d}")
    return date(year, month, min(d, last))


def add_months(year: int, month: int, n: int) -> tuple[int, int]:
    idx = year * 12 + (month - 1) + n
    return idx // 12, idx % 12 + 1


class BusinessCalendar:
    """Weekends plus a configured holiday list. No country holidays are built in."""

    def __init__(self, holidays: object = (), weekend: tuple[int, ...] = (5, 6)):
        self.holidays = frozenset(parse_date(h) for h in holidays)
        self.weekend = frozenset(weekend)

    def is_business_day(self, d: date) -> bool:
        return d.weekday() not in self.weekend and d not in self.holidays

    def next_business_day(self, d: date, step: int = 1) -> date:
        for _ in range(400):
            if self.is_business_day(d):
                return d
            d += timedelta(days=step)
        raise ValueError("no business day within 400 days; check the weekend and holiday settings")

    def roll(self, d: date, convention: str = "following") -> date:
        if convention not in ROLLS:
            raise ValueError(f"unknown roll convention {convention!r}; use one of {', '.join(ROLLS)}")
        if convention == "none" or self.is_business_day(d):
            return d
        if convention == "following":
            return self.next_business_day(d, 1)
        if convention == "preceding":
            return self.next_business_day(d, -1)
        if convention == "modified_following":
            f = self.next_business_day(d, 1)
            return f if f.month == d.month else self.next_business_day(d, -1)
        p = self.next_business_day(d, -1)
        return p if p.month == d.month else self.next_business_day(d, 1)


@dataclass(frozen=True)
class Week:
    index: int  # 1-based
    start: date
    end: date  # inclusive

    def contains(self, d: date) -> bool:
        return self.start <= d <= self.end


@dataclass(frozen=True)
class WeekGrid:
    as_of: date
    weeks: tuple[Week, ...]

    @property
    def start(self) -> date:
        return self.weeks[0].start

    @property
    def end(self) -> date:
        return self.weeks[-1].end

    def __len__(self) -> int:
        return len(self.weeks)

    def index_of(self, d: date) -> int | None:
        """1-based week for a cash date. Dates before week 1 land in week 1 (overdue
        items are assumed to move now); dates after the last week return None."""
        if d > self.end:
            return None
        if d < self.start:
            return 1
        return (d - self.start).days // 7 + 1


def week_grid(as_of: date, week_start: str | int = "MON", n_weeks: int = 13) -> WeekGrid:
    """Week 1 is the week (starting on ``week_start``) that contains ``as_of``."""
    if n_weeks < 1:
        raise ValueError("need at least one week")
    ws = weekday_index(week_start)
    first = as_of - timedelta(days=(as_of.weekday() - ws) % 7)
    weeks = tuple(
        Week(i + 1, first + timedelta(days=7 * i), first + timedelta(days=7 * i + 6)) for i in range(n_weeks)
    )
    return WeekGrid(as_of, weeks)
