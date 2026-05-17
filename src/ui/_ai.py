"""Shared Streamlit controls for draft-only local AI helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
import time

import streamlit as st

from src import config
from src.domain.errors import AppError
from src.services import ai_workflow_service, local_ai_service

from typing import Iterator


def setup_commands() -> None:
    """Show Ollama local-AI setup commands."""
    st.code(
        """winget install Ollama.Ollama
$ollama = "$env:LOCALAPPDATA\\Programs\\Ollama\\ollama.exe"
& $ollama pull gemma4:e4b
# Fallback for lower-spec machines:
# & $ollama pull gemma3:4b
& $ollama list

# Run from the DocSync Scheduler project root:
$env:LOCAL_AI_ENABLED = "true"
$env:LOCAL_AI_MODEL = "gemma4:e4b"
python -m streamlit run app.py""",
        language="powershell",
    )


def anthropic_setup_commands() -> None:
    """Show Anthropic Claude API setup commands."""
    st.code(
        """# Set these environment variables before running the app:
$env:AI_BACKEND = "anthropic"
$env:ANTHROPIC_API_KEY = "sk-ant-..."   # your Anthropic API key

# Optional: override the model (default is claude-opus-4-7)
# $env:ANTHROPIC_MODEL = "claude-haiku-4-5"

# Then start the app:
python -m streamlit run app.py""",
        language="powershell",
    )


def gemini_setup_commands() -> None:
    """Show Google Gemini API setup commands."""
    st.code(
        """# Free API key from: https://aistudio.google.com/app/apikey
$env:AI_BACKEND = "gemini"
$env:GEMINI_API_KEY = "AIza..."   # your Gemini API key

# Optional: override the model (default is gemini-1.5-flash, free tier)
# $env:GEMINI_MODEL = "gemini-2.0-flash"

