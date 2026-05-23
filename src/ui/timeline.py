"""Project Timeline page — interactive Gantt scheduling with checklists and AI.

Features:
- Multiple named timelines per project (Install Team, Commissioning Team, etc.)
- Tasks with start/end dates, status, priority, trade, and location
- Task types: task, milestone, delivery, bottleneck
- Per-task checklist items (drill-down to individual steps)
- Bottleneck tracking — blocked tasks with lift dates
- Interactive Plotly Gantt chart (All Timelines or single-timeline view)
- AI schedule risk analysis and smart checklist generation (advisory drafts)
"""

from __future__ import annotations

import json
import tempfile
import zipfile
from datetime import date, timedelta
from html import escape
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from src import config
from src.domain.enums import TextDiffStatus
from src.domain.errors import AppError
from src.domain.models import (
    TimelineCreate,
    TimelineTaskCreate,
    TimelineTaskPatch,
)
from src.infrastructure import pdf_tools
from src.infrastructure.fmt import fmt_date_au, is_overdue
from src.services import action_service, ai_workflow_service, timeline_service
from src.services.ai_workflow_service import (
    parse_timeline_import,
    parse_timeline_risk_analysis,
    parse_timeline_smart_checklist,
)
from src.ui._components import empty_state, render_back_breadcrumb

# ─── Constants ───────────────────────────────────────────────────────────────

_TRADES = [
    "Mechanical", "Electrical", "Hydraulic", "Fire",
    "Controls/BMS", "Commissioning", "Procurement", "Other",
]
_TASK_TYPES = ["task", "milestone", "delivery", "bottleneck"]
_STATUSES = ["Not Started", "In Progress", "Done", "Blocked"]
_PRIORITIES = ["Low", "Medium", "High", "Critical"]

_TYPE_ICON = {
    "task": "🔧",
    "milestone": "🏁",
    "delivery": "🚚",
    "bottleneck": "🚧",
}
_STATUS_COLOUR = {
    "Not Started": "#9CA3AF",
    "In Progress": "#3B82F6",
    "Done": "#10B981",
    "Blocked": "#EF4444",
}
_PRIORITY_COLOUR = {
    "Low": "#9CA3AF",
    "Medium": "#F59E0B",
    "High": "#F97316",
    "Critical": "#EF4444",
}
_HEALTH_COLOUR = {
    "On Track": "#10B981",
    "At Risk": "#F59E0B",
    "Critical": "#EF4444",
}
_SEVERITY_COLOUR = {
    "Low": "#9CA3AF",
    "Medium": "#F59E0B",
    "High": "#F97316",
    "Critical": "#EF4444",
}

# Palette for timeline colour-coding in Gantt
_DEFAULT_COLOURS = [
    "#4A90D9", "#E67E22", "#27AE60", "#8E44AD",
    "#E74C3C", "#16A085", "#2C3E50", "#F39C12",
]

_ACTOR = "local_user"


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _days_between(start: str, end: str) -> int:
    try:
        s = date.fromisoformat(start)
        e = date.fromisoformat(end)
        return max(1, (e - s).days + 1)
    except (ValueError, TypeError):
        return 1


def _progress_pct(items: list[dict]) -> int:
    if not items:
        return 0
    done = sum(1 for i in items if i.get("checked"))
    return int(done / len(items) * 100)


def _badge(label: str, colour: str) -> str:
    return (
        f"<span style='background:{colour};color:#fff;border-radius:4px;"
        f"padding:2px 8px;font-size:0.78rem;font-weight:600'>{escape(label)}</span>"
    )


def _fmt_date(iso: str | None) -> str:
    if not iso:
        return "—"
    try:
        return fmt_date_au(date.fromisoformat(iso))
    except (ValueError, TypeError):
        return iso or "—"


def _detect_action_task_drift(action: dict, task: dict) -> list[str]:
    diffs: list[str] = []
    if (action.get("title") or "").strip() != (task.get("title") or "").strip():
        diffs.append("title")
    action_due = (action.get("due_date") or "")[:10]
    task_end = (task.get("end_date") or "")[:10]
    if action_due and task_end and action_due != task_end:
        diffs.append("due date")
    if (action.get("priority") or "Medium") != (task.get("priority") or "Medium"):
        diffs.append("priority")
    action_trade = action.get("trade") or "Other"
    task_trade = task.get("trade") or "Other"
    if action_trade != task_trade:
        diffs.append("trade")
    return diffs


def _classify_action_sync(project_id: str, actions: list[dict]) -> dict[str, list[dict]]:
    classified: dict[str, list[dict]] = {
        "not_on_timeline": [],
        "synced": [],
        "out_of_date": [],
    }
    for action in actions:
        linked = timeline_service.list_tasks_for_action(project_id, action["action_id"])
        enriched = {**action, "_timeline_tasks": linked}
        if not linked:
            classified["not_on_timeline"].append(enriched)
            continue
        diffs = sorted({d for task in linked for d in _detect_action_task_drift(action, task)})
        enriched["_timeline_diffs"] = diffs
        if diffs:
            classified["out_of_date"].append(enriched)
        else:
            classified["synced"].append(enriched)
    return classified


# ─── Timeline management sidebar panel ───────────────────────────────────────


def _render_timeline_selector(project_id: str) -> tuple[list[dict], str | None]:
    """Render timeline list + create/delete. Returns (all_timelines, selected_id)."""
    all_tls = timeline_service.list_timelines(project_id)

    col_sel, col_new = st.columns([3, 1])
    with col_new:
        if st.button("＋ New timeline", use_container_width=True, key="tl_new_btn"):
            st.session_state["tl_show_create"] = True

    if st.session_state.get("tl_show_create"):
        with st.form("tl_create_form", clear_on_submit=True):
            st.markdown("**Create timeline**")
            c1, c2 = st.columns([3, 1])
            with c1:
                tl_name = st.text_input("Name*", placeholder="e.g. Install Team")
            with c2:
                # Pick next colour from palette
                idx = len(all_tls) % len(_DEFAULT_COLOURS)
                tl_colour = st.color_picker("Colour", _DEFAULT_COLOURS[idx])
            tl_desc = st.text_input("Description (optional)")
            sub_col, cancel_col = st.columns(2)
            submitted = sub_col.form_submit_button("Create", use_container_width=True)
            cancelled = cancel_col.form_submit_button(
                "Cancel", use_container_width=True, type="secondary"
            )
        if submitted:
            try:
                timeline_service.create_timeline(
                    project_id,
                    TimelineCreate(
                        name=tl_name,
                        description=tl_desc or None,
                        colour=tl_colour,
                    ),
                    actor=_ACTOR,
                )
                st.session_state.pop("tl_show_create", None)
                st.success(f"Timeline '{tl_name}' created.")
                st.rerun()
            except AppError as exc:
                st.error(exc.message)
        if cancelled:
            st.session_state.pop("tl_show_create", None)
            st.rerun()

    with col_sel:
        options = ["All Timelines"] + [t["name"] for t in all_tls]
        sel = st.selectbox(
            "View",
            options,
            key="tl_view_select",
            label_visibility="collapsed",
        )

    selected_id: str | None = None
    if sel != "All Timelines":
        matched = [t for t in all_tls if t["name"] == sel]
        if matched:
            selected_id = matched[0]["timeline_id"]

    # Delete button (only when a specific timeline is selected)
    if selected_id:
        tl_row = next((t for t in all_tls if t["timeline_id"] == selected_id), None)
        if tl_row:
            if st.button(
                f"🗑 Delete '{tl_row['name']}'",
                key=f"del_tl_{selected_id}",
                type="secondary",
            ):
                st.session_state["tl_confirm_delete"] = selected_id

            if st.session_state.get("tl_confirm_delete") == selected_id:
                st.warning(
                    f"Delete **{tl_row['name']}** and all its tasks? "
                    "This cannot be undone."
                )
                c_yes, c_no = st.columns(2)
                if c_yes.button("Yes, delete", key="tl_del_yes", type="primary"):
                    try:
                        timeline_service.delete_timeline(
                            project_id, selected_id, actor=_ACTOR
                        )
                        st.session_state.pop("tl_confirm_delete", None)
                        st.session_state["tl_view_select"] = "All Timelines"
                        st.success("Timeline deleted.")
                        st.rerun()
                    except AppError as exc:
                        st.error(exc.message)
                if c_no.button("Cancel", key="tl_del_no"):
                    st.session_state.pop("tl_confirm_delete", None)
                    st.rerun()

    return all_tls, selected_id


