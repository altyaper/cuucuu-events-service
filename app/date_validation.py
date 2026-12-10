"""Conservative, deterministic validation of dates found in source text.

Never use the processing clock as a reference or roll a date into a later year.
If the wording cannot substantiate one schedule, leave it for review.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from app.extractor import MONTHS_ES

_WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_WEEKDAY = "|".join(_WEEKDAYS)
_MONTH = "|".join(MONTHS_ES)
_DATE = re.compile(
    rf"\b(?:(?P<first_weekday>{_WEEKDAY})\s*,?\s+)?(?P<first>\d{{1,2}})"
    rf"(?:\s+(?P<join>al|y)\s+(?:(?P<last_weekday>{_WEEKDAY})\s*,?\s+)?(?P<last>\d{{1,2}}))?"
    rf"\s+de\s+(?P<month>{_MONTH})\b(?:\s+(?:de(?:l)?\s+)?(?P<year>\d{{4}})\b)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Schedule:
    dates: tuple[date, ...]
    evidence: str
    date_context: str


def _matches_weekday(value: date, label: str | None) -> bool:
    return not label or _WEEKDAYS[value.weekday()] == label.lower()


def source_schedule(
    text: str, published_on: date | None, proposed: list[date] | None = None,
    quote: str | None = None,
) -> Schedule | None:
    # A refiner may disambiguate multiple dates only with a literal quotation.
    quote = " ".join(quote.split()) if isinstance(quote, str) else None
    if quote and quote not in text:
        return None
    scan = quote or text
    # Search the entire source so a truncated quotation cannot hide an explicit year
    # or the weekday that precedes a date.
    candidates: dict[tuple[date, ...], Schedule] = {}
    for match in _DATE.finditer(text):
        evidence = match.group()
        if evidence not in scan:
            continue
        year = int(match["year"]) if match["year"] else published_on.year if published_on else None
        if year is None:
            return None
        try:
            month = MONTHS_ES[match["month"].lower()]
            first = date(year, month, int(match["first"]))
            last = date(year, month, int(match["last"])) if match["last"] else first
        except ValueError:
            return None
        if last < first or not _matches_weekday(first, match["first_weekday"]):
            return None
        if not _matches_weekday(last, match["last_weekday"]):
            return None
        # If the date has no year, anchor it only to the article's publication
        # year. Unqualified dates long before/after publication need review.
        if not match["year"] and not -7 <= (first - published_on).days <= 120:
            return None
        if match["join"] == "al":
            dates = tuple(first + timedelta(days=i) for i in range((last - first).days + 1))
        else:
            dates = (first,) if first == last else (first, last)
        tail = re.split(r"[.!?;]", text[match.end():match.end() + 160], maxsplit=1)[0]
        # Do not read a time from an unrelated sentence earlier in the article.
        context = evidence + tail
        candidates[dates] = Schedule(dates, quote or context.strip(), context)

    if len(candidates) != 1:
        return None
    schedule = next(iter(candidates.values()))
    if proposed is not None and tuple(sorted(set(proposed))) != schedule.dates:
        return None
    return schedule