# Then start the app:
python -m streamlit run app.py""",
        language="powershell",
    )


def _clear_panel_state(key: str) -> None:
    """Remove AI panel draft state after a successful save."""
    for k in list(st.session_state.keys()):
        if k.startswith(key) and k != key:
            del st.session_state[k]


def _cached_ai_status():
    """Check AI backend status at most once per 30 seconds per session.

    Avoids expensive HTTP calls to Ollama on every Streamlit rerun.
    """
    now = time.monotonic()
    cache_key = "_ai_status_cache"
    cache_ts_key = "_ai_status_ts"
    if now - st.session_state.get(cache_ts_key, 0) < 30:
        return st.session_state.get(cache_key)
    result = local_ai_service.check_status()
    st.session_state[cache_key] = result
    st.session_state[cache_ts_key] = now
    return result


def _active_model_name() -> str:
    """Return the display name of whichever AI model is currently configured."""
    if config.settings.ai_backend == "gemini":
        return config.settings.gemini_model
    if config.settings.ai_backend == "anthropic":
        return config.settings.anthropic_model
    return config.settings.local_ai_model


def render_ai_status(compact: bool = True) -> bool:
    """Show AI backend readiness and setup guidance. Returns True if ready."""
    status = _cached_ai_status()
    backend = config.settings.ai_backend
    if backend == "gemini":
        backend_label, infra_label = "Gemini API", "Google"
    elif backend == "anthropic":
        backend_label, infra_label = "Claude API", "Anthropic"
    else:
        backend_label, infra_label = "Local AI", "Ollama"

    if status.available:
        if compact:
            st.caption(f"{backend_label} ready: `{status.model}`")
        else:
            col_a, col_b, col_c = st.columns(3)
            col_a.metric(backend_label, "On")
            col_b.metric("Model", status.model)
            col_c.metric(infra_label, "Ready")
            st.success(status.message)
        return True

    if compact:
        st.warning(status.message)
    else:
        col_a, col_b, col_c = st.columns(3)
        col_a.metric(backend_label, "On" if status.enabled else "Off")
        col_b.metric("Model", status.model)
        col_c.metric(infra_label, "Not ready")
        st.warning(status.message)
    if status.installed_models:
        st.caption("Installed Ollama models: " + ", ".join(status.installed_models))
    with st.expander(f"{backend_label} setup commands", expanded=not compact):
        if backend == "gemini":
            gemini_setup_commands()
        elif backend == "anthropic":
            anthropic_setup_commands()
        else:
            setup_commands()
    return False


def render_ai_draft(
    *,
    project_id: str,
    task: ai_workflow_service.AiWorkflowTask,
    context: Mapping[str, Any] | None = None,
    context_builder: Callable[[], Mapping[str, Any]] | None = None,
    key: str,
    title: str,
    button_label: str = "Generate draft",
    output_label: str = "AI draft",
    user_instruction: str | None = None,
    height: int = 220,
    helper_text: str | None = None,
    show_status: bool = True,
) -> str | None:
    """Render a draft-only AI action panel and return the editable draft text.

    The draft is *advisory*: it only writes a lightweight ``ai_assist`` audit
    row. The user still has to save through the existing form on the page.

    Pass either ``context`` (a static Mapping built every rerun) **or**
    ``context_builder`` (a thunk called only when the user presses Generate
    — useful when the context is expensive to compute, e.g. the Home page
    project snapshot that hits ~6 services).

    Set ``show_status=False`` when the page already renders an Ollama status
    block above this panel (e.g. the Local AI Assistant cockpit) so the
    "Local AI is disabled" warning + setup expander don't appear twice.
    """
    if context is None and context_builder is None:
        raise ValueError("render_ai_draft needs context or context_builder.")
    with st.container(border=True):
        st.markdown(
            "<span class='ds-badge' style='background:#EAF1F7;color:#1E466D'>"
            "Local AI · draft only</span>",
            unsafe_allow_html=True,
        )
        st.markdown(f"**{title}**")
        st.caption(
            helper_text
            or "Drafts are advisory only. Edit, then save through the form on "
            "this page — the AI never writes records, files, or approvals."
        )
        if show_status:
            ready = render_ai_status(compact=True)
        else:
            ready = _cached_ai_status().available
        if not ready:
            return None

        has_draft = bool(st.session_state.get(key))
        col_generate, col_clear = st.columns([2, 1])
        generate_label = "Regenerate draft" if has_draft else button_label
        run = col_generate.button(
            generate_label,
            key=f"{key}_generate",
            use_container_width=True,
        )
        clear = col_clear.button(
            "Clear",
            key=f"{key}_clear",
            disabled=not has_draft,
            use_container_width=True,
        )
        if clear:
            _clear_state(key)
            st.rerun()

        if run:
            try:
                # Resolve the context only on user click — lets callers pass
                # an expensive thunk via ``context_builder`` instead of paying
                # the cost on every Streamlit rerun.
                resolved_context = (
                    context_builder() if context_builder is not None else context
                )

                # Try to use streaming for freeform tasks; fall back to blocking for strict-JSON
                try:
                    task_id = (
                        task
                        if isinstance(task, ai_workflow_service.AiWorkflowTask)
                        else ai_workflow_service.AiWorkflowTask(task)
                    )
                    if task_id in ai_workflow_service._STREAMABLE_TASKS:
                        # Streaming path
                        placeholder = st.empty()
                        collected = []

                        def _stream():  # noqa: E731
                            for chunk in ai_workflow_service.run_task_stream(
                                project_id,
                                task_id,
                                resolved_context,
                                actor=config.settings.default_actor,
                                user_instruction=user_instruction,
                            ):
                                collected.append(chunk)
                                yield chunk

                        placeholder.write_stream(_stream())
                        result_content = "".join(collected)
                        # For streamed results, we need to fetch audit metadata separately
                        # The audit row was already emitted by run_task_stream
                        st.session_state.pop(f"{key}_editor", None)
                        st.session_state[key] = result_content
                        st.session_state[f"{key}_model"] = _active_model_name()
                    else:
                        # Blocking path for strict-JSON tasks
                        with st.spinner(f"Asking {_active_model_name()}..."):
                            result = ai_workflow_service.run_task(
                                project_id,
                                task,
                                resolved_context,
                                actor=config.settings.default_actor,
                                user_instruction=user_instruction,
                            )
                        st.session_state.pop(f"{key}_editor", None)
                        st.session_state[key] = result.content
                        st.session_state[f"{key}_audit_id"] = result.audit_id
                        st.session_state[f"{key}_model"] = result.model
                except Exception:  # noqa: BLE001
                    # Fall back to blocking if streaming fails
                    with st.spinner(f"Asking {_active_model_name()}..."):
                        result = ai_workflow_service.run_task(
                            project_id,
                            task,
                            resolved_context,
                            actor=config.settings.default_actor,
                            user_instruction=user_instruction,
                        )
                    st.session_state.pop(f"{key}_editor", None)
                    st.session_state[key] = result.content
                    st.session_state[f"{key}_audit_id"] = result.audit_id
                    st.session_state[f"{key}_model"] = result.model

            except AppError as exc:
                st.error(exc.message)
                return None
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected local AI error: {exc}")
                return None
            st.toast(
                "Draft generated. Review and edit, then save through the form. "
                "Only an `ai_assist` audit row was written."
            )

        draft = st.session_state.get(key)
        if not draft:
            st.caption(
                "Press Generate draft to ask the local model. "
                "The reply will appear here as editable text — nothing is "
                "saved until you submit it through the form."
            )
            st.markdown("<div class='ds-ai-shimmer'></div>", unsafe_allow_html=True)
            return None

        st.warning(
            "⚠ **Review required** — this is a draft. Edit the text below, "
            "then save through the form on this page. Nothing is saved until you submit.",
            icon="✏️",
        )
        edited = st.text_area(
            output_label,
            value=draft,
            height=height,
            key=f"{key}_editor",
        )
        st.session_state[key] = edited
        meta = []
        if st.session_state.get(f"{key}_model"):
            meta.append(f"model `{st.session_state[f'{key}_model']}`")
        if st.session_state.get(f"{key}_audit_id"):
            meta.append(f"audit `{st.session_state[f'{key}_audit_id']}`")
        if meta:
            st.caption(
                "AI draft only — no records or files saved: "
                + " · ".join(meta)
            )
        return edited


def _clear_state(key: str) -> None:
    for suffix in ("", "_editor", "_audit_id", "_model"):
        st.session_state.pop(f"{key}{suffix}", None)