# ─── Gantt chart tab ──────────────────────────────────────────────────────────


@st.cache_data(ttl=60, show_spinner=False)
def _build_gantt_figure(
    tasks_json: str,
    timelines_json: str,
    today_iso: str,
    color_by: str = "Status",
) -> tuple[go.Figure, list[dict], int] | None:
    """Build the Plotly Gantt figure from serialized task + timeline data.

    Cached for 60 s so repeated reruns (widget interactions on other tabs)
    don't rebuild the entire shape/annotation tree from scratch each time.
    Returns (figure, ordered_rows, n_tasks) or None if there are no tasks.
    """
    import json as _json
    from collections import defaultdict

    tasks = _json.loads(tasks_json)
    all_timelines = _json.loads(timelines_json)
    today = date.fromisoformat(today_iso)

    if not tasks:
        return None

    tl_name_map: dict[str, str] = {t["timeline_id"]: t["name"] for t in all_timelines}
    team_colors = [
        "#4E79A7", "#F28E2B", "#E15759", "#76B7B2",
        "#59A14F", "#EDC948", "#B07AA1", "#FF9DA7",
    ]
    team_color_map: dict[str, str] = {}

    groups: dict[str, list[dict]] = defaultdict(list)
    for t in tasks:
        groups[tl_name_map.get(t["timeline_id"], "Unknown")].append(t)

    def _group_sort(name: str) -> tuple[int, str]:
        return (1 if name.lower() == "action register" else 0, name.lower())

    ordered: list[dict] = []
    group_info: list[tuple[str, int, int]] = []

    for tl_name in sorted(groups, key=_group_sort):
        first = len(ordered)
        for t in sorted(groups[tl_name], key=lambda x: x["start_date"]):
            try:
                s = date.fromisoformat(t["start_date"])
                e = date.fromisoformat(t["end_date"])
            except ValueError:
                s = today
                e = today + timedelta(days=1)
            if e <= s:
                e = s + timedelta(days=1)
            status = t["status"]
            team_key = (
                t.get("location")
                or t.get("trade")
                or tl_name_map.get(t["timeline_id"], "Unassigned")
            )
            if team_key not in team_color_map:
                team_color_map[team_key] = team_colors[
                    len(team_color_map) % len(team_colors)
                ]
            # Use shared overdue predicate (src.infrastructure.fmt.is_overdue)
            # so Action Register and Timeline agree on what "overdue" means.
            overdue = is_overdue(
                e, status, closed_statuses=("Done", "Blocked")
            )
            ordered.append({
                "label": t["title"],
                "icon": _TYPE_ICON.get(t["task_type"], "🔧"),
                "start": s,
                "end": e,
                "status": status,
                "priority": t.get("priority") or "Medium",
                "trade": t.get("trade") or "—",
                "type": t["task_type"],
                "timeline": tl_name,
                "team": team_key,
                "overdue": overdue,
                "task_id": t["task_id"],
            })
        group_info.append((tl_name, first, len(ordered) - 1))

    n = len(ordered)
    if n == 0:
        return None

    all_starts = [r["start"] for r in ordered]
    all_ends = [r["end"] for r in ordered]
    x_min = min(all_starts) - timedelta(days=3)
    x_max = max(all_ends) + timedelta(days=7)

    BAR_H = 0.62
    ROW_PX = 46

    fig = go.Figure()

    hover_x, hover_y, hover_text = [], [], []
    for i, row in enumerate(ordered):
        mid = row["start"] + (row["end"] - row["start"]) / 2
        hover_x.append(mid)
        hover_y.append(i)
        status_emoji = {"Not Started": "⬜", "In Progress": "🔵", "Done": "✅", "Blocked": "🔴"}.get(row["status"], "")
        overdue_txt = " ⚠ OVERDUE" if row["overdue"] else ""
        hover_text.append(
            f"<b>{row['icon']} {row['label']}</b>{overdue_txt}<br>"
            f"{status_emoji} {row['status']} | {row['priority']}<br>"
            f"📅 {row['start'].strftime('%d/%m/%Y')} → {row['end'].strftime('%d/%m/%Y')}<br>"
            f"🔧 {row['trade']} | {row['timeline']}"
        )

    fig.add_trace(go.Scatter(
        x=hover_x, y=hover_y,
        mode="none",
        hovertext=hover_text,
        hoverinfo="text",
        showlegend=False,
    ))

    for i, row in enumerate(ordered):
        color = (
            team_color_map[row["team"]]
            if color_by == "Team / Area"
            else _STATUS_COLOUR[row["status"]]
        )
        border_color = "#DC2626" if row["overdue"] else "rgba(255,255,255,0.4)"
        border_w = 2 if row["overdue"] else 1
        if row["type"] == "milestone":
            # Milestone: vertical dashed gold line + label annotation
            fig.add_shape(
                type="line",
                x0=row["start"], x1=row["start"],
                y0=i - BAR_H, y1=i + BAR_H,
                line=dict(color="#F59E0B", dash="dash", width=3),
                layer="above",
            )
            short = (row["label"])[:28]
            fig.add_annotation(
                x=row["start"],
                y=i,
                text=f"🏁 <b>{short}</b>",
                showarrow=False,
                font=dict(color="#F59E0B", size=11, family="Arial, sans-serif"),
                xanchor="left",
                yanchor="middle",
                bgcolor="rgba(0,0,0,0.55)",
                borderpad=2,
            )
        else:
            fig.add_shape(
                type="rect",
                x0=row["start"], x1=row["end"],
                y0=i - BAR_H / 2, y1=i + BAR_H / 2,
                fillcolor=color,
                line=dict(color=border_color, width=border_w),
                layer="above",
            )
            short = (row["icon"] + " " + row["label"])[:34]
            fig.add_annotation(
                x=row["start"] + (row["end"] - row["start"]) * 0.5,
                y=i,
                text=f"<b>{short}</b>",
                showarrow=False,
                font=dict(color="white", size=11, family="Arial, sans-serif"),
                xanchor="center",
                yanchor="middle",
                bgcolor="rgba(0,0,0,0)",
                borderpad=0,
            )

    GROUP_COLOURS = [
        "rgba(59,130,246,0.06)",
        "rgba(16,185,129,0.06)",
        "rgba(139,92,246,0.06)",
        "rgba(236,72,153,0.06)",
    ]
    for gi, (tl_name, fi, li) in enumerate(group_info):
        band_color = (
            "rgba(245,158,11,0.08)"
            if tl_name.lower() == "action register"
            else GROUP_COLOURS[gi % len(GROUP_COLOURS)]
        )
        fig.add_hrect(y0=fi - 0.5, y1=li + 0.5, fillcolor=band_color, line_width=0, layer="below")
        if li < n - 1:
            fig.add_shape(
                type="line",
                x0=x_min, x1=x_max,
                y0=li + 0.5, y1=li + 0.5,
                line=dict(color="#D1D5DB", width=1, dash="dot"),
                layer="below",
            )
        fig.add_annotation(
            xref="paper", x=0,
            y=(fi + li) / 2,
            text=f"<b>{escape(tl_name)}</b>",
            showarrow=False,
            xanchor="left",
            yanchor="middle",
            font=dict(size=10, color="#374151"),
            bgcolor="rgba(255,255,255,0)",
        )

    if x_min <= today <= x_max:
        fig.add_shape(
            type="line",
            x0=today, x1=today,
            y0=-0.5, y1=n - 0.5,
            line=dict(color="#DC2626", width=2, dash="dot"),
            layer="above",
        )
        fig.add_annotation(
            x=today, y=-0.5,
            text=f"<b>Today<br>{today.strftime('%d/%m')}</b>",
            showarrow=False,
            yanchor="top",
            font=dict(color="#DC2626", size=10),
            bgcolor="rgba(255,255,255,0.8)",
            bordercolor="#DC2626",
            borderwidth=1,
            borderpad=3,
        )

    tick_labels = [
        f"{r['icon']} {r['label'][:28]}{'…' if len(r['label']) > 28 else ''}"
        for r in ordered
    ]
    chart_height = max(380, ROW_PX * n + 130)

    fig.update_layout(
        height=chart_height,
        margin=dict(l=220, r=30, t=30, b=50),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="#FFFFFF",
        font=dict(family="Arial, sans-serif"),
        hoverlabel=dict(bgcolor="white", font_size=12, bordercolor="#E5E7EB"),
        showlegend=False,
        xaxis=dict(
            type="date",
            range=[x_min, x_max],
            tickformat="%d %b '%y",
            tickfont=dict(size=11, color="#6B7280"),
            gridcolor="#F3F4F6",
            showgrid=True,
            zeroline=False,
        ),
        yaxis=dict(
            tickmode="array",
            tickvals=list(range(n)),
            ticktext=tick_labels,
            tickfont=dict(size=12, color="#111827"),
            range=[n - 0.5, -0.5],
            showgrid=False,
            zeroline=False,
            automargin=True,
        ),
    )

    return fig, ordered, n


