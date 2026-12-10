from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app import pipeline
from app.api import app
from app.classifier import ClassificationResult
from app.date_validation import source_schedule
from app.extractor import extract_all
from app.schemas import ArticleRequest


CONCERT = "La presentación se llevará a cabo el próximo jueves 10 de diciembre a las 18:00 horas en Casa Chihuahua."
FAIR = (
    "El programa para este jueves, 28 de mayo, de la Décima Edición de la Feria "
    "del Libro de la Frontera (Felif) 2026 contiene presentaciones editoriales."
)


@pytest.fixture(autouse=True)
def isolate_date_logic(monkeypatch):
    class Classifier:
        def classify(self, _):
            return ClassificationResult(True, .95)

    monkeypatch.setattr(pipeline, "get_classifier", Classifier)
    monkeypatch.setattr(pipeline, "refine", lambda *_: None)


def test_concert_has_local_date_time_and_evidence():
    response = TestClient(app).post("/get-event", json={
        "title": "Concierto navideño",
        "body": CONCERT,
        "published_at": "2026-12-10T02:00:00Z",
    })
    assert response.status_code == 200
    result = response.json()
    assert result["start_date"] == "2026-12-10"
    assert result["start_time"] == "18:00:00"
    assert result["date_verified"] is True
    assert result["evidence"] in CONCERT


def test_fair_keeps_the_source_year_not_next_year():
    result = pipeline.process_article(ArticleRequest(
        title="Feria del Libro de la Frontera", body=FAIR, date="2026-05-28",
    ))
    assert result.start_date == date(2026, 5, 28)
    assert result.start_date < date(2026, 12, 10)


@pytest.mark.parametrize(("body", "day", "invented"), [
    (CONCERT, "2026-12-09", date(2027, 12, 10)),
    (FAIR, "2026-05-28", date(2027, 5, 28)),
])
def test_hallucinated_year_goes_to_review(monkeypatch, body, day, invented):
    monkeypatch.setattr(pipeline, "refine", lambda *_: {
        **extract_all(body), "dates": [invented], "evidence": body,
    })
    result = pipeline.process_article(ArticleRequest(title="Evento", body=body, date=day))
    assert result.is_event and not result.date_verified
    assert result.start_date is None and result.dates == []


def test_truncated_quote_cannot_remove_a_source_year():
    assert source_schedule("jueves 10 de diciembre de 2026", date(2027, 12, 9),
                           [date(2027, 12, 10)], "10 de diciembre") is None


@pytest.mark.parametrize("body", [
    "Viernes 10 de diciembre de 2026",
    "10 de diciembre de 2026 o 11 de diciembre de 2026",
    "El evento será el 9 de enero",
    "El evento se anunció para el 3 de marzo",
])
def test_conflict_multiple_dates_or_year_boundary_stay_pending(body):
    assert source_schedule(body, date(2026, 12, 8)) is None


def test_explicit_old_year_never_moves_and_requires_review():
    result = pipeline.process_article(ArticleRequest(
        title="Feria del Libro", body="Programa del 22 al 31 de mayo de 2026.",
        date="2026-12-10",
    ))
    assert result.start_date == date(2026, 5, 22)
    assert result.end_date == date(2026, 5, 31)
    assert not result.date_verified


def test_juarez_timezone_is_used_at_utc_year_boundary():
    result = pipeline.process_article(ArticleRequest(
        title="Concierto en Ciudad Juárez",
        body="Concierto el jueves 31 de diciembre a las 20:00 horas.",
        published_at="2027-01-01T06:30:00Z",
    ))
    assert result.start_date == date(2026, 12, 31)
    assert result.start_time == time(20)
