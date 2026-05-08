"""Streamlit entrypoint. Top-level wiring only — no business logic.

Module build order (Playbook §4) means only the Home page is wired this session.
As register/compare/tags/commissioning/procurement/audit ship, add them to
`PAGES` below and import the page module from src.ui.
"""

from __future__ import annotations

import streamlit as st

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
    home,
    procurement,
    project_knowledge,
    register,
    rfis,
    tags,
    tender,
)
from src.ui._components import render_sidebar, render_theme

log = get_logger(__name__)

PAGES = {
    "Home / Dashboard": home.render,
    "Document Register": register.render,
    "Revision Compare": compare.render,
    "Tag Reconciliation": tags.render,
    "Commissioning Pack": commissioning.render,
    "Procurement Planner": procurement.render,
    "Equipment Schedule": equipment.render,
    "Tender Quote Review": tender.render,
    "RFIs": rfis.render,
    "Defects": defects.render,
    "Action Register": actions.render,
    "Local AI Assistant": ai_assistant.render,
    "Project Knowledge Chat": project_knowledge.render,
    "Audit Log": audit.render,
}


def main() -> None:
    st.set_page_config(
        page_title="DocSync Scheduler",
        page_icon="📁",
        layout="wide",
        initial_sidebar_state="auto",
    )
    init_db()
    apply_migrations()

    render_theme()
    choice = render_sidebar(list(PAGES.keys()))
    if choice is None:
        choice = next(iter(PAGES))
    PAGES[choice]()


if __name__ == "__main__":
    main()