def _render_gantt_tab(
    project_id: str,
    all_timelines: list[dict],
    selected_timeline_id: str | None,
) -> None:
    """Render a custom Gantt chart using Plotly shapes — always visible bars."""
    if not all_timelines:
        empty_state(
            "Timeline",
            "No timeline yet",
            "Create a project timeline to track team milestones and deliveries.",
        )
        return

    all_tasks = timeline_service.list_tasks(project_id, timeline_id=selected_timeline_id)
    if not all_tasks:
        empty_state(
            "Tasks",
            "No tasks in this view",
            "Add tasks in the Tasks tab to build the programme.",
        )
        return

    # Colour-by toggle
    color_by = st.radio(
        "Colour by",
        ["Status", "Team / Area"],
        horizontal=True,
        key="tl_color_by",
    )

    # Gantt-level filter controls
    filt_col1, filt_col2, today_col = st.columns([2, 2, 1])
    all_trades_in_view = sorted({t.get("trade") or "—" for t in all_tasks})
    filt_trade = filt_col1.selectbox(
        "Trade", ["All trades"] + all_trades_in_view, key="gantt_filt_trade"
    )
    filt_type = filt_col2.selectbox(
        "Type", ["All types"] + _TASK_TYPES, key="gantt_filt_type"
    )
    jump_today = today_col.button("📅 Today", key="gantt_jump_today", use_container_width=True, help="Scroll chart to today")

    tasks = all_tasks
    if filt_trade != "All trades":
        tasks = [t for t in tasks if (t.get("trade") or "—") == filt_trade]
    if filt_type != "All types":
        tasks = [t for t in tasks if t.get("task_type", "task") == filt_type]

    if not tasks:
        st.info("No tasks match the current filters.", icon="📅")
        return

    today = date.today()
    today_str = today.isoformat()

    result = _build_gantt_figure(
        json.dumps(tasks, default=str),
        json.dumps(all_timelines, default=str),
        today_str,
        color_by,
    )
    if result is None:
        st.info("No tasks to display.", icon="📅")
        return

    fig, ordered, n = result

    if jump_today:
        fig.update_layout(
            xaxis_range=[
                (today - timedelta(days=14)).isoformat(),
                (today + timedelta(days=45)).isoformat(),
            ]
        )

    if color_by == "Team / Area":
        # Build team-colour map and show a team legend
        _TEAM_COLORS = [
            "#4E79A7", "#F28E2B", "#E15759", "#76B7B2",
            "#59A14F", "#EDC948", "#B07AA1", "#FF9DA7",
        ]
        tl_name_map_for_legend = {t["timeline_id"]: t["name"] for t in all_timelines}
        unique_teams: list[str] = []
        for t in tasks:
            team = (
                t.get("location")
                or t.get("trade")
                or tl_name_map_for_legend.get(t.get("timeline_id", ""), "Unknown")
            )
            if team not in unique_teams:
                unique_teams.append(team)
        team_colour_map = {
            team: _TEAM_COLORS[i % len(_TEAM_COLORS)]
            for i, team in enumerate(unique_teams)
        }
        legend_html = " &nbsp;".join(
            f'<span style="background:{c};color:white;padding:3px 10px;border-radius:12px;font-size:12px">'
            f'{escape(s)}</span>'
            for s, c in team_colour_map.items()
        )
        st.markdown(
            "<small>Team / Area colours:</small><br/>"
            + legend_html,
            unsafe_allow_html=True,
        )
    else:
        legend_html = " &nbsp;".join(
            f'<span style="background:{c};color:white;padding:3px 10px;border-radius:12px;font-size:12px">'
            f'{s}</span>'
            for s, c in _STATUS_COLOUR.items()
        )
        st.markdown(legend_html, unsafe_allow_html=True)

    st.plotly_chart(fig, use_container_width=True, config={
        "displayModeBar": True,
        "modeBarButtonsToRemove": ["select2d", "lasso2d"],
        "displaylogo": False,
        "scrollZoom": True,
    })

    total = len(tasks)
    done = sum(1 for t in tasks if t["status"] == "Done")
    blocked = sum(1 for t in tasks if t["status"] == "Blocked")
    in_prog = sum(1 for t in tasks if t["status"] == "In Progress")
    overdue_count = sum(
        1 for t in tasks
        if t["status"] not in ("Done", "Blocked") and t["end_date"] < today_str
    )
    pct = int(done / total * 100) if total else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total tasks", total)
    c2.metric("In Progress", in_prog)
    c3.metric("Done", f"{done} ({pct}%)")
    c4.metric("Blocked 🚧", blocked,
              delta=f"{blocked} blocked" if blocked else None, delta_color="inverse")
    c5.metric("Overdue ⚠", overdue_count,
              delta=f"{overdue_count} overdue" if overdue_count else None, delta_color="inverse")


# ─── Task list tab ────────────────────────────────────────────────────────────


