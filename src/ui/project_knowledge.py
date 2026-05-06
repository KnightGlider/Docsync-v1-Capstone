"""Project Knowledge Chat page.

Freeform local-AI Q&A over retrieved project evidence. The page searches
DocSync records first, shows citations, and only then asks the configured
Ollama model to draft an answer.
"""

from __future__ import annotations

import streamlit as st

from src import config
from src.domain.errors import AppError
from src.services import local_ai_service, project_knowledge_service
from src.ui import _ai


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _history_key(project_id: str) -> str:
    return f"project_knowledge_history_{project_id}"


@st.cache_data(ttl=60)
def _cached_search(
    project_id: str,
    question: str,
    include_project_files: bool,
):
    return project_knowledge_service.search(
        project_id,
        question,
        include_project_files=include_project_files,
    )


def render() -> None:
    st.header("Project Knowledge Chat")
    st.caption(
        "Ask questions across indexed project records and optional project-folder "
        "files. Answers cite retrieved evidence and stay draft-only."
    )

    project_id = _require_project()
    if project_id is None:
        return

    status = local_ai_service.check_status()
    ready = _ai.render_ai_status(compact=True)
    st.caption(
        "Search works from local project evidence. Gemma answers are generated "
        "only when Ollama is ready; AI never saves project records itself."
    )

    include_project_files = st.checkbox(
        "Include supported files under the project base folder",
        value=False,
        help=(
            "Adds a capped scan of .pdf, .docx, .txt, .md, .csv, .json, .html, "
            ".xml, and .log files under the project's base path."
        ),
    )
    question = st.text_area(
        "Ask a project question",
        placeholder=(
            "Examples: When did AHU-L03-01 change? What scope is unclear? "
            "Which RFIs mention access panels? What defects are still open?"
        ),
        height=110,
        key="project_knowledge_question",
    )

    col_search, col_ask, col_clear = st.columns([1, 1, 1])
    search_only = col_search.button("Search evidence", use_container_width=True)
    ask_ai = col_ask.button(
        f"Ask {status.model}",
        disabled=not ready,
        use_container_width=True,
    )
    clear = col_clear.button("Clear chat", use_container_width=True)
    if clear:
        st.session_state[_history_key(project_id)] = []
        st.rerun()

    if search_only:
        _run_search(project_id, question, include_project_files)
    if ask_ai:
        _run_question(project_id, question, include_project_files)

    _render_history(project_id)


def _run_search(project_id: str, question: str, include_project_files: bool) -> None:
    try:
        with st.spinner("Searching project evidence..."):
            hits = _cached_search(project_id, question, include_project_files)
    except AppError as exc:
        st.error(f"{exc.code}: {exc.message}")
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected search error: {exc}")
        return

    st.session_state.setdefault(_history_key(project_id), []).append(
        {
            "question": question.strip(),
            "answer": "Evidence search only. No AI draft generated.",
            "model": None,
            "audit_id": None,
            "evidence": hits,
        }
    )


def _run_question(
    project_id: str,
    question: str,
    include_project_files: bool,
) -> None:
    try:
        with st.spinner(f"Asking {config.settings.local_ai_model} with evidence..."):
            result = project_knowledge_service.answer_question(
                project_id,
                question,
                include_project_files=include_project_files,
                actor=config.settings.default_actor,
            )
    except AppError as exc:
        st.error(f"{exc.code}: {exc.message}")
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected local AI error: {exc}")
        return

    st.session_state.setdefault(_history_key(project_id), []).append(
        {
            "question": result.question,
            "answer": result.answer,
            "model": result.model,
            "audit_id": result.audit_id,
            "evidence": result.evidence,
        }
    )
    if result.audit_id:
        st.toast(
            "Answer drafted from retrieved evidence. Only an `ai_assist` audit "
            "row was written."
        )


def _render_history(project_id: str) -> None:
    history = st.session_state.get(_history_key(project_id), [])
    if not history:
        st.info(
            "Ask a question or search evidence to start. The assistant only "
            "answers from indexed DocSync records and selected project files."
        )
        return

    for idx, item in enumerate(reversed(history), start=1):
        with st.container(border=True):
            st.markdown(f"**Question**: {item['question']}")
            st.markdown(item["answer"])
            meta = []
            if item.get("model"):
                meta.append(f"model `{item['model']}`")
            if item.get("audit_id"):
                meta.append(f"audit `{item['audit_id']}`")
            if meta:
                st.caption(
                    "Draft-only project knowledge answer: " + " · ".join(meta)
                )
            _render_evidence(item.get("evidence") or [], suffix=str(idx))


def _render_evidence(hits, *, suffix: str) -> None:
    if not hits:
        st.warning("No matching evidence found in indexed project data.")
        return
    with st.expander(f"Evidence used ({len(hits)})", expanded=True):
        for index, hit in enumerate(hits, start=1):
            source = hit.source
            st.markdown(f"**[K{index}] {source.citation}**")
            st.caption(f"{source.source_type} · score {hit.score:.1f}")
            st.text_area(
                "Excerpt",
                value=hit.excerpt,
                height=90,
                key=f"knowledge_evidence_{suffix}_{index}",
                disabled=True,
            )
