import pytest
from fastapi.testclient import TestClient

from app import api


def test_health_is_available_after_classifier_warmup(monkeypatch):
    seen = []

    class Classifier:
        def classify(self, text):
            seen.append(text)

    monkeypatch.setattr(api, "get_classifier", Classifier)
    with TestClient(api.app) as client:
        assert seen
        assert client.get("/health").json() == {"status": "ok"}


def test_bad_classifier_prevents_service_startup(monkeypatch):
    def missing_model():
        raise FileNotFoundError("test model unavailable")

    monkeypatch.setattr(api, "get_classifier", missing_model)
    with pytest.raises(FileNotFoundError, match="test model unavailable"):
        with TestClient(api.app):
            pytest.fail("API must not accept work when the classifier cannot load")
