"""Home / Dashboard page. UI/UX §5.1.

Empty state: 'Create your first project to get started'.
Populated state: KPI tiles (docs/superseded/unresolved/missing) — values are
0 until the register and other modules ship. Upcoming procurement and recent
activity come online as those modules land.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import streamlit as st

from src import config
from src.domain.enums import DocStatus
from src.domain.errors import AppError
from src.domain.models import DocumentFilters, ProjectCreate
from src.infrastructure.fmt import fmt_datetime_au
from src.services import (
    ai_workflow_service,
    audit_service,
    demo_service,
    project_service,
    register_service,
)
from src.ui import _ai

_FORM_OPEN_KEY = "home_new_project_open"
_DEMO_SUMMARY_KEY = "home_demo_summary"


def _render_new_project_form() -> None:
    with st.form("new_project_form", clear_on_submit=False):
        st.subheader("New project")
        name = st.text_input("Name *", max_chars=120, help="Unique per database.")
        base_path = st.text_input(
            "Base path *",
            help="Folder on disk containing the project files (e.g. OneDrive path).",
        )
        col_a, col_b, col_c = st.columns(3)
        client = col_a.text_input("Client (optional)")
        head_contractor = col_b.text_input("Head contractor (optional)")
        package_code = col_c.text_input("Package code (optional)")

        col_submit, col_cancel = st.columns([1, 1])
        submitted = col_submit.form_submit_button("Create project", type="primary")
        cancelled = col_cancel.form_submit_button("Cancel")

    if cancelled:
        st.session_state[_FORM_OPEN_KEY] = False
        st.rerun()

    if submitted:
        try:
            req = ProjectCreate(
                name=name,
                base_path=base_path,
                client=client or None,
                head_contractor=head_contractor or None,
                package_code=package_code or None,
            )
            project = project_service.create_project(
                req, actor=config.settings.default_actor
            )
        except AppError as exc:
            st.error(f"{exc.code}: {exc.message}")
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return

        st.success(f"Project '{project.name}' created.")
        st.session_state["sel_project_id"] = project.project_id
        st.session_state[_FORM_OPEN_KEY] = False
        st.rerun()


def _render_empty_state() -> None:
    st.info(
        "No projects yet. **Create your first project to get started.**",
        icon="📁",
    )
    if st.button("➕ Create your first project", type="primary", key="home_cta_create"):
        st.session_state[_FORM_OPEN_KEY] = True
        st.rerun()


def _demo_summary_text(summary: dict) -> str:
    return (
        f"{summary.get('register_count', 0)} docs, "
        f"{summary.get('equipment_imported', 0)} new equipment rows, "
        f"{summary.get('tag_approved_count', 0)} approved tag mappings, "
        f"{summary.get('rfi_count', 0)} RFIs, "
        f"{summary.get('defect_count', 0)} defects, "
        f"{summary.get('action_count', 0)} actions."
    )


def _render_quick_actions() -> None:
    summary = st.session_state.pop(_DEMO_SUMMARY_KEY, None)
    if summary:
        st.success(f"Demo data loaded: {_demo_summary_text(summary)}")

    st.subheader("Quick actions")
    col_demo, _ = st.columns([1, 3])
    if not col_demo.button(
        "Load demo data", key="home_load_demo_btn", use_container_width=True
    ):
        return

    try:
        with st.spinner("Loading demo data..."):
            result = demo_service.seed_demo(actor=config.settings.default_actor)
    except AppError as exc:
        st.error(f"{exc.code}: {exc.message}")
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected error: {exc}")
        return

    st.session_state["sel_project_id"] = result["project_id"]
    st.session_state[_DEMO_SUMMARY_KEY] = result
    st.toast(f"Demo data loaded: {_demo_summary_text(result)}")
    st.rerun()


def _render_kpis(project_id: str) -> None:
    # Documents + Superseded are live once register ships. Mismatches / missing
    # pack items stay at 0 until tag and commissioning modules ship.
    # AI assists is a lifetime count of `ai_assist` audit rows for this
    # project — surfaces how often the local AI helper has been used so the
    # capstone evaluation can point to concrete usage evidence.
    all_docs = register_service.list_documents(
        project_id, DocumentFilters(limit=500)
    )
    superseded = register_service.list_documents(
        project_id, DocumentFilters(status=DocStatus.SUPERSEDED, limit=500)
    )
    ai_assists = audit_service.list_events(
        project_id=project_id, event_types=["ai_assist"], limit=2000
    )
    recent_cutoff = datetime.now(UTC) - timedelta(days=30)
    ai_assists_last_30 = sum(
        1
        for event in ai_assists
        if event.occurred_at.astimezone(UTC) >= recent_cutoff
    )
    col1, col2, col3 = st.columns(3)
    col1.metric("Documents", len(all_docs))
    col2.metric("Superseded", len(superseded))
    col3.metric("Unresolved mismatches", 0)
    col4, col5 = st.columns(2)
    col4.metric("Missing pack items", 0)
    col5.metric(
        "AI assists",
        len(ai_assists),
        delta=f"+{ai_assists_last_30} in last 30 days",
        help=(
            "Lifetime count of `ai_assist` audit events for this project. "
            "The delta counts successful local-AI drafts in the last 30 days. "
            "AI never saves project records itself."
        ),
    )


def _render_recent_activity(project_id: str) -> None:
    st.subheader("Recent activity")
    events = audit_service.list_events(project_id=project_id, limit=10)
    if not events:
        st.caption("No activity yet.")
        return
    rows = [
        {
            "When": fmt_datetime_au(e.occurred_at),
            "Event": e.event_type,
            "Actor": e.actor,
            "Summary": _summarise_event(e.event_type, e.payload),
        }
        for e in events
    ]
    st.dataframe(rows, use_container_width=True, hide_index=True)


def _summarise_event(event_type: str, payload: dict) -> str:
    if event_type == "project_create":
        return f"Created project {payload.get('name', '')!r}"
    if event_type == "document_upload":
        fn = payload.get("filename", "document")
        rev = payload.get("revision")
        return f"Uploaded {fn}" + (f" ({rev})" if rev else "")
    if event_type == "document_patch":
        if payload.get("action") == "supersede":
            return "Marked document as superseded"
        changes = payload.get("changes") or []
        return f"Edited document ({', '.join(changes)})" if changes else "Edited document"
    return ""


def render() -> None:
    st.header("Home / Dashboard")

    projects = project_service.list_projects()

    # Top bar: current project + New Project button.
    top_left, top_right = st.columns([3, 1])
    with top_left:
        if projects:
            selected = st.session_state.get("sel_project_id") or projects[0].project_id
            current = next((p for p in projects if p.project_id == selected), projects[0])
            st.caption("Current project")
            st.markdown(f"**{current.name}**")
    with top_right:
        if projects and st.button(
            "➕ New project", key="home_new_project_btn", use_container_width=True
        ):
            st.session_state[_FORM_OPEN_KEY] = True
            st.rerun()

    st.divider()

    _render_quick_actions()
    st.divider()

    if st.session_state.get(_FORM_OPEN_KEY):
        _render_new_project_form()
        return

    if not projects:
        _render_empty_state()
        return

    selected = st.session_state.get("sel_project_id") or projects[0].project_id
    _render_kpis(selected)
    st.divider()
    _ai.render_ai_draft(
        project_id=selected,
        task=ai_workflow_service.AiWorkflowTask.PROJECT_HEALTH_SUMMARY,
        # Lazy builder — the snapshot hits ~6 services, only pay that cost
        # when the user actually presses Generate.
        context_builder=lambda: ai_workflow_service.build_project_snapshot(selected),
        key=f"ai_home_health_{selected}",
        title="AI: project health summary",
        output_label="Editable project health draft",
        helper_text=(
            "Reads the live project snapshot and drafts a status summary you "
            "can paste into a stand-up note or weekly report."
        ),
        height=260,
    )
    st.divider()
    _render_recent_activity(selected)
