"""Google Gemini API integration via stdlib urllib.

Free-tier alternative to Ollama.  Gemini 2.0 Flash is free on Google AI Studio
with generous rate limits — ideal for a capstone demo.

Enable with:
    AI_BACKEND=gemini
    GEMINI_API_KEY=AIza...           # from aistudio.google.com
    GEMINI_MODEL=gemini-2.0-flash    # optional, this is the default
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from src import config
from src.domain.errors import LocalAiUnavailableError, ValidationError
from src.infrastructure.logging_utils import get_logger
from src.services.local_ai_service import LocalAiResponse

log = get_logger(__name__)

_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

# Output token caps.
_DEFAULT_MAX_TOKENS = 4096
_DOCUMENT_MAX_TOKENS = 8192


def chat(
    messages: list[dict[str, str]],
    *,
    model: str | None = None,
    temperature: float = 0.2,
    num_ctx: int = 16384,
) -> LocalAiResponse:
    """Send a chat request to the Gemini generateContent API.

    Converts the Ollama-style messages list (role/content dicts including an
    optional ``system`` role) into the Gemini ``contents`` + ``systemInstruction``
    format.  ``num_ctx`` is accepted for call-signature compatibility and used
    only to decide the ``maxOutputTokens`` budget.
    """
    api_key = config.settings.gemini_api_key
    if not api_key:
        raise LocalAiUnavailableError(
            "Gemini API key not set. "
            "Add GEMINI_API_KEY=AIza... to your environment "
            "(free key from aistudio.google.com).",
            {"model": config.settings.gemini_model},
        )
    if not messages:
        raise ValidationError(
            "At least one message is required.", {"field": "messages"}
        )

    selected_model = model or config.settings.gemini_model

    # Split system prompt out; Gemini uses a separate top-level field for it.
    system_text: str | None = None
    contents: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role", "user")
        text = msg.get("content", "")
        if role == "system":
            system_text = text
        else:
            # Gemini uses "model" for the assistant role; "user" stays "user".
            gemini_role = "model" if role == "assistant" else "user"
            contents.append({"role": gemini_role, "parts": [{"text": text}]})

    if not contents:
        raise ValidationError(
            "At least one non-system message is required.", {"field": "messages"}
        )

    max_tokens = _DOCUMENT_MAX_TOKENS if num_ctx > 16384 else _DEFAULT_MAX_TOKENS

    payload: dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }
    if system_text:
        payload["systemInstruction"] = {"parts": [{"text": system_text}]}

    url = f"{_BASE_URL}/{selected_model}:generateContent?{urlencode({'key': api_key})}"
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    timeout = config.settings.local_ai_timeout_seconds
    try:
        with urlopen(req, timeout=timeout) as response:  # noqa: S310
            raw_body = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        # Surface Gemini's error message so the user can diagnose the issue.
        try:
            err_msg = json.loads(detail).get("error", {}).get("message", detail)
        except (json.JSONDecodeError, AttributeError):
            err_msg = detail
        raise LocalAiUnavailableError(
            f"Gemini API returned HTTP {exc.code}: {err_msg[:300]}",
            {"url": url, "detail": detail},
        ) from exc
    except (TimeoutError, URLError, OSError) as exc:
        raise LocalAiUnavailableError(
            "Gemini API is not reachable. Check your internet connection.",
            {"url": url, "model": selected_model},
        ) from exc

    try:
        response_json: dict[str, Any] = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise LocalAiUnavailableError(
            "Gemini API returned invalid JSON.", {"url": url}
        ) from exc

    # Extract text from the first candidate's content parts.
    candidates = response_json.get("candidates") or []
    if not candidates:
        # Surface the block reason if Gemini refused the request.
        block = response_json.get("promptFeedback", {}).get("blockReason", "")
        raise LocalAiUnavailableError(
            f"Gemini returned no candidates. {('Block reason: ' + block) if block else ''}".strip(),
            {"model": selected_model},
        )

    parts = candidates[0].get("content", {}).get("parts") or []
    text_parts = [p.get("text", "") for p in parts if "text" in p]
    content = " ".join(text_parts).strip()

    if not content:
        raise LocalAiUnavailableError(
            "Gemini returned an empty response.", {"model": selected_model}
        )

    # modelVersion echoes the resolved model (e.g. "gemini-2.0-flash-001").
    actual_model = response_json.get("modelVersion", selected_model)
    log.info("gemini_chat", extra={"model": actual_model})
    return LocalAiResponse(model=actual_model, content=content, raw=response_json)
