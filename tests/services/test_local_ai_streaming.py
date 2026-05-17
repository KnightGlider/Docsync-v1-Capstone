"""Tests for local_ai_service.chat_stream."""
from __future__ import annotations

import json
import pytest
from unittest.mock import patch, MagicMock, Mock
from urllib.error import URLError

from src.services import local_ai_service
from src import config


def _make_response(chunks: list[dict]) -> MagicMock:
    """Create a mock HTTP response that yields NDJSON chunks."""
    lines = [json.dumps(c).encode() for c in chunks]
    mock_resp = MagicMock()
    mock_resp.__enter__ = lambda s: s
    mock_resp.__exit__ = MagicMock(return_value=False)
    mock_resp.__iter__ = lambda s: iter(lines)
    mock_resp.close = MagicMock()
    return mock_resp


def test_chat_stream_yields_chunks(monkeypatch):
    """Stream yields message.content chunks in order."""
    chunks = [
        {"message": {"content": "Hello"}, "done": False},
        {"message": {"content": " world"}, "done": True},
    ]
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=True,
        local_ai_base_url="http://localhost:11434",
        local_ai_timeout_seconds=60.0,
        local_ai_model="test",
    ))
    with patch("src.services.local_ai_service.urlopen", return_value=_make_response(chunks)):
        with patch.object(local_ai_service, "check_status") as mock_status:
            mock_status.return_value = Mock(model="test", available=True)
            result = list(local_ai_service.chat_stream(
                [{"role": "user", "content": "test"}],
                model="test",
            ))
    assert result == ["Hello", " world"]


def test_chat_stream_stops_on_done(monkeypatch):
    """Stream stops immediately on done:true, ignoring further chunks."""
    chunks = [
        {"message": {"content": "A"}, "done": True},
        {"message": {"content": "B"}, "done": False},
    ]
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=True,
        local_ai_base_url="http://localhost:11434",
        local_ai_timeout_seconds=60.0,
        local_ai_model="test",
    ))
    with patch("src.services.local_ai_service.urlopen", return_value=_make_response(chunks)):
        with patch.object(local_ai_service, "check_status") as mock_status:
            mock_status.return_value = Mock(model="test", available=True)
            result = list(local_ai_service.chat_stream(
                [{"role": "user", "content": "test"}],
                model="test",
            ))
    assert result == ["A"]


def test_chat_stream_handles_invalid_json_line(monkeypatch):
    """Invalid JSON lines are skipped; valid lines continue."""
    mock_resp = MagicMock()
    mock_resp.__enter__ = lambda s: s
    mock_resp.__exit__ = MagicMock(return_value=False)
    mock_resp.__iter__ = lambda s: iter([
        b"not valid json",
        json.dumps({"message": {"content": "ok"}, "done": True}).encode(),
    ])
    mock_resp.close = MagicMock()
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=True,
        local_ai_base_url="http://localhost:11434",
        local_ai_timeout_seconds=60.0,
        local_ai_model="test",
    ))
    with patch("src.services.local_ai_service.urlopen", return_value=mock_resp):
        with patch.object(local_ai_service, "check_status") as mock_status:
            mock_status.return_value = Mock(model="test", available=True)
            result = list(local_ai_service.chat_stream(
                [{"role": "user", "content": "test"}],
                model="test",
            ))
    assert result == ["ok"]


def test_chat_stream_propagates_http_error(monkeypatch):
    """URLError during streaming is propagated to caller."""
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=True,
        local_ai_base_url="http://localhost:11434",
        local_ai_timeout_seconds=60.0,
        local_ai_model="test",
    ))
    with patch("urllib.request.urlopen", side_effect=URLError("connection refused")):
        with patch.object(local_ai_service, "check_status") as mock_status:
            mock_status.return_value = Mock(model="test", available=True)
            with pytest.raises(local_ai_service.LocalAiUnavailableError):
                list(local_ai_service.chat_stream(
                    [{"role": "user", "content": "test"}],
                    model="test",
                ))


def test_chat_stream_requires_ollama_backend(monkeypatch):
    """chat_stream only works with ai_backend='ollama'; rejects Gemini/Anthropic."""
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="gemini",
        local_ai_enabled=True,
    ))
    with pytest.raises(local_ai_service.LocalAiUnavailableError) as exc_info:
        list(local_ai_service.chat_stream(
            [{"role": "user", "content": "test"}],
        ))
    assert "streaming" in str(exc_info.value).lower()
    assert "ollama" in str(exc_info.value).lower()


def test_chat_stream_requires_local_ai_enabled(monkeypatch):
    """chat_stream raises if LOCAL_AI_ENABLED=false."""
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=False,
    ))
    with pytest.raises(local_ai_service.LocalAiUnavailableError) as exc_info:
        list(local_ai_service.chat_stream(
            [{"role": "user", "content": "test"}],
        ))
    assert "disabled" in str(exc_info.value).lower()


def test_chat_stream_requires_messages(monkeypatch):
    """chat_stream raises if messages list is empty."""
    from src.domain.errors import ValidationError
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=True,
    ))
    with pytest.raises(ValidationError):
        list(local_ai_service.chat_stream([]))


def test_chat_stream_empty_content_chunks_ignored(monkeypatch):
    """Chunks with empty message.content are not yielded."""
    chunks = [
        {"message": {"content": "Hello"}, "done": False},
        {"message": {"content": ""}, "done": False},
        {"message": {"content": " world"}, "done": True},
    ]
    monkeypatch.setattr(config, "settings", Mock(
        ai_backend="ollama",
        local_ai_enabled=True,
        local_ai_base_url="http://localhost:11434",
        local_ai_timeout_seconds=60.0,
        local_ai_model="test",
    ))
    with patch("src.services.local_ai_service.urlopen", return_value=_make_response(chunks)):
        with patch.object(local_ai_service, "check_status") as mock_status:
            mock_status.return_value = Mock(model="test", available=True)
            result = list(local_ai_service.chat_stream(
                [{"role": "user", "content": "test"}],
                model="test",
            ))
    assert result == ["Hello", " world"]
