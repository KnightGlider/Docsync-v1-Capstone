"""Project Knowledge Chat page.

Freeform local-AI Q&A over retrieved project evidence. The page searches
DocSync records first, shows citations, and only then asks the configured
Ollama model to draft an answer.
"""

from __future__ import annotations

import hashlib
from datetime import date
from html import escape
from typing import Any

import streamlit as st

from src import config
from src.domain.errors import AppError
from src.domain.models import ActionCreate
from src.infrastructure.fmt import fmt_date_au
from src.services import (
    action_service,
    ai_workflow_service,
    local_ai_service,
    project_knowledge_service,
    timeline_service,
    weekly_checkin_service,
)
from src.ui import _ai

# Monkeypatch project_knowledge_service.collect_sources to support equipment tag context filtering
if not hasattr(project_knowledge_service.collect_sources, "_is_filtered"):
    _original_collect_sources = project_knowledge_service.collect_sources

    def _filtered_collect_sources(project_id: str, *, include_project_files: bool = False) -> list:
        sources = _original_collect_sources(project_id, include_project_files=include_project_files)
        selected_tags = st.session_state.get("pk_eq_context_tags", [])
        if selected_tags:
            filtered = []
            for src in sources:
                combined = f"{src.title or ''}\n{src.citation or ''}\n{src.text or ''}".lower()
                if any(tag.lower() in combined for tag in selected_tags):
                    filtered.append(src)
            return filtered
        return sources

    _filtered_collect_sources._is_filtered = True
    project_knowledge_service.collect_sources = _filtered_collect_sources


def _require_project() -> str | None:
    pid = st.session_state.get("sel_project_id")
    if not pid:
        st.info("Select or create a project first (Home).", icon="📁")
        return None
    return pid


