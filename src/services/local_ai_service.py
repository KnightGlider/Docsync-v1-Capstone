"""Optional local AI integration via Ollama.

Gemma 3 runs outside the app in Ollama. This service keeps DocSync offline-first
and dependency-light: it talks to the local Ollama HTTP API with the Python
standard library and raises an AppError if the local sidecar is unavailable.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

from src import config
from src.domain.errors import LocalAiUnavailableError, ValidationError
from src.infrastructure.logging_utils import get_logger

log = get_logger(__name__)


@dataclass(frozen=True)
class LocalAiStatus:
    enabled: bool
    available: bool
    base_url: str
    model: str
    installed_models: list[str]
    message: str


@dataclass(frozen=True)
class LocalAiResponse:
    model: str
    content: str
    raw: dict[str, Any]


def _base_url() -> str:
    return config.settings.local_ai_base_url.rstrip("/") + "/"


def _request_json(
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    timeout: float | None = None,
) -> dict[str, Any]:
    timeout_s = timeout or config.settings.local_ai_timeout_seconds
    url = urljoin(_base_url(), path.lstrip("/"))
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    try:
        with urlopen(req, timeout=timeout_s) as response:  # noqa: S310
            raw = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise LocalAiUnavailableError(
            f"Ollama returned HTTP {exc.code}.",
            {"url": url, "detail": detail},
        ) from exc
    except (TimeoutError, URLError, OSError) as exc:
        raise LocalAiUnavailableError(
            "Local AI is not reachable. Start Ollama and pull the configured model.",
            {"url": url, "model": config.settings.local_ai_model},
        ) from exc

    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError as exc:
        raise LocalAiUnavailableError(
            "Ollama returned invalid JSON.", {"url": url}
        ) from exc


def _gemini_status() -> LocalAiStatus:
    """Return Gemini API readiness without making a network call."""
    api_key = config.settings.gemini_api_key
    model = config.settings.gemini_model
    if not api_key:
        return LocalAiStatus(
            enabled=True,
            available=False,
            base_url="https://generativelanguage.googleapis.com",
            model=model,
            installed_models=[],
            message=(
                "Gemini API key not set. "
                "Add GEMINI_API_KEY=AIza... to your environment "
                "(free key from aistudio.google.com)."
            ),
        )
    return LocalAiStatus(
        enabled=True,
        available=True,
        base_url="https://generativelanguage.googleapis.com",
        model=model,
        installed_models=[],
        message="Gemini API is ready.",
    )


def _anthropic_status() -> LocalAiStatus:
    """Return Anthropic API readiness without making a network call."""
    api_key = config.settings.anthropic_api_key
    model = config.settings.anthropic_model
    if not api_key:
        return LocalAiStatus(
            enabled=True,
            available=False,
            base_url="https://api.anthropic.com",
            model=model,
            installed_models=[],
            message=(
                "Anthropic API key not set. "
                "Add ANTHROPIC_API_KEY=sk-ant-... to your environment."
            ),
        )
    return LocalAiStatus(
        enabled=True,
        available=True,
        base_url="https://api.anthropic.com",
        model=model,
        installed_models=[],
        message="Claude API is ready.",
    )


def check_status() -> LocalAiStatus:
    """Return AI backend reachability and model availability without raising."""
    if config.settings.ai_backend == "gemini":
        return _gemini_status()
    if config.settings.ai_backend == "anthropic":
        return _anthropic_status()

    if not config.settings.local_ai_enabled:
        return LocalAiStatus(
            enabled=False,
            available=False,
            base_url=config.settings.local_ai_base_url,
            model=config.settings.local_ai_model,
            installed_models=[],
            message="Local AI is disabled. Set LOCAL_AI_ENABLED=true to use it.",
        )

    try:
        payload = _request_json("/api/tags", timeout=5)
    except LocalAiUnavailableError as exc:
        return LocalAiStatus(
            enabled=True,
            available=False,
            base_url=config.settings.local_ai_base_url,
            model=config.settings.local_ai_model,
            installed_models=[],
            message=exc.message,
        )

    installed = sorted(
        str(model.get("name"))
        for model in payload.get("models", [])
        if model.get("name")
    )
    wanted = config.settings.local_ai_model
    # Ollama stores models with full quantisation tags (e.g. gemma3:12b-it-q4_K_M).
    # Accept an exact match OR any installed name that starts with the configured
    # name (prefix match), so "gemma3:12b" finds "gemma3:12b-it-q4_K_M".
    matched = wanted if wanted in installed else next(
        (name for name in installed if name.startswith(wanted)), None
    )
    if matched is None:
        return LocalAiStatus(
            enabled=True,
            available=False,
            base_url=config.settings.local_ai_base_url,
            model=wanted,
            installed_models=installed,
            message=f"Model {wanted!r} is not installed in Ollama.",
        )
    return LocalAiStatus(
        enabled=True,
        available=True,
        base_url=config.settings.local_ai_base_url,
        model=matched,
        installed_models=installed,
        message="Local AI is ready.",
    )


def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    num_ctx: int = 16384,
) -> LocalAiResponse:
    """Send a chat request to the configured AI backend (Ollama or Anthropic).

    ``num_ctx`` sets the Ollama KV-cache context window.  It is passed through
    to ``anthropic_ai_service.chat`` for signature compatibility where it
    influences the ``max_tokens`` budget instead.
    """
    if config.settings.ai_backend == "gemini":
        from src.services import gemini_ai_service  # noqa: PLC0415

        return gemini_ai_service.chat(
            messages, temperature=temperature, num_ctx=num_ctx
        )
    if config.settings.ai_backend == "anthropic":
        from src.services import anthropic_ai_service  # noqa: PLC0415

        return anthropic_ai_service.chat(
            messages, temperature=temperature, num_ctx=num_ctx
        )

    if not config.settings.local_ai_enabled:
        raise LocalAiUnavailableError(
            "Local AI is disabled. Set LOCAL_AI_ENABLED=true to use it.",
            {"model": config.settings.local_ai_model},
        )
    if not messages:
        raise ValidationError("At least one message is required.", {"field": "messages"})
    configured = model or config.settings.local_ai_model
    # Resolve prefix-matched full model name (e.g. gemma3:12b → gemma3:12b-it-q4_K_M)
    # so Ollama doesn't reject the request with "model not found".
    status = check_status()
    selected_model = status.model if status.available else configured
    payload = {
        "model": selected_model,
        "messages": messages,
        "stream": False,
        "options": {"temperature": temperature, "num_ctx": num_ctx},
    }
    response = _request_json("/api/chat", payload)
    message = response.get("message") or {}
    content = str(message.get("content") or "").strip()
    if not content:
        raise LocalAiUnavailableError(
            "Ollama returned an empty response.", {"model": selected_model}
        )
    log.info("local_ai_chat", extra={"model": selected_model})
    return LocalAiResponse(model=selected_model, content=content, raw=response)


def chat_stream(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    num_ctx: int = 16384,
) -> Any:
    """Stream a chat response from local Ollama.

    Yields text chunks as Ollama produces them. Raises LocalAiUnavailableError
    on connection failures or Ollama absence — callers should wrap in try/except
    and fall back to a "Local AI unavailable" message.

    Only supports local Ollama (config.settings.ai_backend == "ollama").
    For Gemini or Anthropic, fall back to blocking chat() instead.
    """
    from typing import Iterator  # noqa: PLC0415

    if config.settings.ai_backend != "ollama":
        raise LocalAiUnavailableError(
            "Streaming is only supported for local Ollama. "
            "Use blocking chat() for Gemini/Anthropic backends.",
            {"backend": config.settings.ai_backend},
        )
    if not config.settings.local_ai_enabled:
        raise LocalAiUnavailableError(
            "Local AI is disabled. Set LOCAL_AI_ENABLED=true to use it.",
            {"model": config.settings.local_ai_model},
        )
    if not messages:
        raise ValidationError("At least one message is required.", {"field": "messages"})

    configured = model or config.settings.local_ai_model
    status = check_status()
    selected_model = status.model if status.available else configured
    payload = {
        "model": selected_model,
        "messages": messages,
        "stream": True,
        "options": {"temperature": temperature, "num_ctx": num_ctx},
    }
    timeout_s = config.settings.local_ai_timeout_seconds
    url = urljoin(_base_url(), "/api/chat".lstrip("/"))
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        response = urlopen(req, timeout=timeout_s)  # noqa: S310
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise LocalAiUnavailableError(
            f"Ollama returned HTTP {exc.code}.",
            {"url": url, "detail": detail},
        ) from exc
    except (TimeoutError, URLError, OSError) as exc:
        raise LocalAiUnavailableError(
            "Local AI is not reachable. Start Ollama and pull the configured model.",
            {"url": url, "model": selected_model},
        ) from exc

    def _stream_lines() -> Iterator[str]:
        try:
            for line in response:
                if not line:
                    continue
                try:
                    chunk = json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue
                text = chunk.get("message", {}).get("content", "")
                if text:
                    yield text
                if chunk.get("done"):
                    break
        finally:
            response.close()

    return _stream_lines()