def _render_task_form(
    project_id: str,
    all_timelines: list[dict],
    selected_timeline_id: str | None,
    *,
    edit_task: dict | None = None,
) -> None:
    """Render add/edit task form. edit_task=None → create mode."""
    is_edit = edit_task is not None
    form_key = f"task_form_edit_{edit_task['task_id']}" if is_edit else "task_form_add"
    title_text = "Edit task" if is_edit else "Add task"

    # Pre-populate when navigating from Action Register (create mode only)
    _action_prefill = (
        st.session_state.pop("_timeline_new_task_prefill", None) or {}
        if not is_edit
        else {}
    )
    _prefill_source_action = _action_prefill.get("source_action_id")
    if _prefill_source_action:
        st.info(
            f"Creating task from Action Register · action `{_prefill_source_action}`",
            icon="⚡",
        )

    with st.form(form_key, clear_on_submit=not is_edit):
        st.markdown(f"**{title_text}**")
        row1_c1, row1_c2 = st.columns([3, 1])
        with row1_c1:
            title = st.text_input(
                "Title*",
                value=edit_task["title"] if is_edit else _action_prefill.get("title", ""),
                placeholder="e.g. Install FCU — Level 3",
            )
        with row1_c2:
            task_type = st.selectbox(
                "Type",
                _TASK_TYPES,
                index=_TASK_TYPES.index(edit_task["task_type"]) if is_edit else 0,
                format_func=lambda x: f"{_TYPE_ICON.get(x, '🔧')} {x.capitalize()}",
            )

        row2_c1, row2_c2, row2_c3 = st.columns(3)
        with row2_c1:
            # Timeline selector (only when no specific timeline selected)
            tl_names = [t["name"] for t in all_timelines]
            if all_timelines:
                default_tl = 0
                if is_edit:
                    for i, t in enumerate(all_timelines):
                        if t["timeline_id"] == edit_task.get("timeline_id"):
                            default_tl = i
                            break
                elif selected_timeline_id:
                    for i, t in enumerate(all_timelines):
                        if t["timeline_id"] == selected_timeline_id:
                            default_tl = i
                            break
                tl_name_sel = st.selectbox("Timeline*", tl_names, index=default_tl)
                tl_sel_id = next(
                    (t["timeline_id"] for t in all_timelines if t["name"] == tl_name_sel),
                    all_timelines[0]["timeline_id"],
                )
            else:
                st.info("Create a timeline first.")
                return
        with row2_c2:
            trade = st.selectbox(
                "Trade",
                ["(none)"] + _TRADES,
                index=(
                    (["(none)"] + _TRADES).index(edit_task["trade"])
                    if is_edit and edit_task.get("trade") in _TRADES
                    else (
                        (["(none)"] + _TRADES).index(_action_prefill.get("trade"))
                        if _action_prefill.get("trade") in _TRADES
                        else 0
                    )
                ),
            )
        with row2_c3:
            priority_default = _action_prefill.get("priority", "High")
            priority = st.selectbox(
                "Priority",
                _PRIORITIES,
                index=(
                    _PRIORITIES.index(edit_task["priority"])
                    if is_edit
                    else (
                        _PRIORITIES.index(priority_default)
                        if priority_default in _PRIORITIES
                        else 2
                    )
                ),
            )

        row3_c1, row3_c2 = st.columns(2)
        with row3_c1:
            default_start = (
                date.fromisoformat(edit_task["start_date"])
                if is_edit
                else date.today()
            )
            if not is_edit and _action_prefill.get("due_date"):
                try:
                    default_start = max(
                        date.today(),
                        date.fromisoformat(_action_prefill["due_date"][:10])
                        - timedelta(days=7),
                    )
                except (TypeError, ValueError):
                    default_start = date.today()
            start_date = st.date_input("Start date*", value=default_start)
        with row3_c2:
            default_end = (
                date.fromisoformat(edit_task["end_date"])
                if is_edit
                else date.today() + timedelta(days=7)
            )
            if not is_edit and _action_prefill.get("due_date"):
                try:
                    default_end = date.fromisoformat(_action_prefill["due_date"][:10])
                except (TypeError, ValueError):
                    default_end = date.today() + timedelta(days=7)
            end_date = st.date_input("End date*", value=default_end)

        row4_c1, row4_c2 = st.columns([2, 1])
        with row4_c1:
            status = st.selectbox(
                "Status",
                _STATUSES,
                index=_STATUSES.index(edit_task["status"]) if is_edit else 0,
            )
        with row4_c2:
            location = st.text_input(
                "Location",
                value=edit_task.get("location") or "" if is_edit else "",
                placeholder="e.g. Level 3 Plant Room",
            )

        description = st.text_area(
            "Description",
            value=edit_task.get("description") or "" if is_edit else "",
            height=80,
            placeholder="Optional notes, scope, references...",
        )

        blocking_note = None
        expected_unblock = None
        if status == "Blocked" or (is_edit and edit_task.get("blocking_note")):
            st.markdown("**Blocking detail**")
            blocking_note = st.text_area(
                "What is blocking this task?",
                value=edit_task.get("blocking_note") or "" if is_edit else "",
                height=70,
                placeholder="e.g. Waiting for waterproofer in Room 301 to complete.",
            )
            expected_unblock = st.date_input(
                "Expected unblock date",
                value=(
                    date.fromisoformat(edit_task["expected_unblock_date"])
                    if is_edit and edit_task.get("expected_unblock_date")
                    else None
                ),
            )

        sub_col, cancel_col = st.columns(2)
        submitted = sub_col.form_submit_button(
            "Save task" if is_edit else "Add task",
            use_container_width=True,
            type="primary",
        )
        cancelled = cancel_col.form_submit_button(
            "Cancel", use_container_width=True, type="secondary"
        )

    if submitted:
        try:
            trade_val = None if trade == "(none)" else trade
            if is_edit:
                timeline_service.patch_task(
                    project_id,
                    edit_task["task_id"],
                    TimelineTaskPatch(
                        title=title,
                        description=description or None,
                        trade=trade_val,
                        task_type=task_type,
                        start_date=start_date,
                        end_date=end_date,
                        status=status,
                        priority=priority,
                        location=location or None,
                        blocking_note=blocking_note or None,
                        expected_unblock_date=expected_unblock if blocking_note else None,
                    ),
                    actor=_ACTOR,
                )
                st.session_state.pop(f"edit_task_{edit_task['task_id']}", None)
                st.toast("Task updated.")
            else:
                timeline_service.create_task(
                    project_id,
                    tl_sel_id,
                    TimelineTaskCreate(
                        title=title,
                        description=description or None,
                        trade=trade_val,
                        task_type=task_type,
                        start_date=start_date,
                        end_date=end_date,
                        status=status,
                        priority=priority,
                        location=location or None,
                        blocking_note=blocking_note or None,
                        expected_unblock_date=expected_unblock if blocking_note else None,
                        source_action_id=_prefill_source_action or None,
                    ),
                    actor=_ACTOR,
                )
                st.session_state.pop("show_add_task", None)
                st.toast(f"Task '{title}' added.")
            st.rerun()
        except AppError as exc:
            st.error(exc.message)

    if cancelled:
        if is_edit:
            st.session_state.pop(f"edit_task_{edit_task['task_id']}", None)
        else:
            st.session_state.pop("show_add_task", None)
        st.rerun()


def _render_checklist_panel(
    project_id: str,
    task: dict,
) -> None:
    """Render the checklist panel inside a task expander."""
    task_id = task["task_id"]
    items = timeline_service.list_checklist(project_id, task_id)
    done_count = sum(1 for i in items if i["checked"])
    total = len(items)

    if total:
        pct = int(done_count / total * 100)
        st.progress(pct / 100, text=f"{done_count}/{total} items complete")

    for item in items:
        item_id = item["item_id"]
        col_chk, col_del = st.columns([10, 1])
        with col_chk:
            checked = st.checkbox(
                item["label"],
                value=bool(item["checked"]),
                key=f"chk_{item_id}",
            )
        with col_del:
            if st.button("✕", key=f"del_chk_{item_id}", help="Remove item"):
                try:
                    timeline_service.delete_checklist_item(
                        project_id, item_id, actor=_ACTOR
                    )
                    st.rerun()
                except AppError as exc:
                    st.error(exc.message)
        # Handle toggle (detects change via session state delta)
        prev_key = f"chk_prev_{item_id}"
        prev = st.session_state.get(prev_key, bool(item["checked"]))
        if checked != prev:
            st.session_state[prev_key] = checked
            try:
                timeline_service.toggle_checklist_item(
                    project_id, item_id, checked, actor=_ACTOR
                )
                st.rerun()
            except AppError as exc:
                st.error(exc.message)

    # Add new item
    with st.form(f"chk_add_{task_id}", clear_on_submit=True):
        c_inp, c_btn = st.columns([5, 1])
        with c_inp:
            new_label = st.text_input(
                "Add step",
                placeholder="e.g. Verify pipework pressure test",
                label_visibility="collapsed",
            )
        with c_btn:
            add_clicked = st.form_submit_button("＋ Add", use_container_width=True)
    if add_clicked and new_label.strip():
        try:
            timeline_service.add_checklist_item(
                project_id,
                task_id,
                new_label.strip(),
                actor=_ACTOR,
                sort_order=len(items),
            )
            st.rerun()
        except AppError as exc:
            st.error(exc.message)

    # AI smart checklist button
    _render_smart_checklist_panel(project_id, task, items)


def _render_smart_checklist_panel(
    project_id: str,
    task: dict,
    existing_items: list[dict],
) -> None:
    """AI: generate a smart checklist for this task."""
    task_id = task["task_id"]
    ai_key = f"ai_checklist_{task_id}"

    from src.services import local_ai_service
    ai_ready = local_ai_service.check_status().available

    if not ai_ready:
        return

    st.divider()
    st.caption(
        "🤖 **AI: Generate smart checklist** — advisory only. "
        "Review and click Accept to replace current checklist, or dismiss."
    )
    if st.button(
        "✨ Generate checklist with AI",
        key=f"gen_chk_{task_id}",
        use_container_width=False,
    ):
        context = {
            "task_title": task["title"],
            "task_type": task["task_type"],
            "trade": task.get("trade") or "General",
            "description": task.get("description") or "",
            "location": task.get("location") or "",
            "priority": task["priority"],
        }
        try:
            with st.spinner("Generating checklist..."):
                result = ai_workflow_service.timeline_smart_checklist(
                    project_id, context, actor=_ACTOR
                )
            items_parsed = parse_timeline_smart_checklist(result.content)
            if items_parsed:
                st.session_state[ai_key] = items_parsed
            else:
                st.warning("AI returned an empty checklist. Try again.")
        except AppError as exc:
            st.error(exc.message)

    draft_items = st.session_state.get(ai_key)
    if draft_items:
        st.markdown("**AI suggested steps** (review before accepting):")
        for item in draft_items:
            cat_colour = {
                "Safety": "#EF4444",
                "Preparation": "#8B5CF6",
                "Installation": "#3B82F6",
                "Testing": "#10B981",
                "Commissioning": "#F59E0B",
                "Documentation": "#6B7280",
                "Inspection": "#0EA5E9",
                "Handover": "#059669",
            }.get(item.get("category", ""), "#9CA3AF")
            st.markdown(
                f"<span style='color:{cat_colour};font-weight:600'>"
                f"[{escape(item['category'])}]</span> {escape(item['label'])}",
                unsafe_allow_html=True,
            )
        c_accept, c_dismiss = st.columns(2)
        if c_accept.button(
            "✅ Accept & replace checklist",
            key=f"accept_chk_{task_id}",
            type="primary",
            use_container_width=True,
        ):
            labels = [item["label"] for item in draft_items]
            try:
                timeline_service.replace_checklist(
                    project_id, task_id, labels, actor=_ACTOR
                )
                st.session_state.pop(ai_key, None)
                st.toast("Checklist updated from AI draft.")
                st.rerun()
            except AppError as exc:
                st.error(exc.message)
        if c_dismiss.button(
            "Dismiss",
            key=f"dismiss_chk_{task_id}",
            use_container_width=True,
        ):
            st.session_state.pop(ai_key, None)
            st.rerun()


