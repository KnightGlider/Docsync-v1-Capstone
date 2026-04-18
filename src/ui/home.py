"""Home / Dashboard page. UI/UX §5.1.

Empty state: 'Create your first project to get started'.
Populated state: KPI tiles (docs/superseded/unresolved/missing) — values are
0 until the register and other modules ship. Upcoming procurement and recent
activity come online as those modules land.
"""

from __future__ import annotations

import streamlit as st

from src import config
from src.domain.enums import DocStatus
from src.domain.errors import AppError
from src.domain.models import DocumentFilters, ProjectCreate
from src.infrastructure.fmt import fmt_datetime_au
from src.services import audit_service, project_service, register_service

_FORM_OPEN_KEY = "home_new_project_open"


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


def _render_kpis(project_id: str) -> None:
    # Documents + Superseded are live once register ships. Mismatches / missing
    # pack items stay at 0 until tag and commissioning modules ship.
    all_docs = register_service.list_documents(
        project_id, DocumentFilters(limit=500)
    )
    superseded = register_service.list_documents(
        project_id, DocumentFilters(status=DocStatus.SUPERSEDED, limit=500)
    )
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Documents", len(all_docs))
    col2.metric("Superseded", len(superseded))
    col3.metric("Unresolved mismatches", 0)
    col4.metric("Missing pack items", 0)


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

    if st.session_state.get(_FORM_OPEN_KEY):
        _render_new_project_form()
        return

    if not projects:
        _render_empty_state()
        return

    selected = st.session_state.get("sel_project_id") or projects[0].project_id
    _render_kpis(selected)
    st.divider()
    _render_recent_activity(selected)
