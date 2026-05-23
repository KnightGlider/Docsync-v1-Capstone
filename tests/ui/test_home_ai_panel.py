"""Streamlit smoke tests for Home AI affordances."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from streamlit.testing.v1 import AppTest

from src import config
from src.domain.enums import EventType
from src.domain.models import ProjectCreate
from src.persistence.db import get_conn
from src.services import audit_service, project_service


def _render_home_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import home

    st.session_state["sel_project_id"] = project_id
    home.render()


def _record_ai_assist(project_id: str, task: str) -> str:
    return audit_service.record(
        event_type=EventType.AI_ASSIST.value,
        project_id=project_id,
        actor="test_actor",
        payload={
            "task": task,
            "model": "gemma3:4b",
            "draft_only": True,
            "context_keys": [],
            "context_counts": {},
        },
        correlation_id=f"corr_{task}",
    )


def _set_audit_occurred_at(audit_id: str, occurred_at: datetime) -> None:
    occurred_at_iso = occurred_at.astimezone(UTC).isoformat().replace("+00:00", "Z")
    with get_conn() as conn:
        conn.execute(
            text(
                "UPDATE audit_events "
                "SET occurred_at = :occurred_at "
                "WHERE audit_id = :audit_id"
            ),
            {"audit_id": audit_id, "occurred_at": occurred_at_iso},
        )


def test_home_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Home page AI panel without requiring Ollama."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="UiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_home_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: project health summary" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)


def test_home_ai_assists_kpi_tile_counts_ai_assist_events(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """The Home KPI row should expose an `AI assists` tile that counts
    `ai_assist` audit rows for the selected project. Seeds three rows and
    asserts the metric value is 3 — locks in the lifetime-usage evidence
    surface for the capstone evaluation.
    """
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="UiSmokeKpi", base_path=str(project_base_path)),
        actor="test_actor",
    )
    for task in (
        "project_health_summary",
        "compare_change_summary",
        "rfi_draft",
    ):
        _record_ai_assist(project.project_id, task)

    app = AppTest.from_function(
        _render_home_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    ai_metric = next(
        (m for m in app.metric if m.label == "AI assists"), None
    )
    assert ai_metric is not None, "AI assists KPI tile should render"
    assert ai_metric.value == "3", (
        f"Expected AI assists tile to count 3 events; got {ai_metric.value!r}"
    )


def test_home_ai_assists_kpi_tile_shows_last_30_days_delta(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """The AI assists KPI delta should count only recent `ai_assist` rows."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="UiSmokeKpiDelta", base_path=str(project_base_path)),
        actor="test_actor",
    )
    _record_ai_assist(project.project_id, "project_health_summary")
    _record_ai_assist(project.project_id, "compare_change_summary")
    old_audit_id = _record_ai_assist(project.project_id, "rfi_draft")
    _set_audit_occurred_at(
        old_audit_id,
        datetime.now(UTC) - timedelta(days=45),
    )

    app = AppTest.from_function(
        _render_home_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    ai_metric = next(
        (m for m in app.metric if m.label == "AI assists"), None
    )
    assert ai_metric is not None, "AI assists KPI tile should render"
    assert ai_metric.value == "3", "Delta should not change lifetime count"
    assert ai_metric.delta == "+2 in last 30 days"