def _render_tasks_tab(
    project_id: str,
    all_timelines: list[dict],
    selected_timeline_id: str | None,
) -> None:
    """Task list with expandable cards + inline checklist."""
    if not all_timelines:
        st.info("Create a timeline first using the selector above.", icon="📅")
        return

    # Add task button
    col_search, col_add = st.columns([3, 1])
    with col_search:
        search = st.text_input(
            "Search tasks",
            placeholder="Filter by title, trade, or location...",
            label_visibility="collapsed",
            key="tl_task_search",
        )
    with col_add:
        if st.button("＋ Add task", use_container_width=True, key="add_task_btn", type="primary"):
            st.session_state["show_add_task"] = True

    # Filters row
    f1, f2, f3 = st.columns(3)
    with f1:
        filt_status = st.selectbox(
            "Status filter",
            ["All"] + _STATUSES,
            key="tl_filt_status",
            label_visibility="collapsed",
        )
    with f2:
        filt_type = st.selectbox(
            "Type filter",
            ["All types"] + [t.capitalize() for t in _TASK_TYPES],
            key="tl_filt_type",
            label_visibility="collapsed",
        )
    with f3:
        filt_priority = st.selectbox(
            "Priority filter",
            ["All priorities"] + _PRIORITIES,
            key="tl_filt_priority",
            label_visibility="collapsed",
        )

    if st.session_state.get("show_add_task"):
        _render_task_form(
            project_id, all_timelines, selected_timeline_id, edit_task=None
        )

    tasks = timeline_service.list_tasks(
        project_id,
        timeline_id=selected_timeline_id,
        status_filter=None if filt_status == "All" else filt_status,
        task_type_filter=(
            None if filt_type == "All types"
            else filt_type.lower()
        ),
    )

    # Priority filter (done in Python since it's already cheap)
    if filt_priority != "All priorities":
        tasks = [t for t in tasks if t["priority"] == filt_priority]

    # Search filter
    if search.strip():
        q = search.strip().lower()
        tasks = [
            t for t in tasks
            if q in t["title"].lower()
            or q in (t.get("trade") or "").lower()
            or q in (t.get("location") or "").lower()
        ]

    if not tasks:
        st.info("No tasks match the current filters.", icon="📋")
        return

    # Group by timeline for multi-timeline view
    tl_name_map = {t["timeline_id"]: t["name"] for t in all_timelines}
    tl_colour_map = {t["timeline_id"]: t["colour"] for t in all_timelines}

    grouped: dict[str, list[dict]] = {}
    for task in tasks:
        tl_id = task["timeline_id"]
        grouped.setdefault(tl_id, []).append(task)

    for tl_id, tl_tasks in grouped.items():
        tl_name = tl_name_map.get(tl_id, "Unknown")
        tl_colour = tl_colour_map.get(tl_id, "#4A90D9")
        if selected_timeline_id is None:
            # Show group header
            st.markdown(
                f"<div style='border-left:4px solid {tl_colour};padding-left:10px;"
                f"margin:12px 0 6px'><strong>{escape(tl_name)}</strong> "
                f"<span style='color:#888'>({len(tl_tasks)} tasks)</span></div>",
                unsafe_allow_html=True,
            )
        for task in tl_tasks:
            _render_task_card(project_id, task, all_timelines, selected_timeline_id)


def _render_task_card(
    project_id: str,
    task: dict,
    all_timelines: list[dict],
    selected_timeline_id: str | None,
) -> None:
    """Render a single expandable task card."""
    task_id = task["task_id"]
    status = task["status"]
    priority = task["priority"]
    task_type = task["task_type"]
    icon = _TYPE_ICON.get(task_type, "🔧")

    checklist_items = timeline_service.list_checklist(project_id, task_id)
    chk_pct = _progress_pct(checklist_items)
    chk_text = (
        f" · ✅ {sum(1 for i in checklist_items if i['checked'])}/{len(checklist_items)}"
        if checklist_items
        else ""
    )

    priority_col = _PRIORITY_COLOUR.get(priority, "#9CA3AF")

    # Auto-expand this card if it was targeted by a deep-link from Action Register
    _target_task = st.session_state.get("_timeline_task_select")
    auto_expand = _target_task == task_id
    if auto_expand:
        st.session_state.pop("_timeline_task_select", None)

    with st.expander(
        f"{icon} {task['title']}  [{status}]  {_fmt_date(task['start_date'])} → {_fmt_date(task['end_date'])}{chk_text}",
        expanded=auto_expand,
    ):
        # Metadata row
        m1, m2, m3, m4 = st.columns(4)
        m1.markdown(
            f"<small>**Type**</small><br/>{icon} {task_type.capitalize()}",
            unsafe_allow_html=True,
        )
        m2.markdown(
            f"<small>**Trade**</small><br/>{task.get('trade') or '—'}",
            unsafe_allow_html=True,
        )
        m3.markdown(
            f"<small>**Priority**</small><br/>"
            f"<span style='color:{priority_col};font-weight:600'>{priority}</span>",
            unsafe_allow_html=True,
        )
        m4.markdown(
            f"<small>**Location**</small><br/>{task.get('location') or '—'}",
            unsafe_allow_html=True,
        )

        if task.get("description"):
            st.caption(task["description"])

        if task.get("blocking_note"):
            st.warning(
                f"🚧 **Blocked:** {task['blocking_note']}"
                + (
                    f"  \n📅 Expected lift: {_fmt_date(task.get('expected_unblock_date'))}"
                    if task.get("expected_unblock_date")
                    else ""
                ),
                icon="🚧",
            )

        # Action Register link — show badge + "Go to Action" when linked
        if task.get("source_action_id"):
            src_col, go_col = st.columns([3, 1])
            src_col.caption(f"⚡ From Action Register · `{task['source_action_id']}`")
            if go_col.button(
                "Go to Action",
                key=f"tl_goto_action_{task_id}",
                use_container_width=True,
            ):
                from src.ui._components import navigate_with_prefill as _nav
                _nav(
                    "Action Register",
                    "actions_prefill",
                    {"entity_id": task["source_action_id"]},
                )

        # Progress bar if checklist exists
        if checklist_items:
            st.progress(chk_pct / 100, text=f"Checklist: {chk_pct}% complete")

        # Checklist section
        st.markdown("**Checklist**")
        _render_checklist_panel(project_id, task)

        # Edit / Delete buttons
        st.divider()
        btn_col1, btn_col2, _ = st.columns([1, 1, 4])
        if btn_col1.button("✏️ Edit", key=f"edit_btn_{task_id}", use_container_width=True):
            st.session_state[f"edit_task_{task_id}"] = True
        if btn_col2.button(
            "🗑 Delete",
            key=f"del_task_{task_id}",
            use_container_width=True,
            type="secondary",
        ):
            st.session_state[f"confirm_del_task_{task_id}"] = True

        if st.session_state.get(f"confirm_del_task_{task_id}"):
            st.warning("Delete this task and its checklist? Cannot be undone.")
            c_yes, c_no = st.columns(2)
            if c_yes.button("Yes, delete", key=f"del_task_yes_{task_id}"):
                try:
                    timeline_service.delete_task(project_id, task_id, actor=_ACTOR)
                    st.session_state.pop(f"confirm_del_task_{task_id}", None)
                    st.toast("Task deleted.")
                    st.rerun()
                except AppError as exc:
                    st.error(exc.message)
            if c_no.button("Cancel", key=f"del_task_no_{task_id}"):
                st.session_state.pop(f"confirm_del_task_{task_id}", None)
                st.rerun()

        if st.session_state.get(f"edit_task_{task_id}"):
            st.markdown("---")
            _render_task_form(
                project_id, all_timelines, selected_timeline_id, edit_task=task
            )


# ─── Bottlenecks tab ─────────────────────────────────────────────────────────