def _render_page_header() -> None:
    st.markdown(
        """
        <div class="ds-page-head">
          <div class="ds-page-head-body">
            <div class="ds-page-icon">
                <svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">
                    <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/>
                    <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/>
                    <path d="M9 7h7M9 10h5"/>
                    <path d="M16 14l1.5 1.5L20 13" stroke-width="1.5"/>
                </svg>
            </div>
            <div>
              <div class="ds-page-kicker">Project Knowledge Chat</div>
              <h1>Evidence-grounded project Q&amp;A</h1>
              <div class="ds-page-copy">
                Search indexed DocSync records, inspect supporting evidence, and
                ask local AI for cited draft answers that stay tied to source context.
              </div>
            </div>
          </div>
          <div class="ds-page-meta">
            <strong>Citations first</strong><br/>
            Answers are generated only from retrieved evidence and remain
            draft-only.
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_panel_title(title: str, detail: str) -> None:
    st.markdown(
        f"""
        <div class="ds-knowledge-title-row">
          <div>
            <h3>{escape(title)}</h3>
            <span>{escape(detail)}</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_mode_summary(include_project_files: bool, ready: bool) -> None:
    stats = [
        ("Evidence", "DocSync", "records indexed", False),
        ("Project files", "On" if include_project_files else "Off", "optional scan", include_project_files),
        ("AI answer", "Ready" if ready else "Search only", "local model", not ready),
    ]
    html = ["<div class='ds-knowledge-summary'>"]
    for label, value, detail, is_risk in stats:
        tone = " risk" if is_risk and label == "AI answer" else ""
        html.append(
            f"<div class='ds-knowledge-stat{tone}'>"
            f"<span>{escape(label)}</span>"
            f"<strong>{escape(value)}</strong>"
            f"<em>{escape(detail)}</em>"
            "</div>"
        )
    html.append("</div>")
    st.markdown("".join(html), unsafe_allow_html=True)


def _history_key(project_id: str) -> str:
    return f"project_knowledge_history_{project_id}"


@st.cache_data(ttl=60)
def _cached_search(
    project_id: str,
    question: str,
    include_project_files: bool,
    selected_tags: tuple[str, ...] = (),
):
    return project_knowledge_service.search(
        project_id,
        question,
        include_project_files=include_project_files,
    )


def render() -> None:
    _render_page_header()

    project_id = _require_project()
    if project_id is None:
        return

    chat_tab, weekly_tab = st.tabs(["Project Q&A", "Weekly Check-In"])
    with chat_tab:
        _render_chat_tab(project_id)
    with weekly_tab:
        _render_weekly_checkin_tab(project_id)


def _render_chat_tab(project_id: str) -> None:
    # Consume prefill from AI Assistant quick-prompt buttons
    prefill = st.session_state.pop("pkc_prefill", {})
    if prefill.get("question"):
        st.session_state["project_knowledge_question"] = prefill["question"]

    # Consume knowledge_prefill from "Ask about this" buttons
    k_prefill = st.session_state.pop("knowledge_prefill", {})
    if k_prefill and isinstance(k_prefill, dict) and k_prefill.get("prefill_query"):
        st.session_state["project_knowledge_question"] = k_prefill["prefill_query"]

    notes = weekly_checkin_service.list_notes(project_id)
    if notes:
        latest = notes[0]
        with st.expander(
            f"📋 Carry-overs from last check-in ({fmt_date_au(latest.note_date)})",
            expanded=False,
        ):
            st.markdown(latest.content)

    control_col, status_col = st.columns([1.45, 1])
    with status_col:
        with st.container(border=True):
            _render_panel_title(
                "Local AI status",
                "Search works regardless; answers require Ollama readiness.",
            )
            status = local_ai_service.check_status()
            ready = _ai.render_ai_status(compact=True)
    with control_col:
        with st.container(border=True):
            _render_panel_title(
                "Question workspace",
                "Ask one concrete question, then either search evidence or request a cited draft.",
            )
            include_project_files = st.checkbox(
                "Include supported files under the project base folder",
                value=False,
                help=(
                    "Adds a capped scan of .pdf, .docx, .txt, .md, .csv, .json, .html, "
                    ".xml, and .log files under the project's base path."
                ),
            )
            from src.services import lookups_service
            tags = lookups_service.equipment_tags(project_id)
            st.multiselect(
                "Narrow context to equipment tags (optional):",
                tags,
                key="pk_eq_context_tags",
                placeholder="Leave empty to search all equipment",
            )
            question = st.text_area(
                "Ask a project question",
                placeholder=(
                    "Examples: When did AHU-L03-01 change? What scope is unclear? "
                    "Which RFIs mention access panels? What defects are still open?"
                ),
                height=130,
                key="project_knowledge_question",
            )
            col_search, col_ask, col_clear = st.columns([1, 1, 1])
            search_only = col_search.button(
                "Search",
                help="Search project evidence without asking local AI.",
                use_container_width=True,
            )
            ask_ai = col_ask.button(
                "Ask AI",
                disabled=not ready,
                help=f"Ask {status.model} for a cited draft answer.",
                use_container_width=True,
            )
            clear = col_clear.button(
                "Clear",
                help="Clear the current chat history in this browser session.",
                use_container_width=True,
            )
            if clear:
                st.session_state[_history_key(project_id)] = []
                st.rerun()

    _render_mode_summary(include_project_files, ready)

    if search_only:
        _run_search(project_id, question, include_project_files)
    if ask_ai:
        _run_question(project_id, question, include_project_files)

    _render_history(project_id)


def _weekly_state_key(project_id: str) -> str:
    return f"weekly_checkin_draft_{project_id}"


def _weekly_actions_key(project_id: str) -> str:
    return f"weekly_checkin_action_ids_{project_id}"


def _render_weekly_checkin_tab(project_id: str) -> None:
    _render_panel_title(
        "Weekly check-in",
        "Capture team memory, ask Gemma for follow-up questions, and approve actions manually.",
    )

    # Show pinned Q&A carry-overs from the chat tab
    pinned = st.session_state.get(f"pk_pinned_{project_id}", [])
    if pinned:
        with st.expander(f"📋 {len(pinned)} saved Q&A carry-over(s)", expanded=True):
            for i, note in enumerate(pinned):
                st.markdown(note)
                if st.button("Remove", key=f"pk_unpin_{i}_{project_id}"):
                    pinned.pop(i)
                    st.session_state[f"pk_pinned_{project_id}"] = pinned
                    st.rerun()

    notes = weekly_checkin_service.list_notes(project_id)
    if notes:
        with st.expander(f"Previous weekly notes ({len(notes)})", expanded=False):
            for note in notes[:8]:
                st.markdown(f"**{fmt_date_au(note.note_date)}** — {escape(note.title)}")
                st.caption(note.path)
    else:
        st.info("No weekly check-in notes saved yet for this project.")

    with st.container(border=True):
        col_date, col_attendees = st.columns([1, 2])
        note_date = col_date.date_input(
            "Check-in date",
            value=date.today(),
            format="DD/MM/YYYY",
            key=f"weekly_date_{project_id}",
        )
        attendees = col_attendees.text_input(
            "Attendees / context",
            placeholder="e.g. Site team, PM, commissioning lead",
            key=f"weekly_attendees_{project_id}",
        )
        status_update = st.text_area(
            "This week's status update",
            placeholder="What happened this week? What changed on site or in the documents?",
            height=120,
            key=f"weekly_status_{project_id}",
        )
        upcoming_work = st.text_area(
            "Upcoming work",
            placeholder="What is coming up next week or soon?",
            height=90,
            key=f"weekly_upcoming_{project_id}",
        )
        risks_blockers = st.text_area(
            "Risks / blockers / concerns",
            placeholder="Anything blocked, risky, unclear, or waiting on another party.",
            height=90,
            key=f"weekly_risks_{project_id}",
        )
        decisions = st.text_area(
            "Decisions made",
            placeholder="Decisions, assumptions, or direction agreed this week.",
            height=80,
            key=f"weekly_decisions_{project_id}",
        )
        reminders_key = f"weekly_reminders_{project_id}"
        if pinned and reminders_key not in st.session_state:
            st.session_state[reminders_key] = "\n\n".join(pinned)
        reminders = st.text_area(
            "Reminders / things Gemma should remember",
            placeholder="Things to bring up next week or keep in project memory.",
            height=80,
            key=reminders_key,
        )

    ready = _ai.render_ai_status(compact=True)
    current_inputs = {
        "note_date": note_date.isoformat(),
        "attendees": attendees,
        "status_update": status_update,
        "upcoming_work": upcoming_work,
        "risks_blockers": risks_blockers,
        "decisions": decisions,
        "reminders": reminders,
    }
    draft_key = _weekly_state_key(project_id)
    col_generate, col_clear = st.columns([2, 1])
    if col_generate.button(
        "Ask Gemma for weekly draft",
        disabled=not ready or not any(
            (status_update, upcoming_work, risks_blockers, decisions, reminders)
        ),
        use_container_width=True,
        key=f"weekly_generate_{project_id}",
    ):
        _generate_weekly_draft(project_id, current_inputs, draft_key)
    if col_clear.button(
        "Clear draft",
        disabled=draft_key not in st.session_state,
        use_container_width=True,
        key=f"weekly_clear_{project_id}",
    ):
        st.session_state.pop(draft_key, None)
        st.session_state.pop(_weekly_actions_key(project_id), None)
        st.rerun()

    draft = st.session_state.get(draft_key) or {}
    _render_weekly_draft(project_id, draft)
    follow_up_answers = st.text_area(
        "Answers to Gemma follow-up questions / final meeting notes",
        placeholder="Answer Gemma's questions here before saving the weekly note.",
        height=120,
        key=f"weekly_answers_{project_id}",
    )
    markdown = weekly_checkin_service.build_markdown(
        note_date=note_date,
        attendees=attendees,
        status_update=status_update,
        upcoming_work=upcoming_work,
        risks_blockers=risks_blockers,
        decisions=decisions,
        reminders=reminders,
        follow_up_answers=follow_up_answers,
        draft=draft,
        approved_action_ids=st.session_state.get(_weekly_actions_key(project_id), []),
    )
    with st.expander("Markdown note preview", expanded=False):
        edited_markdown = st.text_area(
            "Reviewed weekly note",
            value=markdown,
            height=360,
        )
    if st.button(
        "Save weekly note",
        type="primary",
        use_container_width=True,
        key=f"weekly_save_{project_id}",
    ):
        try:
            saved = weekly_checkin_service.save_note(
                project_id,
                note_date,
                edited_markdown,
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
        else:
            st.success(f"Weekly check-in saved: `{saved.path}`")
            st.toast("Weekly note saved to project memory.")

    if st.button(
        "📄 Generate weekly status DOCX",
        use_container_width=True,
        key=f"gen_status_docx_{project_id}",
    ):
        with st.spinner("Building status report…"):
            try:
                out_path = weekly_checkin_service.export_status_docx(
                    project_id=project_id,
                    actor=config.settings.default_actor,
                )
                st.success(f"Saved: `{out_path}`")
                with open(out_path, "rb") as f:
                    st.download_button(
                        label="⬇️ Download status report",
                        data=f.read(),
                        file_name=out_path.name,
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key=f"dl_status_docx_{project_id}",
                    )
            except AppError as exc:
                st.error(exc.message)
            except Exception as exc:  # noqa: BLE001
                st.error(f"Export failed: {exc}")

    # ---- Timeline sync (only shown when a draft exists) ----
    if draft:
        _render_timeline_sync_section(project_id, current_inputs, draft)


def _render_timeline_sync_section(
    project_id: str,
    current_inputs: dict[str, Any],
    draft: dict[str, Any],
) -> None:
    """Timeline sync panel — appears below the weekly check-in form once a
    Gemma draft exists. Lets the user send check-in content to Gemma to:
      1. Identify open tasks that are now complete.
      2. Generate new tasks from upcoming work / carry-over items.
    User reviews both lists before anything is written to the timeline.
    """
    st.markdown("---")
    st.markdown("### 🗓️ Sync to Project Timeline")
    st.caption(
        "Gemma will review your check-in against the current timeline tasks — "
        "ticking off completed work and proposing new tasks from upcoming items. "
        "**Nothing is written until you approve.**"
    )

    ready = _ai.render_ai_status(compact=True)
    if not ready:
        return

    timelines = timeline_service.list_timelines(project_id)
    if not timelines:
        st.info(
            "No timelines exist yet for this project. "
            "Create some on the Project Timeline page first.",
            icon="📅",
        )
        return

    # Collect all open (non-Done) tasks to pass to Gemma
    all_tasks = timeline_service.list_tasks(project_id)
    open_tasks = [t for t in all_tasks if t.get("status") != "Done"]

    sync_key = f"tl_sync_draft_{project_id}"
    col_gen, col_clr = st.columns([2, 1])

    if col_gen.button(
        "🔄 Ask Gemma to sync timeline",
        type="primary",
        use_container_width=True,
        key=f"tl_sync_generate_{project_id}",
    ):
        _generate_timeline_sync(
            project_id, current_inputs, draft, open_tasks, sync_key
        )

    if col_clr.button(
        "Clear sync draft",
        use_container_width=True,
        key=f"tl_sync_clear_{project_id}",
        disabled=sync_key not in st.session_state,
    ):
        st.session_state.pop(sync_key, None)
        st.rerun()

    sync_draft = st.session_state.get(sync_key)
    if not sync_draft:
        if open_tasks:
            st.caption(
                f"📋 {len(open_tasks)} open task(s) across {len(timelines)} timeline(s) "
                f"available for sync."
            )
        return

    _render_sync_review(project_id, sync_draft, open_tasks, sync_key)


def _generate_timeline_sync(
    project_id: str,
    current_inputs: dict[str, Any],
    draft: dict[str, Any],
    open_tasks: list[dict[str, Any]],
    sync_key: str,
) -> None:
    """Call AI, parse result, store in session state."""
    task_list_for_ai = [
        {
            "task_id": t["task_id"],
            "title": t["title"],
            "timeline": t.get("timeline_id", ""),
            "trade": t.get("trade") or "",
            "status": t.get("status", "Not Started"),
            "start_date": t.get("start_date", ""),
            "end_date": t.get("end_date", ""),
            "priority": t.get("priority", ""),
        }
        for t in open_tasks
    ]
    # Attach timeline names
    timelines = timeline_service.list_timelines(project_id)
    tl_name_by_id = {t["timeline_id"]: t["name"] for t in timelines}
    for row in task_list_for_ai:
        row["timeline"] = tl_name_by_id.get(row["timeline"], row["timeline"])

    # Fetch open Action Register items — Gemma uses these to propose timeline tasks
    open_actions_raw = action_service.list(project_id)
    open_actions_for_ai = [
        {
            "action_id": a.get("action_id", ""),
            "title": a.get("title", ""),
            "priority": a.get("priority", ""),
            "status": a.get("status", ""),
            "due_date": a.get("due_date") or "",
            "assigned_to": a.get("assigned_to") or "",
            "description": (a.get("description") or "")[:200],
        }
        for a in open_actions_raw
        if a.get("status") not in ("Done", "Cancelled")
    ][:30]

    context = {
        "checkin_date": current_inputs.get("note_date", ""),
        "status_update": current_inputs.get("status_update", ""),
        "upcoming_work": current_inputs.get("upcoming_work", ""),
        "risks_blockers": current_inputs.get("risks_blockers", ""),
        "decisions": current_inputs.get("decisions", ""),
        "reminders": current_inputs.get("reminders", ""),
        "carry_over_items": draft.get("carry_over_items") or [],
        "gemma_risks": draft.get("risks") or [],
        "existing_open_tasks": task_list_for_ai,
        "existing_timelines": [t["name"] for t in timelines],
        "open_action_register_items": open_actions_for_ai,
        "today": str(current_inputs.get("note_date", "")),
    }
    try:
        with st.spinner(f"Asking {config.settings.local_ai_model} to sync timeline…"):
            result = ai_workflow_service.weekly_timeline_sync(
                project_id,
                context,
                actor=config.settings.default_actor,
            )
        valid_ids = {t["task_id"] for t in open_tasks}
        parsed = ai_workflow_service.parse_timeline_sync(result.content, valid_ids)
    except AppError as exc:
        st.error(exc.message)
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected timeline sync error: {exc}")
        return

    st.session_state[sync_key] = parsed
    n_done = len(parsed.get("mark_done", []))
    n_new = len(parsed.get("new_tasks", []))
    st.toast(f"Sync draft ready — {n_done} to complete, {n_new} new task(s).")
    st.rerun()


def _render_sync_review(
    project_id: str,
    sync_draft: dict[str, Any],
    open_tasks: list[dict[str, Any]],
    sync_key: str,
) -> None:
    """Show the reviewable sync draft and the Apply button."""
    task_by_id = {t["task_id"]: t for t in open_tasks}
    mark_done_ids: list[str] = sync_draft.get("mark_done") or []
    new_tasks: list[dict[str, Any]] = sync_draft.get("new_tasks") or []
    sync_notes = sync_draft.get("sync_notes") or ""

    if sync_notes:
        st.caption(f"ℹ️ Gemma sync notes: {sync_notes}")

    # --- Section 1: Tasks to mark Done ----------------------------------------
    st.markdown("#### ✅ Tasks Gemma says are complete")
    if not mark_done_ids:
        st.caption("No existing tasks identified as completed from this check-in.")
    else:
        done_rows = []
        for tid in mark_done_ids:
            task = task_by_id.get(tid)
            done_rows.append({
                "Approve": True,
                "Task ID": tid,
                "Title": task["title"] if task else "(unknown)",
                "Timeline": task.get("timeline_id", "") if task else "",
                "Trade": task.get("trade", "") if task else "",
                "Current status": task.get("status", "") if task else "",
            })
        # Attach timeline names
        timelines = timeline_service.list_timelines(project_id)
        tl_name_by_id = {t["timeline_id"]: t["name"] for t in timelines}
        for row in done_rows:
            row["Timeline"] = tl_name_by_id.get(row["Timeline"], row["Timeline"])

        edited_done = st.data_editor(
            done_rows,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Approve": st.column_config.CheckboxColumn("Mark done"),
                "Task ID": st.column_config.TextColumn("Task ID", disabled=True),
                "Title": st.column_config.TextColumn("Title", disabled=True),
                "Timeline": st.column_config.TextColumn("Timeline", disabled=True),
                "Trade": st.column_config.TextColumn("Trade", disabled=True),
                "Current status": st.column_config.TextColumn("Current", disabled=True),
            },
            key=f"tl_sync_done_editor_{project_id}",
        )

    # --- Section 2: New tasks to create ---------------------------------------
    st.markdown("#### ➕ New tasks from check-in")
    if not new_tasks:
        st.caption("No new tasks proposed from this check-in.")
    else:
        def _to_date(s: str | None) -> date | str:
            try:
                return date.fromisoformat(str(s or ""))
            except (ValueError, TypeError):
                return date.today()

        new_rows = [
            {
                "Approve": True,
                "Timeline": t.get("timeline_name", "General"),
                "Title": t.get("title", ""),
                "Trade": t.get("trade", "Mechanical"),
                "Type": t.get("task_type", "task"),
                "Priority": t.get("priority", "Medium"),
                "Start": _to_date(t.get("start_date")),
                "End": _to_date(t.get("end_date")),
                "Description": t.get("description") or "",
                "Checklist items": ", ".join(t.get("checklist") or []),
                "_source": t.get("_source", ""),
            }
            for t in new_tasks
        ]
        edited_new = st.data_editor(
            new_rows,
            use_container_width=True,
            hide_index=True,
            num_rows="dynamic",
            column_config={
                "Approve": st.column_config.CheckboxColumn("Create"),
                "Trade": st.column_config.SelectboxColumn(
                    "Trade",
                    options=[
                        "Mechanical", "Electrical", "Hydraulic", "Fire",
                        "Controls/BMS", "Commissioning", "Procurement", "Other",
                    ],
                ),
                "Type": st.column_config.SelectboxColumn(
                    "Type", options=["task", "milestone", "delivery", "bottleneck"]
                ),
                "Priority": st.column_config.SelectboxColumn(
                    "Priority", options=["Low", "Medium", "High", "Critical"]
                ),
                "Start": st.column_config.DateColumn("Start"),
                "End": st.column_config.DateColumn("End"),
                "_source": st.column_config.TextColumn("Source", disabled=True),
            },
            key=f"tl_sync_new_editor_{project_id}",
        )

    # --- Apply button ---------------------------------------------------------
    if st.button(
        "Apply approved changes to timeline",
        type="primary",
        use_container_width=True,
        key=f"tl_sync_apply_{project_id}",
    ):
        # Build final mark_done list from edited table
        approved_done: list[str] = []
        if mark_done_ids:
            for _, row in edited_done.iterrows():
                if row.get("Approve") and row.get("Task ID"):
                    approved_done.append(str(row["Task ID"]))

        # Build final new_tasks list from edited table
        approved_new: list[dict[str, Any]] = []
        if new_tasks:
            for _, row in edited_new.iterrows():
                if not row.get("Approve"):
                    continue
                title = str(row.get("Title") or "").strip()
                if not title:
                    continue
                # Parse checklist items back from comma string
                cl_raw = str(row.get("Checklist items") or "")
                checklist = [c.strip() for c in cl_raw.split(",") if c.strip()]
                start = row.get("Start")
                end = row.get("End")
                from datetime import date as _date
                start_iso = start.isoformat() if isinstance(start, _date) else str(start or "")
                end_iso = end.isoformat() if isinstance(end, _date) else str(end or start_iso)
                approved_new.append({
                    "timeline_name": str(row.get("Timeline") or "General"),
                    "title": title,
                    "description": str(row.get("Description") or "").strip() or None,
                    "trade": str(row.get("Trade") or "Mechanical"),
                    "task_type": str(row.get("Type") or "task"),
                    "start_date": start_iso,
                    "end_date": end_iso,
                    "priority": str(row.get("Priority") or "Medium"),
                    "status": "Not Started",
                    "checklist": checklist,
                })

        if not approved_done and not approved_new:
            st.warning("Nothing approved — tick at least one row.")
            return

        try:
            result = timeline_service.apply_checkin_sync(
                project_id,
                {
                    "mark_done": approved_done,
                    "new_tasks": approved_new,
                },
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        except Exception as exc:  # noqa: BLE001
            st.error(f"Unexpected error applying sync: {exc}")
            return

        st.success(
            f"✅ Timeline updated — "
            f"{result['marked_done']} task(s) marked Done, "
            f"{result['tasks_created']} new task(s) created "
            f"({result['timelines_created']} new timeline(s))."
        )
        st.toast("Timeline synced from weekly check-in.")
        st.session_state.pop(sync_key, None)
        st.rerun()


def _generate_weekly_draft(
    project_id: str,
    current_inputs: dict[str, Any],
    draft_key: str,
) -> None:
    try:
        context = weekly_checkin_service.build_checkin_context(
            project_id,
            current_inputs=current_inputs,
        )
        with st.spinner(f"Asking {config.settings.local_ai_model}..."):
            result = ai_workflow_service.weekly_checkin_draft(
                project_id,
                context,
                actor=config.settings.default_actor,
            )
        parsed = ai_workflow_service.parse_weekly_checkin_draft(result.content)
    except AppError as exc:
        st.error(exc.message)
        return
    except Exception as exc:  # noqa: BLE001
        st.error(f"Unexpected weekly check-in AI error: {exc}")
        return
    st.session_state[draft_key] = parsed
    st.session_state[f"{draft_key}_audit_id"] = result.audit_id
    st.session_state[f"{draft_key}_model"] = result.model
    st.toast("Weekly check-in draft generated. Review before saving.")


def _render_weekly_draft(project_id: str, draft: dict[str, Any]) -> None:
    if not draft:
        st.caption(
            "Gemma can draft follow-up questions, meeting memory, and proposed "
            "Action Register items. Saving still requires your approval."
        )
        return
    col_a, col_b = st.columns(2)
    with col_a:
        _render_list_block("Gemma follow-up questions", draft.get("follow_up_questions"))
        _render_list_block("Carry-over items", draft.get("carry_over_items"))
    with col_b:
        st.markdown("**Gemma weekly summary**")
        st.write(draft.get("weekly_summary") or "No summary drafted.")
        _render_list_block("Risks", draft.get("risks"))
    _render_list_block("Decisions", draft.get("decisions"))
    _render_weekly_actions(project_id, draft.get("recommended_actions") or [])


def _render_list_block(label: str, values) -> None:
    st.markdown(f"**{label}**")
    if not values:
        st.caption("None drafted.")
        return
    for value in values:
        st.markdown(f"- {value}")


def _render_weekly_actions(project_id: str, actions: list[dict[str, Any]]) -> None:
    st.markdown("**Recommended actions for approval**")
    if not actions:
        st.caption("No actions drafted.")
        return
    rows = [
        {
            "Approve": True,
            "Title": action.get("title") or "",
            "Description": action.get("description") or "",
            "Trade": action.get("trade") or "Other",
            "Priority": action.get("priority") or "Medium",
            "Due date": action.get("due_date"),
            "Notes": action.get("notes") or "",
        }
        for action in actions
    ]
    edited = st.data_editor(
        rows,
        use_container_width=True,
        hide_index=True,
        num_rows="dynamic",
        column_config={
            "Approve": st.column_config.CheckboxColumn("Approve"),
            "Trade": st.column_config.SelectboxColumn(
                "Trade",
                options=[
                    "Mechanical",
                    "Electrical",
                    "Hydraulic",
                    "Fire",
                    "Controls/BMS",
                    "Commissioning",
                    "Procurement",
                    "Other",
                ],
            ),
            "Priority": st.column_config.SelectboxColumn(
                "Priority",
                options=["Low", "Medium", "High", "Critical"],
            ),
            "Due date": st.column_config.DateColumn("Due date"),
        },
        key=f"weekly_actions_editor_{project_id}",
    )
    if st.button(
        "Create approved actions",
        type="primary",
        use_container_width=True,
        key=f"weekly_create_actions_{project_id}",
    ):
        payload = []
        for row in edited:
            if not row.get("Approve"):
                continue
            title = str(row.get("Title") or "").strip()
            if not title:
                continue
            payload.append(
                ActionCreate(
                    title=title,
                    description=str(row.get("Description") or "").strip() or None,
                    trade=str(row.get("Trade") or "").strip() or "Other",
                    priority=str(row.get("Priority") or "Medium"),
                    status="Open",
                    due_date=row.get("Due date") or None,
                    notes=str(row.get("Notes") or "").strip() or None,
                )
            )
        if not payload:
            st.warning("No approved actions selected.")
            return
        try:
            action_ids = action_service.create_many(
                project_id,
                payload,
                actor=config.settings.default_actor,
            )
        except AppError as exc:
            st.error(exc.message)
            return
        st.session_state[_weekly_actions_key(project_id)] = action_ids
        st.success(f"Created {len(action_ids)} approved action(s).")


def _run_search(project_id: str, question: str, include_project_files: bool) -> None:
    try:
        with st.spinner("Searching project evidence..."):
            selected_tags = tuple(st.session_state.get("pk_eq_context_tags", []))
            hits = _cached_search(project_id, question, include_project_files, selected_tags)
    except AppError as exc:
        st.error(exc.message)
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
        st.error(exc.message)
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
    _render_panel_title(
        "Answer stream",
        "Newest search or answer appears first, with evidence expandable underneath.",
    )
    if not history:
        st.info(
            "Ask a question or search evidence to start. The assistant only "
            "answers from indexed DocSync records and selected project files."
        )
        return

    for item in reversed(history):
        # Use a stable suffix derived from the question text so that key names
        # don't shift when new items are prepended to the rendered list.
        _suffix = hashlib.md5(item["question"].encode(), usedforsecurity=False).hexdigest()[:12]
        with st.container(border=True):
            st.markdown(f"**Question:** {item['question']}")
            answer_text = item["answer"]
            st.markdown(answer_text)
            meta = []
            if item.get("model"):
                meta.append(f"model `{item['model']}`")
            if item.get("audit_id"):
                meta.append(f"audit `{item['audit_id']}`")
            if meta:
                st.caption(
                    "Draft-only project knowledge answer: " + " · ".join(meta)
                )
            # Save to check-in carry-over (only for AI answers, not search-only)
            if item.get("model") and answer_text:
                _answer_hash = hashlib.md5(
                    answer_text.encode(), usedforsecurity=False
                ).hexdigest()[:8]
                if st.button(
                    "📌 Save this answer to weekly check-in",
                    key=f"pk_pin_{_answer_hash}",
                    help="Saves this Q&A to carry-over context in your next weekly check-in",
                ):
                    note_content = (
                        f"**Q:** {item['question']}\n\n"
                        f"**A (AI draft):** {answer_text}"
                    )
                    existing = st.session_state.get(f"pk_pinned_{project_id}", [])
                    existing.append(note_content)
                    st.session_state[f"pk_pinned_{project_id}"] = existing
                    st.success("Saved to this session's check-in carry-overs.")
            _render_evidence(item.get("evidence") or [], suffix=_suffix)


def _evidence_strength_label(evidence_item) -> str:
    if isinstance(evidence_item, dict):
        source_type = evidence_item.get("source_type") or evidence_item.get("source", "")
        if isinstance(source_type, dict):
            source_type = source_type.get("source_type", "")
    else:
        source = getattr(evidence_item, "source", None)
        if source:
            source_type = getattr(source, "source_type", "")
        else:
            source_type = getattr(evidence_item, "source_type", "")

    if not isinstance(source_type, str):
        source_type = str(source_type)

    stype = source_type.lower()
    if "document" in stype:
        return "📄 Direct document"
    elif "rfi" in stype:
        return "❓ Open question (RFI)"
    elif "ai" in stype or "draft" in stype or "workflow" in stype:
        return "🤖 AI draft"
    elif "audit" in stype:
        return "📋 Audit event"
    return "📊 Project data"


def _render_evidence(hits, *, suffix: str) -> None:
    if not hits:
        st.warning("No matching evidence found in indexed project data.")
        return
    with st.expander(f"Evidence used ({len(hits)})", expanded=True):
        for index, hit in enumerate(hits, start=1):
            source = hit.source
            strength = _evidence_strength_label(hit)
            st.markdown(f"**[K{index}] {source.citation}** ({strength})")
            st.caption(f"{source.source_type} · score {hit.score:.1f}")
            st.text_area(
                "Excerpt",
                value=hit.excerpt,
                height=90,
                key=f"knowledge_evidence_{suffix}_{index}",
                disabled=True,
            )
