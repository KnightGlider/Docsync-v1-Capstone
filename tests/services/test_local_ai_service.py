"""Tests for optional Ollama/Gemma local AI integration."""

from __future__ import annotations

import json
from dataclasses import replace
from urllib.error import URLError

import pytest

from src import config
from src.domain.errors import LocalAiUnavailableError, ValidationError
from src.services import local_ai_service


class _FakeResponse:
    def __init__(self, payload: dict):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def _enable_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        config,
        "settings",
        replace(
            config.settings,
            local_ai_enabled=True,
            local_ai_base_url="http://localhost:11434",
            local_ai_model="gemma3:4b",
            local_ai_timeout_seconds=5,
        ),
    )


def test_status_disabled_without_network(monkeypatch):
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )

    status = local_ai_service.check_status()

    assert not status.enabled
    assert not status.available
    assert "disabled" in status.message.lower()


def test_status_ready_when_model_installed(monkeypatch):
    _enable_ai(monkeypatch)

    def fake_urlopen(req, timeout):  # noqa: ARG001
        assert req.full_url == "http://localhost:11434/api/tags"
        return _FakeResponse({"models": [{"name": "gemma3:4b"}]})

    monkeypatch.setattr(local_ai_service, "urlopen", fake_urlopen)

    status = local_ai_service.check_status()

    assert status.enabled
    assert status.available
    assert status.installed_models == ["gemma3:4b"]


def test_status_reports_missing_model(monkeypatch):
    _enable_ai(monkeypatch)

    def fake_urlopen(req, timeout):  # noqa: ARG001
        return _FakeResponse({"models": [{"name": "llama3.2"}]})

    monkeypatch.setattr(local_ai_service, "urlopen", fake_urlopen)

    status = local_ai_service.check_status()

    assert status.enabled
    assert not status.available
    assert "not installed" in status.message


def test_chat_posts_non_streaming_payload(monkeypatch):
    _enable_ai(monkeypatch)
    seen: dict = {"urls": []}

    def fake_urlopen(req, timeout):  # noqa: ARG001
        seen["urls"].append(req.full_url)
        if req.full_url == "http://localhost:11434/api/tags":
            return _FakeResponse({"models": [{"name": "gemma3:4b"}]})
        assert req.full_url == "http://localhost:11434/api/chat"
        seen["payload"] = json.loads(req.data.decode("utf-8"))
        return _FakeResponse(
            {"message": {"role": "assistant", "content": "Use the audit log."}}
        )

    monkeypatch.setattr(local_ai_service, "urlopen", fake_urlopen)

    response = local_ai_service.chat(
        [{"role": "user", "content": "Summarise risk"}],
        temperature=0.1,
    )

    assert response.content == "Use the audit log."
    assert seen["urls"] == [
        "http://localhost:11434/api/tags",
        "http://localhost:11434/api/chat",
    ]
    assert seen["payload"]["model"] == "gemma3:4b"
    assert seen["payload"]["stream"] is False
    assert seen["payload"]["options"]["temperature"] == 0.1


def test_chat_validates_messages(monkeypatch):
    _enable_ai(monkeypatch)

    with pytest.raises(ValidationError):
        local_ai_service.chat([])


def test_chat_wraps_connection_errors(monkeypatch):
    _enable_ai(monkeypatch)

    def fake_urlopen(req, timeout):  # noqa: ARG001
        raise URLError("offline")

    monkeypatch.setattr(local_ai_service, "urlopen", fake_urlopen)

    with pytest.raises(LocalAiUnavailableError):
        local_ai_service.chat([{"role": "user", "content": "hello"}])
