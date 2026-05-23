"""Home / Dashboard page. UI/UX §5.1.

Empty state: 'Create your first project to get started'.
Populated state: KPI tiles show live document, RFI, defect, action, and local
AI-assist activity.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from html import escape
import time

import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import ProjectCreate
from src.infrastructure.fmt import fmt_datetime_au
from src.services import (
    action_service,
    audit_service,
    ai_workflow_service,
    demo_service,
    project_service,
    review_queue_service,
    rfi_service,
)
from src.ui import _ai
from src.ui._components import navigate_with_prefill

_FORM_OPEN_KEY = "home_new_project_open"
_DEMO_SUMMARY_KEY = "home_demo_summary"
_PROJECTS_CACHE_KEY = "_home_projects_cache"
_PROJECTS_CACHE_TS = "_home_projects_ts"


def _render_dashboard_header(current: object | None, project_count: int) -> None:
    project_name = escape(getattr(current, "name", "No project selected"))
    client = escape(getattr(current, "client", None) or "Local project")
    package = escape(getattr(current, "package_code", None) or "HVAC package")
    timestamp = fmt_datetime_au(datetime.now(UTC))
    st.markdown(
        f"""
        <section class="ds-home-hero">
            <div>
                <div class="ds-home-kicker">DocSync command center</div>
                <h1>Home / Dashboard</h1>
                <div class="ds-home-hero-copy">
                    One screen for document control, project risk, recent audit
                    activity, and draft-only local AI support. Built for fast
                    scanning during site coordination and capstone demos.
                </div>
            </div>
            <aside class="ds-home-hero-meta">
                <div class="ds-home-meta-label">Current project</div>
                <div class="ds-home-meta-value">{project_name}</div>
                <div class="ds-home-meta-label">Context</div>
                <div class="ds-home-meta-value">{client} · {package}</div>
                <div class="ds-home-meta-label">Projects tracked</div>
                <div class="ds-home-meta-value">{project_count}</div>
                <div class="ds-home-meta-label">Data as of</div>
                <div class="ds-home-meta-value">{timestamp}</div>
            </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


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
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error: {exc}")
            return

        st.success(f"Project '{project.name}' created.")
        st.session_state["sel_project_id"] = project.project_id
        st.session_state[_FORM_OPEN_KEY] = False
        # Invalidate the 60-second project list cache so the new project
        # appears immediately on the next render (M3 fix).
        st.session_state.pop(_PROJECTS_CACHE_TS, None)
        st.rerun()