def _render_bottlenecks_tab(
    project_id: str,
    selected_timeline_id: str | None,
) -> None:
    """Show all blocked/bottleneck tasks with quick-unblock action."""
    blocked_tasks = timeline_service.list_tasks(
        project_id,
        timeline_id=selected_timeline_id,
        status_filter="Blocked",
    )
    bottleneck_tasks = timeline_service.list_tasks(
        project_id,
        timeline_id=selected_timeline_id,
        task_type_filter="bottleneck",
    )

    # Deduplicate by task_id
    seen = set()
    all_blocked: list[dict] = []
    for t in blocked_tasks + bottleneck_tasks:
        if t["task_id"] not in seen:
            all_blocked.append(t)
            seen.add(t["task_id"])

    if not all_blocked:
        st.success(
            "No blocked tasks or bottlenecks in the current view. "
            "The schedule looks clear! 🎉",
            icon="✅",
        )
        return

    st.markdown(
        f"**{len(all_blocked)} blocked / bottleneck task{'s' if len(all_blocked) != 1 else ''}**"
    )

    for task in all_blocked:
        task_id = task["task_id"]
        with st.container(border=True):
            c1, c2 = st.columns([5, 1])
            with c1:
                icon = _TYPE_ICON.get(task["task_type"], "🚧")
                st.markdown(
                    f"**{icon} {escape(task['title'])}**  \n"
                    f"📅 {_fmt_date(task['start_date'])} → {_fmt_date(task['end_date'])}  "
                    f"· Trade: {task.get('trade') or '—'}",
                    unsafe_allow_html=True,
                )
                if task.get("blocking_note"):
                    st.markdown(
                        f"<div style='background:#FEF3C7;padding:8px 12px;border-radius:6px;"
                        f"margin-top:6px;border-left:3px solid #F59E0B'>"
                        f"🚧 {escape(task['blocking_note'])}</div>",
                        unsafe_allow_html=True,
                    )
                if task.get("expected_unblock_date"):
                    st.caption(
                        f"Expected lift: {_fmt_date(task['expected_unblock_date'])}"
                    )
            with c2:
                if st.button(
                    "✅ Unblock",
                    key=f"unblock_{task_id}",
                    use_container_width=True,
                    type="primary",
                ):
                    try:
                        timeline_service.patch_task(
                            project_id,
                            task_id,
                            TimelineTaskPatch(
                                status="In Progress",
                                blocking_note=None,
                                expected_unblock_date=None,
                            ),
                            actor=_ACTOR,
                        )
                        st.toast(f"'{task['title']}' marked In Progress.")
                        st.rerun()
                    except AppError as exc:
                        st.error(exc.message)


# ─── AI Analysis tab ─────────────────────────────────────────────────────────


def _render_ai_tab(
    project_id: str,
    all_timelines: list[dict],
    selected_timeline_id: str | None,
) -> None:
    """AI schedule risk analysis panel."""
    st.markdown(
        "<span class='ds-badge' style='background:#EAF1F7;color:#1E466D'>"
        "Local AI · draft only</span>",
        unsafe_allow_html=True,
    )
    st.markdown("**AI: Schedule risk analysis**")
    st.caption(
        "Analyses all tasks in the current view for schedule risks, bottlenecks, "
        "and sequencing issues. Output is advisory only — nothing is saved automatically."
    )

    from src.services import local_ai_service
    status = local_ai_service.check_status()
    if not status.available:
        st.warning(status.message)
        return

    st.caption(f"AI ready: `{status.model}`")

    ai_key = "tl_risk_analysis"
    has_result = bool(st.session_state.get(ai_key))

    c_run, c_clear = st.columns([2, 1])
    run_label = "Regenerate analysis" if has_result else "▶ Analyse schedule"
    if c_run.button(run_label, use_container_width=True, type="primary", key="run_risk"):
        tasks = timeline_service.list_tasks(
            project_id, timeline_id=selected_timeline_id
        )
        if not tasks:
            st.warning("No tasks to analyse.")
            return
        tl_name_map = {t["timeline_id"]: t["name"] for t in all_timelines}
        task_summaries = [
            {
                "title": t["title"],
                "timeline": tl_name_map.get(t["timeline_id"], "Unknown"),
                "type": t["task_type"],
                "status": t["status"],
                "priority": t["priority"],
                "trade": t.get("trade") or "—",
                "start": t["start_date"],
                "end": t["end_date"],
                "location": t.get("location") or "",
                "blocking_note": t.get("blocking_note") or "",
                "expected_unblock_date": t.get("expected_unblock_date") or "",
            }
            for t in tasks[:50]  # cap for context window
        ]
        context = {
            "project_id": project_id,
            "view": "All Timelines" if not selected_timeline_id else "Single Timeline",
            "task_count": len(tasks),
            "tasks": task_summaries,
            "timelines": [t["name"] for t in all_timelines],
            "today": date.today().isoformat(),
        }
        try:
            with st.spinner("Analysing schedule..."):
                result = ai_workflow_service.timeline_risk_analysis(
                    project_id, context, actor=_ACTOR
                )
            st.session_state[ai_key] = result.content
            st.session_state[f"{ai_key}_model"] = result.model
            st.toast("Analysis complete. Review and act on the findings manually.")
        except AppError as exc:
            st.error(exc.message)
            return

    if has_result and c_clear.button("Clear", use_container_width=True, key="clear_risk"):
        st.session_state.pop(ai_key, None)
        st.rerun()

    raw = st.session_state.get(ai_key)
    if not raw:
        st.markdown(
            "<div class='ds-ai-shimmer'></div>",
            unsafe_allow_html=True,
        )
        return

    # Parse and render structured output
    parsed = parse_timeline_risk_analysis(raw)
    health = parsed.get("overall_health", "At Risk")
    health_col = _HEALTH_COLOUR.get(health, "#F59E0B")

    st.markdown(
        f"<div style='background:{health_col}22;border:1px solid {health_col};"
        f"border-radius:8px;padding:12px 16px;margin:8px 0'>"
        f"<strong style='color:{health_col}'>Schedule Health: {escape(health)}</strong><br/>"
        f"<span style='font-size:0.9rem'>{escape(parsed.get('summary', ''))}</span>"
        f"</div>",
        unsafe_allow_html=True,
    )

    risks = parsed.get("risks", [])
    if risks:
        st.markdown(f"**Risks identified ({len(risks)})**")
        for risk in risks:
            sev = risk.get("severity", "Medium")
            sev_col = _SEVERITY_COLOUR.get(sev, "#9CA3AF")
            with st.expander(
                f"{'🔴' if sev == 'Critical' else '🟠' if sev == 'High' else '🟡' if sev == 'Medium' else '⚪'} "
                f"{risk.get('title', 'Risk')}  [{sev}]",
                expanded=sev in ("Critical", "High"),
            ):
                cols = st.columns(3)
                cols[0].markdown(
                    f"**Type:** {risk.get('risk_type', '—')}  \n"
                    f"**Severity:** <span style='color:{sev_col};font-weight:600'>{sev}</span>",
                    unsafe_allow_html=True,
                )
                affected = risk.get("task_titles", [])
                if affected:
                    cols[1].markdown(
                        "**Affected tasks:**  \n" + "  \n".join(f"• {t}" for t in affected)
                    )
                st.markdown(f"**Detail:** {risk.get('detail', '')}")
                st.info(
                    f"💡 **Recommendation:** {risk.get('recommendation', '')}",
                    icon="💡",
                )

    positives = parsed.get("positive_observations", [])
    if positives:
        with st.expander("✅ Positive observations"):
            for p in positives:
                st.markdown(f"• {p}")

    focus = parsed.get("next_7_days_focus", [])
    if focus:
        st.markdown("**Next 7 days — top priorities:**")
        for i, f in enumerate(focus, 1):
            st.markdown(f"{i}. {f}")

    model_name = st.session_state.get(f"{ai_key}_model", "")
    if model_name:
        st.caption(
            f"⚠ **Draft only** — review all findings before acting. "
            f"Model: `{model_name}`"
        )


# ─── Page header ─────────────────────────────────────────────────────────────


# ─── Document import tab ──────────────────────────────────────────────────────

_IMPORT_ACCEPT = [".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx", ".xls"]
_MAX_IMPORT_CHARS = 6000  # cap to keep prompt within Gemma's context window


