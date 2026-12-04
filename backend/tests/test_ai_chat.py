import json
from io import BytesIO
from urllib.error import HTTPError

import pytest
from fastapi.testclient import TestClient

from app.api.routes import ai_chat
from app.auth.dependencies import get_current_user
from app.main import app


@pytest.fixture
def client():
    app.dependency_overrides[get_current_user] = lambda: None
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_current_user)


def test_chat_returns_model_reply_with_recent_context(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    def provider(request, timeout):
        assert request.get_header("Authorization") == "Bearer test-key"
        messages = json.loads(request.data)["messages"]
        assert messages[-2:] == [
            {"role": "assistant", "content": "Which crop?"},
            {"role": "user", "content": "Tomato"},
        ]
        return BytesIO(b'{"choices":[{"message":{"content":"Describe the leaf spots."}}]}')

    monkeypatch.setattr(ai_chat, "urlopen", provider)
    response = client.post("/api/v1/ai-chat/message", json={
        "message": " Tomato ",
        "history": [{"role": "assistant", "content": "Which crop?"}],
    })

    assert response.status_code == 200
    assert response.json() == {"reply": "Describe the leaf spots."}


def test_chat_reports_missing_configuration(client, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    response = client.post("/api/v1/ai-chat/message", json={"message": "Hi"})

    assert response.status_code == 503
    assert "Groq API key" in response.json()["detail"]


def test_chat_reports_provider_rate_limit(client, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    def provider(request, timeout):
        raise HTTPError(request.full_url, 429, "Rate limited", {}, None)

    monkeypatch.setattr(ai_chat, "urlopen", provider)
    assert client.post("/api/v1/ai-chat/message", json={"message": "Hi"}).status_code == 429
