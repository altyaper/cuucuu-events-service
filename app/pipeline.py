from __future__ import annotations

import logging
import time as _time
from datetime import datetime
import re
from zoneinfo import ZoneInfo

from app.classifier import get_classifier
from app.cleaning import clean_text
from app.date_validation import source_schedule
from app.extractor import extract_all, extract_times
from app.refiner import refine
from app.schemas import ArticleRequest, EventResponse

logger = logging.getLogger(__name__)


def _publication_reference(article: ArticleRequest, text: str) -> datetime | None:
    if article.published_at:
        try:
            stamp = datetime.fromisoformat(article.published_at.replace("Z", "+00:00"))
            if stamp.tzinfo is not None:
                region = "Ciudad_Juarez" if re.search(r"\b(?:ciudad|cd\.?)\s+ju[aá]rez\b", text, re.I) else "Chihuahua"
                return stamp.astimezone(ZoneInfo(f"America/{region}"))
        except ValueError:
            pass
        return None
    if article.date:
        try:
            return datetime.strptime(article.date, "%Y-%m-%d")
        except ValueError:
            pass
    return None


def process_article(article: ArticleRequest) -> EventResponse:
    t0 = _time.perf_counter()

    title = clean_text(article.title)
    body = clean_text(article.body)
    full_text = f"{title} {body}"

    classifier = get_classifier()
    t1 = _time.perf_counter()
    classification = classifier.classify(full_text)
    t2 = _time.perf_counter()
    logger.info(f"BETO classify: {t2 - t1:.2f}s")

    published_at = _publication_reference(article, full_text)

    warnings: list[str] = []

    if not classification.is_event:
        return EventResponse(
            is_event=False,
            confidence=round(classification.confidence, 4),
            warnings=warnings,
        )

    t3 = _time.perf_counter()
    refined = refine(title, body, published_at)
    t4 = _time.perf_counter()
    logger.info(f"OpenAI refine: {t4 - t3:.2f}s | Total so far: {t4 - t0:.2f}s")

    fields = refined or extract_all(full_text, reference_date=published_at)
    # Keep uncertain detections for review but do not populate public dates.
    schedule = source_schedule(
        full_text,
        published_at.date() if published_at else None,
        proposed=refined["dates"] if refined else None,
        quote=refined.get("evidence") if refined else None,
    )
    dates = list(schedule.dates) if schedule else []
    if not dates:
        warnings.append("Fecha pendiente de revisión: no coincide con una fecha verificable de la fuente")
    elif published_at and dates[-1] < published_at.date():
        warnings.append("Evento anterior a la publicación; no mostrar como próximo")

    if not fields["event_name"]:
        warnings.append("No se pudo extraer nombre del evento")

    start_time, end_time = extract_times(schedule.date_context) if schedule else (None, None)
    if refined:
        start_time = start_time if start_time == refined["start_time"] else None
        end_time = end_time if end_time == refined["end_time"] else None
    venue = fields["venue"]
    if not venue:
        warnings.append("No se pudo extraer lugar del evento")
    elif venue.casefold() not in full_text.casefold():
        venue = None
        warnings.append("Lugar pendiente de revisión: no aparece literalmente en la fuente")

    return EventResponse(
        is_event=True,
        confidence=round(classification.confidence, 4),
        event_name=fields["event_name"],
        description=fields.get("description"),
        city=fields["city"],
        venue=venue,
        dates=dates,
        start_date=dates[0] if dates else None,
        end_date=dates[-1] if len(dates) > 1 else None,
        start_time=start_time,
        end_time=end_time,
        admission=fields["admission"],
        organizer=fields["organizer"],
        event_type=fields["event_type"],
        evidence=schedule.evidence if schedule else None,
        date_verified=bool(dates) and (not published_at or dates[-1] >= published_at.date()),
        warnings=warnings,
    )
