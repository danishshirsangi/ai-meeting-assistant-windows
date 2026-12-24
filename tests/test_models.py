from types import SimpleNamespace
from core import providers
from core.prompts import build_messages


def test_paginated_gemini(monkeypatch):
    pages = [
        {"models": [{"name": "models/test", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/other", "supportedGenerationMethods": ["embedContent"]}],
         "nextPageToken": "page-2"},
        {"models": [{"name": "models/test2", "supportedGenerationMethods": ["generateContent"]}]},
    ]
    def get(url, **kwargs):
        assert kwargs["headers"]["x-goog-api-key"] == "dummy"
        assert "dummy" not in url and not kwargs["allow_redirects"]
        if len(pages) == 1:
            assert kwargs["params"]["pageToken"] == "page-2"
        return SimpleNamespace(status_code=200, json=pages.pop(0).copy)
    monkeypatch.setattr(providers.requests, "get", get)
    assert providers.fetch_models("GEMINI", "dummy") == ["test", "test2"]


def test_catalog_filter(monkeypatch):
    records = [{"id": name} for name in ("text-model", "audio-test", "text-model", "image-x", "embed-1")]
    monkeypatch.setattr(providers.requests, "get", lambda *a, **kw: SimpleNamespace(
        status_code=200, json=lambda: {"data": records}))
    for provider in providers.PROVIDERS:
        if provider != "GEMINI":
            assert providers.fetch_models(provider, "test") == ["text-model"]


def test_gcp_follow_ups():
    first = "How do I deduplicate Pub/Sub events in BigQuery?"
    history = [{"role":"user", "content": first}]
    for question in [first, "How would you handle a replay?"]:
        prompt = build_messages(question, [], history)[0]["content"]
        assert "GCP DATA ENGINEERING" in prompt
        assert "GoogleSQL" in prompt
        assert "smallest runnable solution" in prompt
    assert "GCP DATA ENGINEERING" not in build_messages("Explain a Python generator", [], history)[0]["content"]