def _extract_uploaded_text(uploaded_file) -> str:
    """Extract text from a Streamlit UploadedFile for any supported type."""
    suffix = Path(uploaded_file.name).suffix.lower()
    raw_bytes = uploaded_file.read()

    if suffix == ".pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            tmp.write(raw_bytes)
            tmp_path = Path(tmp.name)
        try:
            text, status, _ = pdf_tools.extract_text(tmp_path)
            return text[:_MAX_IMPORT_CHARS] if status == TextDiffStatus.COMPLETED else ""
        finally:
            tmp_path.unlink(missing_ok=True)

    if suffix == ".docx":
        try:
            with zipfile.ZipFile(__import__("io").BytesIO(raw_bytes)) as archive:
                xml_bytes = archive.read("word/document.xml")
            root = ElementTree.fromstring(xml_bytes)
            texts = [
                n.text.strip()
                for n in root.iter()
                if n.tag.endswith("}t") and n.text and n.text.strip()
            ]
            return "\n".join(texts)[:_MAX_IMPORT_CHARS]
        except Exception:
            return ""

    if suffix in {".xlsx", ".xls"}:
        try:
            import io
            df = pd.read_excel(io.BytesIO(raw_bytes), sheet_name=0, header=None)
            lines = []
            for _, row in df.iterrows():
                lines.append(" | ".join(str(v) for v in row if pd.notna(v)))
            return "\n".join(lines)[:_MAX_IMPORT_CHARS]
        except Exception:
            return ""

    if suffix in {".csv"}:
        try:
            import io
            df = pd.read_csv(io.BytesIO(raw_bytes))
            return df.to_string(index=False)[:_MAX_IMPORT_CHARS]
        except Exception:
            return raw_bytes.decode("utf-8", errors="replace")[:_MAX_IMPORT_CHARS]

    # Plain text / markdown
    return raw_bytes.decode("utf-8", errors="replace")[:_MAX_IMPORT_CHARS]


def _render_import_preview(project_id: str, parsed: dict) -> None:
    """Render the AI import preview and the final Import button."""
    timelines = parsed.get("timelines") or []
    import_notes = parsed.get("import_notes") or ""

    if not timelines:
        st.warning(
            "Gemma could not extract any timelines from this document. "
            "Try a document with clearer dates and task descriptions.",
            icon="⚠️",
        )
        return

    total_tasks = sum(len(tl.get("tasks") or []) for tl in timelines)
    st.success(
        f"Gemma found **{len(timelines)} timeline{'s' if len(timelines) != 1 else ''}** "
        f"with **{total_tasks} task{'s' if total_tasks != 1 else ''}** total.",
        icon="✅",
    )
    if import_notes:
        st.caption(f"💬 {import_notes}")

    st.markdown("#### Preview — review before importing")

    _COLOUR_SWATCHES = [
        "#E74C3C", "#3498DB", "#2ECC71", "#F39C12", "#9B59B6", "#1ABC9C",
    ]
    for tl_idx, tl in enumerate(timelines):
        tasks = tl.get("tasks") or []
        with st.expander(
            f"**{tl['name']}** — {len(tasks)} task{'s' if len(tasks) != 1 else ''}",
            expanded=tl_idx == 0,
        ):
            if tl.get("description"):
                st.caption(tl["description"])
            if not tasks:
                st.info("No tasks extracted for this timeline.")
                continue
            rows = []
            for t in tasks:
                checklist_count = len(t.get("checklist") or [])
                rows.append({
                    "Type": _TYPE_ICON.get(t["task_type"], "🔧"),
                    "Title": t["title"],
                    "Trade": t.get("trade") or "—",
                    "Start": _fmt_date(t.get("start_date")),
                    "End": _fmt_date(t.get("end_date")),
                    "Priority": t.get("priority") or "Medium",
                    "Status": t.get("status") or "Not Started",
                    "Checklist": f"{checklist_count} item{'s' if checklist_count != 1 else ''}",
                })
            df = pd.DataFrame(rows)
            st.dataframe(df, use_container_width=True, hide_index=True)

    st.divider()

    c_import, c_discard = st.columns([2, 1])
    with c_import:
        if st.button(
            f"✅ Import {len(timelines)} timeline{'s' if len(timelines) != 1 else ''} "
            f"& {total_tasks} tasks",
            type="primary",
            use_container_width=True,
            key="tl_import_confirm",
        ):
            with st.spinner("Creating timelines and tasks…"):
                try:
                    result = timeline_service.bulk_import(
                        project_id, parsed, actor=_ACTOR
                    )
                    st.session_state.pop("tl_import_draft", None)
                    st.success(
                        f"✅ Imported **{result['timelines_created']}** new timelines "
                        f"and **{result['tasks_created']}** tasks. "
                        "Switch to the Gantt or Tasks tab to review.",
                        icon="🎉",
                    )
                    st.rerun()
                except AppError as exc:
                    st.error(exc.message)
    with c_discard:
        if st.button("🗑 Discard draft", use_container_width=True, key="tl_import_discard"):
            st.session_state.pop("tl_import_draft", None)
            st.rerun()


def _render_import_tab(project_id: str) -> None:
    """AI-powered document → timeline importer."""
    ai_available = config.settings.local_ai_enabled

    st.markdown("### 📥 Import schedule from document")
    st.markdown(
        "Upload any document that describes your project schedule — a programme, "
        "scope of works, handover plan, site instructions, or even a plain English "
        "list of what needs doing and when. **Gemma reads the document and builds "
        "your timelines and tasks automatically.**  \n"
        "You review the preview before anything is saved.",
    )

    if not ai_available:
        from src.ui._ai import render_ai_status
        render_ai_status()
        st.info(
            "Start Ollama with Gemma to use document import. "
            "You can still create timelines and tasks manually.",
            icon="ℹ️",
        )
        return

    # Show existing draft if one is stored in session state
    if "tl_import_draft" in st.session_state:
        st.info("Gemma draft ready — review the preview below.", icon="📋")
        _render_import_preview(project_id, st.session_state["tl_import_draft"])
        return

    # File upload section
    uploaded = st.file_uploader(
        "Upload schedule document",
        type=[e.lstrip(".") for e in _IMPORT_ACCEPT],
        key="tl_import_uploader",
        help=(
            "Accepted: PDF, Word (.docx), Excel (.xlsx/.xls), "
            "CSV, plain text or Markdown"
        ),
    )

    if not uploaded:
        st.markdown(
            "**Tip:** Works best with documents that mention specific dates, "
            "team names (Install Team, Commissioning, etc.), task names, "
            "and priorities. Even a rough bullet-point list works."
        )
        return

    st.success(f"**{uploaded.name}** ready — click Generate to analyse.", icon="📄")

    if st.button(
        "🤖 Generate timeline from document",
        type="primary",
        key="tl_import_generate",
        use_container_width=True,
    ):
        with st.spinner(f"Reading {uploaded.name} and asking Gemma to build your schedule…"):
            # Reset uploader position before reading
            uploaded.seek(0)
            doc_text = _extract_uploaded_text(uploaded)

        if not doc_text.strip():
            st.error(
                "Could not extract text from this file. "
                "Try a different format (e.g. copy-paste into a .txt file).",
                icon="❌",
            )
            return

        with st.spinner("Gemma is analysing the document and building timelines…"):
            context = {
                "document_text": doc_text,
                "document_name": uploaded.name,
                "today": date.today().isoformat(),
            }
            try:
                result = ai_workflow_service.timeline_import(
                    project_id, context, actor=_ACTOR
                )
                parsed = parse_timeline_import(result.content)
                st.session_state["tl_import_draft"] = parsed
                st.rerun()
            except AppError as exc:
                st.error(f"AI error: {exc.message}", icon="❌")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Unexpected error: {exc}", icon="❌")


