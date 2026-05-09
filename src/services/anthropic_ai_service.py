"""Anthropic Claude API integration via stdlib urllib.

Drop-in alternative to the local Ollama backend. No new Python dependencies —
the standard-library ``urllib`` is sufficient to call the Anthropic Messages API.

Enable with:
    AI_BACKEND=anthropic
    ANTHROPIC_API_KEY=sk-ant-...
    ANTHROPIC_MODEL=claude-opus-4-7   # optional, this is the default
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src import config
from src.domain.errors import LocalAiUnavailableError, ValidationError
from src.infrastructure.logging_utils import get_logger
from src.services.local_ai_service import LocalAiResponse

log = get_logger(__name__)

_API_URL = "https://api.anthropic.com/v1/messages"
_API_VERSION = "2023-06-01"

# Output token caps.  Most workflow tasks fit comfortably in 4 096 tokens;
# document-analysis tasks that receive large JSON contexts may produce more.
_DEFAULT_MAX_TOKENS = 4096
_DOCUMENT_MAX_TOKENS = 8192


def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    num_ctx: int = 16384,
) -> LocalAiResponse:
    """Send a chat request to the Anthropic Messages API.

    ``num_ctx`` is accepted for call-signature compatibility with
    ``local_ai_service.chat`` (it is the Ollama KV-cache hint).  For
    Anthropic we use it only to decide the ``max_tokens`` budget: a larger
    context hint means the caller is sending a long document, so we give the
    model more room to produce a detailed response.

    The first message with ``role="system"`` is extracted and sent as the
    ``system`` top-level field, which is the correct Anthropic format.
    """
    api_key = config.settings.anthropic_api_key
    if not api_key:
        raise LocalAiUnavailableError(
            "Anthropic API key not set. "
            "Add ANTHROPIC_API_KEY=sk-ant-... to your environment.",
            {"model": config.settings.anthropic_model},
        )
    if not messages:
        raise ValidationError(
            "At least one message is required.", {"field": "messages"}
        )

    selected_model = model or config.settings.anthropic_model

    # Anthropic requires system prompt as a top-level field, not inside messages.
    system: str | None = None
    user_messages: list[dict[str, str]] = []
    for msg in messages:
        if msg.get("role") == "system":
            system = msg["content"]
        else:
            user_messages.append(msg)

    if not user_messages:
        raise ValidationError(
            "At least one non-system message is required.", {"field": "messages"}
        )

    # Give document-heavy requests a larger output budget.
    max_tokens = _DOCUMENT_MAX_TOKENS if num_ctx > 16384 else _DEFAULT_MAX_TOKENS

    payload: dict[str, Any] = {
        "model": selected_model,
        "max_tokens": max_tokens,
        "messages": user_messages,
        "temperature": temperature,
    }
    if system:
        payload["system"] = system

    data = json.dumps(payload).encode("utf-8")
    req = Request(
        _API_URL,
        data=data,
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": _API_VERSION,
        },
        method="POST",
    )

    timeout = config.settings.local_ai_timeout_seconds
    try:
        with urlopen(req, timeout=timeout) as response:  # noqa: S310
            raw_body = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise LocalAiUnavailableError(
            f"Anthropic API returned HTTP {exc.code}.",
            {"url": _API_URL, "detail": detail},
        ) from exc
    except (TimeoutError, URLError, OSError) as exc:
        raise LocalAiUnavailableError(
            "Anthropic API is not reachable. Check your internet connection.",
            {"url": _API_URL, "model": selected_model},
        ) from exc

    try:
        response_json: dict[str, Any] = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise LocalAiUnavailableError(
            "Anthropic API returned invalid JSON.", {"url": _API_URL}
        ) from exc

    # Concatenate all text blocks from the response content array.
    content_blocks = response_json.get("content") or []
    text_parts = [
        block.get("text", "")
        for block in content_blocks
        if block.get("type") == "text"
    ]
    content = " ".join(text_parts).strip()

    if not content:
        raise LocalAiUnavailableError(
            "Anthropic API returned an empty response.", {"model": selected_model}
        )

    # The API echoes the resolved model ID (e.g. "claude-opus-4-7-20260101").
    actual_model = response_json.get("model", selected_model)
    log.info("anthropic_chat", extra={"model": actual_model})
    return LocalAiResponse(model=actual_model, content=content, raw=response_json)
