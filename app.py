"""Streamlit entrypoint. Top-level wiring only — no business logic.

Module build order (Playbook §4) means only the Home page is wired this session.
As register/compare/tags/commissioning/procurement/audit ship, add them to
`PAGES` below and import the page module from src.ui.
"""

from __future__ import annotations

import pathlib

import streamlit as st

from src import config
from src.infrastructure.logging_utils import get_logger
from src.persistence.db import init_db
from src.persistence.migrations import apply_migrations
from src.ui import (
    actions,
    ai_assistant,
    audit,
    commissioning,
    compare,
    defects,
    equipment,
    equipment_attachments_page,
    equipment_documents,
    home,
    procurement,
    project_knowledge,
    register,
    review_queue,
    rfis,
    tags,
    tender,
    timeline,
)
from src.ui._components import (
    inject_compact_css,
    navigate_with_prefill,
    render_premium_overlay,
    render_sidebar,
    render_theme,
)

log = get_logger(__name__)

PAGES = {
    "Home / Dashboard": home.render,
    "Document Register": register.render,
    "Revision Compare": compare.render,
    "Tag Reconciliation": tags.render,
    "Commissioning Pack": commissioning.render,
    "Equipment Attachments": equipment_attachments_page.render,
    "Procurement Planner": procurement.render,
    "Equipment Schedule": equipment.render,
    "Equipment Document Search": equipment_documents.render,
    "Tender Quote Review": tender.render,
    "RFIs": rfis.render,
    "Defects": defects.render,
    "Action Register": actions.render,
    "Review Queue": review_queue.render,
    "Project Timeline": timeline.render,
    "Local AI Assistant": ai_assistant.render,
    "Project Knowledge Chat": project_knowledge.render,
    "Audit Log": audit.render,
}


def main() -> None:
    # Use the app logo as the browser/window favicon when available
    _logo_path = pathlib.Path(__file__).parent / "assets" / "logo.png"
    try:
        from PIL import Image as _PILImage  # transitive dep via streamlit
        _page_icon: object = _PILImage.open(_logo_path) if _logo_path.exists() else "🏗️"
    except Exception:
        _page_icon = "🏗️"

    st.set_page_config(
        page_title="DocSync HVAC",
        page_icon=_page_icon,
        layout="wide",
        initial_sidebar_state="auto",
    )
    init_db()
    apply_migrations()
    # Load persisted user preferences (e.g. AI model choice) once per session
    if not st.session_state.get("_user_prefs_loaded"):
        config.apply_user_prefs()
        st.session_state["_user_prefs_loaded"] = True

    render_theme()
    inject_compact_css()
    render_premium_overlay()

    from src.services import review_queue_service

    project_id = st.session_state.get("sel_project_id")
    attention_count = (
        review_queue_service.count_attention_items(project_id) if project_id else 0
    )
    badge_label = (
        f"🔴 Review Queue ({attention_count})"
        if attention_count > 0
        else "Review Queue"
    )
    nav_labels = [badge_label if page == "Review Queue" else page for page in PAGES]
    label_to_page = {
        (badge_label if page == "Review Queue" else page): page for page in PAGES
    }
    # Honour deferred navigation from navigate_with_prefill. Setting "nav"
    # must happen BEFORE render_sidebar instantiates the radio widget — doing
    # it inside a button click handler (after the radio already rendered) raises
    # StreamlitAPIException. navigate_with_prefill stores the target in
    # "_pending_nav" and we apply it here on the next run.
    pending_nav = st.session_state.pop("_pending_nav", None)
    if pending_nav is not None:
        st.session_state["nav"] = pending_nav

    current_nav = st.session_state.get("nav")
    if current_nav == "Review Queue" or (
        isinstance(current_nav, str) and current_nav.startswith("🔴 Review Queue")
    ):
        st.session_state["nav"] = badge_label

    if project_id:
        search_query = st.text_input(
            "Search project",
            key="_global_search_query",
            placeholder="Search RFIs, defects, actions, documents, equipment...",
            label_visibility="collapsed",
        )
        if search_query and len(search_query.strip()) >= 3:
            from src.services import global_search_service

            results = global_search_service.search(project_id, search_query)
            if results:
                cols = st.columns(min(len(results), 3))
                for idx, result in enumerate(results[:6]):
                    icon = {
                        "rfi": "RFI",
                        "defect": "DEF",
                        "action": "ACT",
                        "document": "DOC",
                        "equipment_tag": "EQ",
                    }.get(result.entity_type, "GO")
                    with cols[idx % len(cols)]:
                        if st.button(
                            f"{icon} {result.title[:40]}",
                            key=f"_gs_{result.entity_type}_{result.entity_id}",
                            help=result.snippet,
                            use_container_width=True,
                        ):
                            if result.prefill_key:
                                navigate_with_prefill(
                                    result.page,
                                    result.prefill_key,
                                    result.prefill_data,
                                )
                            else:
                                st.session_state["_pending_nav"] = result.page
                                st.rerun()
            else:
                st.caption("No results found.")

    choice = render_sidebar(nav_labels)
    if choice is None:
        choice = next(iter(PAGES))
    else:
        choice = label_to_page.get(choice, choice)
    PAGES[choice]()
    # Best-effort scroll reset after page navigation.
    st.markdown("<script>window.scrollTo(0, 0);</script>", unsafe_allow_html=True)


if __name__ == "__main__":
    main()