def _render_page_header() -> None:
    st.markdown(
        """
        <style>
          .ds-timeline-head {
            align-items: stretch;
            flex-wrap: wrap;
          }
          .ds-timeline-head .ds-page-head-body {
            flex: 1 1 560px;
            min-width: min(100%, 420px);
            overflow: visible;
          }
          .ds-timeline-head .ds-page-head-body > div:last-child {
            min-width: 0;
            max-width: 780px;
          }
          .ds-timeline-head h1 {
            word-break: normal;
            overflow-wrap: normal;
            white-space: normal;
          }
          .ds-timeline-head .ds-page-meta {
            flex: 0 1 520px;
            min-width: min(100%, 320px);
            max-width: 560px;
            overflow-wrap: anywhere;
          }
          @media (max-width: 900px) {
            .ds-timeline-head .ds-page-head-body {
              min-width: 0;
            }
            .ds-timeline-head .ds-page-icon {
              width: 48px;
              height: 48px;
            }
          }
        </style>
        <section class="ds-page-head ds-timeline-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" width="28" height="28" xmlns="http://www.w3.org/2000/svg">
                    <rect x="3" y="6" width="10" height="3" rx="1.2"/>
                    <rect x="8" y="11" width="13" height="3" rx="1.2"/>
                    <rect x="3" y="16" width="7" height="3" rx="1.2"/>
                    <path d="M2 4v16" opacity="0.35"/>
                    <circle cx="13" cy="7.5" r="1" opacity="0.5"/>
                    <circle cx="21" cy="12.5" r="1" opacity="0.5"/>
                </svg>
            </div>
            <div>
              <div class="ds-page-kicker">Project Timeline</div>
              <h1>Multi-team schedule board</h1>
              <div class="ds-page-copy">
                Create multiple timelines for your teams — install, commissioning,
                deliveries — view them together or individually, track bottlenecks,
                and drill into per-task checklists down to the smallest step.
                Or <strong>upload a schedule document</strong> and let Gemma build
                the entire timeline for you automatically.
              </div>
            </div>
          </div>
          <aside class="ds-page-meta">
            <strong>Gantt + Checklists + AI Import</strong><br/>
            Tasks stay organised by team. Blocked items surface on the
            Bottlenecks tab. AI analysis flags risks and can generate full
            timelines from any uploaded document.
          </aside>
        </section>
        """,
        unsafe_allow_html=True,
    )


# ─── Main entry point ─────────────────────────────────────────────────────────


def render() -> None:
    """Render the Project Timeline page."""
    project_id = _require_project()
    if not project_id:
        return

    _render_page_header()
    render_back_breadcrumb()

    # Consume timeline_prefill sent from Action Register or other pages.
    _tl_prefill = st.session_state.pop("timeline_prefill", None) or {}
    if _tl_prefill.get("task_id"):
        st.session_state["_timeline_task_select"] = _tl_prefill["task_id"]
    if _tl_prefill.get("source_action_id"):
        st.session_state["_timeline_new_task_prefill"] = _tl_prefill

    st.divider()

    # Timeline selector bar
    all_timelines, selected_timeline_id = _render_timeline_selector(project_id)

    if not all_timelines:
        st.info(
            "👋 **Welcome to Project Timeline!**  \n"
            "Create your first timeline above, or use the **📥 Import** tab "
            "below to upload a schedule document and let Gemma build your "
            "entire timeline automatically.",
            icon="📅",
        )
        # Still show the import tab even with no timelines so users can bootstrap
        tab_import_only, = st.tabs(["📥 Import from Document"])
        with tab_import_only:
            _render_import_tab(project_id)
        return

    # ── Sync buttons ──────────────────────────────────────────────────────────
    # Count action items with no linked timeline task before the expanders.
    try:
        _open_actions = [
            a for a in action_service.list(project_id)
            if a.get("status") not in ("Done", "Cancelled")
        ]
        _action_sync = _classify_action_sync(project_id, _open_actions)
        _unsynced = _action_sync["not_on_timeline"]
        _unsynced_n = len(_unsynced)
        _drift_n = len(_action_sync["out_of_date"])
    except Exception:  # noqa: BLE001
        _action_sync = {"not_on_timeline": [], "synced": [], "out_of_date": []}
        _unsynced_n = 0
        _drift_n = 0

    sync_col1, sync_col2 = st.columns(2)

    with sync_col1:
        _ar_label = (
            f"📋 Action Register sync  🔴 {_unsynced_n} not on timeline"
            if _unsynced_n > 0
            else (
                f"📋 Action Register sync  ⚠ {_drift_n} out of date"
                if _drift_n
                else "📋 Action Register sync  ✅ Up to date"
            )
        )
        with st.expander(_ar_label, expanded=_unsynced_n > 0 or _drift_n > 0):
            if _unsynced_n > 0:
                st.warning(
                    f"**{_unsynced_n} open action item(s)** in the Action Register "
                    "have no linked task on any timeline. Review them below before creating tasks."
                )
            if _drift_n > 0:
                st.warning(
                    f"**{_drift_n} linked action task(s)** look out of date. "
                    "Open the linked task before changing programme dates.",
                    icon="⚠️",
                )
            else:
                st.caption(
                    "Linked Action Register tasks are up to date."
                )
            if _unsynced:
                st.markdown("**Preview: open actions that can become timeline tasks**")
                preview_rows = [
                    {
                        "Action": action["title"],
                        "Trade": action.get("trade") or "Other",
                        "Priority": action.get("priority") or "Medium",
                        "Due": _fmt_date(action.get("due_date")),
                    }
                    for action in _unsynced
                ]
                st.dataframe(pd.DataFrame(preview_rows), hide_index=True, use_container_width=True)
                for action in _unsynced[:5]:
                    c_action, c_sync = st.columns([3, 1])
                    c_action.caption(
                        f"`{action['action_id']}` · {action.get('assignee') or 'Unassigned'}"
                    )
                    if c_sync.button(
                        "Create task",
                        key=f"tl_sync_one_action_{action['action_id']}",
                        use_container_width=True,
                    ):
                        st.session_state["show_add_task"] = True
                        st.session_state["_timeline_new_task_prefill"] = {
                            "source_action_id": action["action_id"],
                            "title": action["title"],
                            "priority": action.get("priority", "Medium"),
                            "trade": action.get("trade") or "Other",
                            "due_date": action.get("due_date"),
                        }
                        st.rerun()
                if len(_unsynced) > 5:
                    st.caption(f"{len(_unsynced) - 5} more action(s) hidden; use Action Register filters to sync them individually.")
            if _action_sync["out_of_date"]:
                st.markdown("**Linked actions needing review**")
                for action in _action_sync["out_of_date"]:
                    task = action["_timeline_tasks"][0]
                    c_note, c_jump = st.columns([3, 1])
                    c_note.caption(
                        f"{action['title']} · check {', '.join(action.get('_timeline_diffs') or [])}"
                    )
                    if c_jump.button(
                        "Open task",
                        key=f"tl_open_drift_task_{task['task_id']}",
                        use_container_width=True,
                    ):
                        st.session_state["_timeline_task_select"] = task["task_id"]
                        st.rerun()

    with sync_col2:
        with st.expander("🔴 Defects sync", expanded=False):
            st.caption(
                "Mirror all open defects that have a target close date onto the timeline "
                "as tasks under a **Defects** timeline. New defects auto-sync on creation. "
                "Use this to backfill existing defects."
            )
            if st.button(
                "Sync Defects → Timeline",
                type="primary",
                key="defect_sync_btn",
                use_container_width=True,
            ):
                result = timeline_service.sync_all_defects_to_timeline(
                    project_id, actor=config.settings.default_actor
                )
                if result["tasks_created"]:
                    st.success(
                        f"✅ {result['tasks_created']} defect task(s) added"
                        + (" (new **Defects** timeline created)" if result["timeline_created"] else "")
                        + f". {result['already_present']} already present — skipped."
                    )
                    st.rerun()
                else:
                    st.info(
                        f"All {result['already_present']} open defect(s) with a close date "
                        "already have a matching task — nothing new to add."
                    )

    # View mode indicator
    if selected_timeline_id:
        tl = next(
            (t for t in all_timelines if t["timeline_id"] == selected_timeline_id), None
        )
        if tl:
            st.markdown(
                f"<div style='border-left:4px solid {tl['colour']};padding-left:10px;"
                f"margin-bottom:12px'>"
                f"<strong>{escape(tl['name'])}</strong>"
                + (f" — {escape(tl['description'])}" if tl.get("description") else "")
                + "</div>",
                unsafe_allow_html=True,
            )
    else:
        tl_count = len(all_timelines)
        st.caption(
            f"Viewing all {tl_count} timeline{'s' if tl_count != 1 else ''} combined."
        )

    # Main tabs
    tab_gantt, tab_tasks, tab_bottlenecks, tab_import, tab_ai = st.tabs([
        "📅 Gantt",
        "📋 Tasks",
        "🚧 Bottlenecks",
        "📥 Import",
        "🤖 AI Analysis",
    ])

    with tab_gantt:
        _render_gantt_tab(project_id, all_timelines, selected_timeline_id)

    with tab_tasks:
        _render_tasks_tab(project_id, all_timelines, selected_timeline_id)

    with tab_bottlenecks:
        _render_bottlenecks_tab(project_id, selected_timeline_id)

    with tab_import:
        _render_import_tab(project_id)

    with tab_ai:
        _render_ai_tab(project_id, all_timelines, selected_timeline_id)