def _render_empty_state() -> None:
    st.markdown(
        """
        <div class="ds-empty-command">
            <h3 style="margin-top:0">Create your first project to get started</h3>
            <p style="margin-bottom:.85rem;color:#637184">
                Add a project folder, then load demo data or begin registering
                documents. The command center will light up as audit events,
                document revisions, RFIs, defects, and actions are created.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if st.button("Create your first project", type="primary", key="home_cta_create"):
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

    st.markdown(
        """
        <div class="ds-section-title">
            <h3>Command actions</h3>
            <span class="ds-motion-note">Success toast slides in after seeding</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    col_demo, col_note = st.columns([1, 3])
    if not col_demo.button(
        "Load demo data", key="home_load_demo_btn", use_container_width=True
    ):
        col_note.caption(
            "Seeds the walkthrough dataset without overwriting existing project data."
        )
        return

    try:
        with st.spinner("Loading demo data..."):
            result = demo_service.seed_demo(actor=config.settings.default_actor)
    except AppError as exc:
        st.error(exc.message)
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected error: {exc}")
        return

    st.session_state["sel_project_id"] = result["project_id"]
    st.session_state[_DEMO_SUMMARY_KEY] = result
    st.toast(f"Demo data loaded: {_demo_summary_text(result)}")
    st.rerun()


def _get_projects_cached():
    """Fetch projects list with 60-second session-state cache."""
    now = time.monotonic()
    if now - st.session_state.get(_PROJECTS_CACHE_TS, 0) < 60:
        return st.session_state.get(_PROJECTS_CACHE_KEY, [])
    projects = project_service.list_projects()
    st.session_state[_PROJECTS_CACHE_KEY] = projects
    st.session_state[_PROJECTS_CACHE_TS] = now
    return projects


def _collect_home_metrics(project_id: str) -> dict:
    # Use the consolidated dashboard summary to reduce DB connections.
    cutoff_iso = (
        (datetime.now(UTC) - timedelta(days=30))
        .isoformat()
        .replace("+00:00", "Z")
    )
    return project_service.get_dashboard_summary(project_id, cutoff_iso)


def _render_kpis(metrics: dict) -> None:
    st.markdown(
        """
        <div class="ds-section-title">
            <h3>Project pulse</h3>
            <span class="ds-motion-note">KPI tiles reveal current control risk</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Documents", metrics["documents"], help="Registered documents")
        if st.button("View Register", key="home_kpi_docs_btn", use_container_width=True):
            navigate_with_prefill("Document Register", "register_prefill", {})
    with col2:
        st.metric("Open RFIs", metrics["open_rfis"], help="RFIs not yet closed")
        if st.button("View RFIs", key="home_kpi_rfis_btn", use_container_width=True):
            navigate_with_prefill("RFIs", "rfis_prefill", {"status_filter": "Open"})
    with col3:
        st.metric(
            "Open Defects",
            metrics["open_defects"],
            help="Defects not yet closed",
        )
        if st.button(
            "View Defects",
            key="home_kpi_defects_btn",
            use_container_width=True,
        ):
            navigate_with_prefill(
                "Defects", "defects_prefill", {"status_filter": "Open"}
            )
    col4, col5, col6 = st.columns(3)
    with col4:
        st.metric(
            "Open Actions",
            metrics["open_actions"],
            help="Action items not Done or Cancelled",
        )
        if st.button(
            "View Actions",
            key="home_kpi_actions_btn",
            use_container_width=True,
        ):
            navigate_with_prefill(
                "Action Register", "actions_prefill", {"status_filter": "Open"}
            )
    with col5:
        st.metric(
            "AI assists",
            metrics["ai_assists"],
            delta=f"+{metrics['ai_assists_last_30']} in last 30 days",
            help=(
                "Lifetime count of `ai_assist` audit events for this project. "
                "The delta counts successful local-AI drafts in the last 30 days. "
                "AI never saves project records itself."
            ),
        )
        if st.button(
            "Open AI Assistant",
            key="home_kpi_ai_btn",
            use_container_width=True,
        ):
            navigate_with_prefill("Local AI Assistant", "_home_ai_nav", {})
    with col6:
        st.metric(
            "Needs Attention",
            metrics.get("attention_count", 0),
            help=(
                "Open equipment conflicts, overdue RFIs, critical/high defects, "
                "and past-due actions. Go to Review Queue for details."
            ),
        )
        if st.button(
            "Review Queue",
            key="home_kpi_review_btn",
            use_container_width=True,
        ):
            navigate_with_prefill("Review Queue", "_home_rq_nav", {})


def _render_whats_new_card(project_id: str) -> None:
    """Render a 'What changed since yesterday?' summary card."""
    from src.services import whatsnew_service
    yesterday = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    news = whatsnew_service.get_whats_new(project_id, yesterday)
    if not news:
        return
    with st.expander("📰 What changed since yesterday?", expanded=True):
        for bucket, items in news.items():
            st.markdown(f"**{bucket}** — {len(items)} item(s)")
            for item in items[:3]:
                label = item.get("title") or item.get("subject") or item.get("rfi_id") or item.get("event_type","")
                st.write(f"  • {label}")
        if sum(len(v) for v in news.values()) > 9:
            st.caption("Showing first 3 per category. Open individual pages to see all.")


def _render_recently_touched_equipment(project_id: str) -> None:
    """Show equipment tags recently involved in canonical sets or conflict scans."""
    events = audit_service.list_events(project_id, event_types=["equipment_canonical_set"], limit=20)
    tags_seen = []
    for e in events:
        tag = (e.payload or {}).get("equipment_tag")
        if tag and tag not in tags_seen:
            tags_seen.append(tag)
        if len(tags_seen) >= 6:
            break
    if not tags_seen:
        return
    st.markdown("**⚙️ Recently touched equipment**")
    cols = st.columns(min(len(tags_seen), 3))
    for i, tag in enumerate(tags_seen):
        if cols[i % 3].button(tag, key=f"home_recent_eq_{tag}"):
            navigate_with_prefill("Equipment Document Search", "eqdoc_prefill", {"equipment_tag": tag})


def _render_data_freshness(project_id: str) -> None:
    upload_events = audit_service.list_events(project_id, event_types=["document_upload"], limit=1)
    import_events = audit_service.list_events(project_id, event_types=["equipment_import"], limit=1)
    comm_events  = audit_service.list_events(project_id, event_types=["comm_session_complete"], limit=1)

    def _age(events):
        if not events:
            return "Never"
        occ = events[0].occurred_at
        ts = occ.strftime("%Y-%m-%d") if occ else "Unknown"
        return ts or "Unknown"

    st.markdown("**Data freshness**")
    c1, c2, c3 = st.columns(3)
    c1.caption(f"Last doc upload: {_age(upload_events)}")
    c2.caption(f"Last schedule import: {_age(import_events)}")
    c3.caption(f"Last commissioning: {_age(comm_events)}")


def _render_setup_checklist(project_id: str, metrics: dict) -> None:
    """Show a setup guide for projects with little data."""
    # Only show if the project looks very new
    if (metrics.get("documents",0) + metrics.get("rfis",0) + metrics.get("actions",0)) > 5:
        return
    with st.expander("🚀 Project setup checklist", expanded=True):
        steps = [
            (metrics.get("equipment_count",0) > 0, "Import equipment schedule", "Equipment Schedule", "equipment_prefill", {}),
            (metrics.get("documents",0) > 0, "Upload first document", "Document Register", "register_prefill", {}),
            (metrics.get("rfis",0) > 0, "Create first RFI", "RFIs", "rfis_prefill", {}),
            (metrics.get("actions",0) > 0, "Create first action", "Action Register", "actions_prefill", {}),
        ]
        for i, (done, label, page, key, data) in enumerate(steps):
            icon = "✅" if done else "⬜"
            c1, c2 = st.columns([5, 1])
            c1.write(f"{icon} {label}")
            if not done:
                if c2.button("Go", key=f"setup_step_{i}_{label.lower().replace(' ','_')}"):
                    navigate_with_prefill(page, key, data)


def _render_todays_priorities(project_id: str) -> None:
    """Show a compact card with RFIs and actions grouped by due date."""
    today_str = date.today().isoformat()
    try:
        week_end = (date.today().replace(day=date.today().day + 7)).isoformat()
    except ValueError:
        week_end = (date.today() + timedelta(days=7)).isoformat()

    try:
        all_rfis = rfi_service.list(project_id)
        all_actions = action_service.list(project_id)
    except Exception:  # noqa: BLE001
        return

    items = []
    for r in all_rfis:
        if r.get("status") not in ("Closed", "Answered"):
            due = r.get("due_date") or r.get("response_due_date") or ""
            items.append({
                "type": "rfi",
                "id": r["rfi_id"],
                "title": r.get("title", ""),
                "due_date": due,
                "priority": "High",
            })
    for a in all_actions:
        if a.get("status") not in ("Done", "Closed"):
            due = a.get("due_date") or ""
            items.append({
                "type": "action",
                "id": a["action_id"],
                "title": a.get("title", ""),
                "due_date": due,
                "priority": a.get("priority", "Medium"),
            })

    if not items:
        return

    def _priority_score(x):
        p = x["priority"]
        if p == "Critical":
            return 0
        if p == "High":
            return 1
        if p == "Medium":
            return 2
        return 3

    # Sort by priority, then by due date (empty due date last)
    items.sort(key=lambda x: (_priority_score(x), x["due_date"] or "9999-12-31"))

    due_today = []
    due_week = []
    upcoming = []

    for item in items:
        due = item["due_date"]
        if not due:
            upcoming.append(item)
        elif due == today_str:
            due_today.append(item)
        elif due <= week_end:
            due_week.append(item)
        else:
            upcoming.append(item)

    total = len(due_today) + len(due_week) + len(upcoming)
    if total == 0:
        return

    with st.expander(f"Today's priorities — {total} item(s) need attention", expanded=True):
        groups = [
            ("Due today", due_today),
            ("Due this week", due_week),
            ("Upcoming", upcoming)
        ]
        for group_label, group_items in groups:
            if not group_items:
                continue
            st.caption(group_label)
            for item in group_items[:5]:
                col_a, col_b = st.columns([4, 1])
                badge = f"[{item['priority']}]" if item['priority'] != "Medium" else ""
                col_a.markdown(f"- {badge} {item['type'].upper()}: {item['title']} (Due: {item['due_date'] or '—'})")
                if item['type'] == "rfi":
                    if col_b.button("Open", key=f"home_rfi_{item['id']}"):
                        navigate_with_prefill("RFIs", "rfis_prefill", {"entity_id": item["id"]})
                else:
                    if col_b.button("Open", key=f"home_act_{item['id']}"):
                        navigate_with_prefill("Action Register", "actions_prefill", {"entity_id": item["id"]})



def _render_stale_warnings(project_id: str, metrics: dict) -> None:
    """Surface advisory warnings when key project metrics look stale."""
    warnings = []

    if metrics.get("open_actions", 0) > 10:
        warnings.append(
            (
                "warning",
                f"**{metrics['open_actions']} open actions** — consider reviewing the Action Register.",
            )
        )

    if metrics.get("open_rfis", 0) > 5:
        warnings.append(
            (
                "info",
                f"**{metrics['open_rfis']} open RFIs** — check for responses due soon.",
            )
        )

    for kind, msg in warnings:
        if kind == "warning":
            st.warning(msg)
        else:
            st.info(msg)


def _render_continue_strip(project_id: str) -> None:
    try:
        recent = audit_service.list_events(project_id, limit=3)
    except AppError as exc:
        st.caption(f"Recent shortcuts unavailable: {exc.message}")
        return
    if not recent:
        return

    page_map = {
        "compare_run": "Revision Compare",
        "compare_export": "Revision Compare",
        "rfi_create": "RFIs",
        "rfi_patch": "RFIs",
        "defect_create": "Defects",
        "defect_patch": "Defects",
        "action_create": "Action Register",
        "action_patch": "Action Register",
        "tag_approve": "Tag Reconciliation",
        "tag_import": "Tag Reconciliation",
        "pack_generate": "Commissioning",
        "equipment_import": "Equipment Schedule",
        "ai_assist": "Local AI Assistant",
    }
    shortcuts = [(event, page_map.get(event.event_type)) for event in recent]
    shortcuts = [(event, page) for event, page in shortcuts if page]
    if not shortcuts:
        return

    st.markdown("**Continue where you left off**")
    cols = st.columns(len(shortcuts))
    for i, (event, page) in enumerate(shortcuts):
        label = f"{event.event_type.replace('_', ' ').title()} -> {page}"
        if cols[i].button(label, key=f"continue_strip_{i}", use_container_width=True):
            navigate_with_prefill(page, "_continue_strip_nav", {})


def _render_today_focus(project_id: str) -> None:
    with st.expander("Today's focus", expanded=False):
        today_key = f"focus_note_{project_id}_{date.today().isoformat()}"
        note = st.text_area(
            "Notes for today (auto-saved to session)",
            value=st.session_state.get(today_key, ""),
            key=f"focus_ta_{project_id}",
            height=100,
            placeholder="What needs to happen today?",
        )
        st.session_state[today_key] = note


def _render_recent_activity(events: list) -> None:
    st.markdown(
        """
        <div class="ds-section-title">
            <h3>Recent activity</h3>
            <span class="ds-motion-note">Rows highlight on hover</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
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


def _render_health_card(metrics: dict) -> None:
    open_items = (
        metrics["open_rfis"]
        + metrics["open_defects"]
        + metrics["open_actions"]
    )
    score = max(42, min(96, 88 - (open_items * 4) + min(metrics["documents"], 8)))
    rating = "Good" if score >= 75 else "Watch"
    st.markdown(
        f"""
        <section class="ds-health-card">
            <div class="ds-section-title" style="margin-top:0">
                <h3>AI project health</h3>
                <span class="ds-badge" style="background:#DCF3E5;color:#246B43">
                    Draft
                </span>
            </div>
            <div class="ds-health-top">
                <div class="ds-health-ring">
                    <div class="ds-health-ring-inner">
                        {score}
                        <span>{rating}</span>
                    </div>
                </div>
                <div>
                    <strong>Control snapshot</strong>
                    <p style="margin:.25rem 0 0;color:#637184;line-height:1.42">
                        Live project signals summarised for stand-ups and
                        reviewer walkthroughs. The AI panel below remains
                        draft-only.
                    </p>
                </div>
            </div>
            <div class="ds-health-list">
                <div class="ds-health-item">
                    <strong>Documents registered</strong>
                    <span>{metrics["documents"]}</span>
                </div>
                <div class="ds-health-item">
                    <strong>Open RFIs</strong>
                    <span>{metrics["open_rfis"]}</span>
                </div>
                <div class="ds-health-item">
                    <strong>Open defects</strong>
                    <span>{metrics["open_defects"]}</span>
                </div>
                <div class="ds-health-item">
                    <strong>Open actions</strong>
                    <span>{metrics["open_actions"]}</span>
                </div>
                <div class="ds-health-item">
                    <strong>AI assists logged</strong>
                    <span>{metrics["ai_assists"]}</span>
                </div>
                <div class="ds-health-item">
                    <strong>Recent audit events</strong>
                    <span>{len(metrics["recent_events"])}</span>
                </div>
            </div>
        </section>
        """,
        unsafe_allow_html=True,
    )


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


def _build_status_report(project, metrics: dict) -> str:
    today = date.today()
    recent = metrics.get("recent_events", [])
    lines = [
        f"# Project Status Report — {escape(project.name)}",
        f"",
        f"**Generated:** {today.strftime('%d/%m/%Y')}  ",
        f"**Client:** {escape(project.client or '—')}  ",
        f"**Package:** {escape(project.package_code or '—')}",
        f"",
        f"---",
        f"",
        f"## Key Performance Indicators",
        f"",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Documents registered | {metrics['documents']} |",
        f"| Open RFIs | {metrics['open_rfis']} |",
        f"| Open Defects | {metrics['open_defects']} |",
        f"| Open Actions | {metrics['open_actions']} |",
        f"| Needs Attention | {metrics.get('attention_count', 0)} |",
        f"| AI assists (lifetime) | {metrics['ai_assists']} |",
        f"| AI assists (last 30 days) | {metrics['ai_assists_last_30']} |",
        f"",
        f"---",
        f"",
        f"## Recent Activity",
        f"",
    ]
    if recent:
        for ev in recent[:10]:
            if isinstance(ev, dict):
                ts = ev.get("occurred_at", "")[:10]
                etype = ev.get("event_type", "")
                actor = ev.get("actor", "")
            else:
                ts = str(getattr(ev, "occurred_at", ""))[:10]
                etype = str(getattr(ev, "event_type", ""))
                actor = str(getattr(ev, "actor", ""))
            lines.append(f"- `{ts}` **{etype}** by {actor}")
    else:
        lines.append("_No recent activity._")
    lines += [
        f"",
        f"---",
        f"",
        f"_This report was generated by DocSync Scheduler on {today.strftime('%d/%m/%Y')}._",
        f"_All AI outputs in this project are advisory drafts only._",
    ]
    return "\n".join(lines)


def render() -> None:
    projects = _get_projects_cached()
    selected = st.session_state.get("sel_project_id")
    current = None
    if projects:
        selected = selected or projects[0].project_id
        current = next((p for p in projects if p.project_id == selected), projects[0])
        selected = current.project_id

    _render_dashboard_header(current, len(projects))

    action_left, action_right = st.columns([4, 1])
    with action_left:
        _render_quick_actions()
    with action_right:
        if projects and st.button(
            "New project", key="home_new_project_btn", use_container_width=True
        ):
            st.session_state[_FORM_OPEN_KEY] = True
            st.rerun()

    if st.session_state.get(_FORM_OPEN_KEY):
        _render_new_project_form()
        return

    if not projects:
        _render_empty_state()
        return

    metrics = _collect_home_metrics(selected)
    metrics["attention_count"] = review_queue_service.count_attention_items(selected)
    _render_kpis(metrics)
    _render_setup_checklist(selected, metrics)
    _render_recently_touched_equipment(selected)
    _render_stale_warnings(selected, metrics)
    _render_data_freshness(selected)
    _render_whats_new_card(selected)

    if current is not None:
        report_md = _build_status_report(current, metrics)
        st.download_button(
            "⬇ Download Status Report (.md)",
            data=report_md,
            file_name=f"status_report_{date.today():%Y%m%d}.md",
            mime="text/markdown",
            key="home_status_report_dl",
        )

    _render_continue_strip(selected)
    _render_todays_priorities(selected)
    _render_today_focus(selected)

    activity_col, health_col = st.columns([1.45, 1])
    with activity_col:
        _render_recent_activity(metrics["recent_events"])
    with health_col:
        _render_health_card(metrics)
        _ai.render_ai_draft(
            project_id=selected,
            task=ai_workflow_service.AiWorkflowTask.PROJECT_HEALTH_SUMMARY,
            # Lazy builder — the snapshot hits ~6 services, only pay that cost
            # when the user actually presses Generate.
            context_builder=lambda: ai_workflow_service.build_project_snapshot(
                selected
            ),
            key=f"ai_home_health_{selected}",
            title="AI: project health summary",
            output_label="Editable project health draft",
            helper_text=(
                "Reads the live project snapshot and drafts a status summary you "
                "can paste into a stand-up note or weekly report."
            ),
            height=260,
        )
