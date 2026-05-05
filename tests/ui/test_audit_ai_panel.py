"""Streamlit smoke tests for Audit Log AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.enums import EventType
from src.domain.models import ProjectCreate
from src.services import audit_service, project_service


def _render_audit_for_test(project_id: str) -> None:
    import streamlit as st

    from src.domain.enums import EventType
    from src.ui import audit

    st.session_state["sel_project_id"] = project_id
    st.session_state["audit_f_types"] = [EventType.AI_ASSIST.value]
    audit.render()


def test_audit_ai_panel_and_context_summary_render_without_ollama(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test Audit Log AI controls and ai_assist context metadata."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="AuditUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )
    audit_service.record(
        event_type=EventType.AI_ASSIST.value,
        project_id=project.project_id,
        actor="test_actor",
        payload={
            "task": "project_health_summary",
            "model": "gemma3:4b",
            "draft_only": True,
            "context_keys": ["register", "rfis", "defects"],
            "context_counts": {"register": 20, "rfis": 5, "defects": 2},
        },
        correlation_id="corr_test_ai",
    )

    app = AppTest.from_function(
        _render_audit_for_test,
        args=(project.project_id,),
        default_timeout=5,
    )
    app.run()

    assert not app.exception
    assert any("AI: audit timeline explainer" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any(
        "Context fed to AI: register (20)" in node.value
        and "rfis (5)" in node.value
        and "defects (2)" in node.value
        for node in app.info
    )
