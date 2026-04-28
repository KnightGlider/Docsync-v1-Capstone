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
from src.ui import commissioning, compare, home, register, tags
from src.ui._components import render_sidebar

log = get_logger(__name__)

PAGES = {
    "Home / Dashboard": home.render,
    "Document Register": register.render,
    "Revision Compare": compare.render,
    "Tag Reconciliation": tags.render,
    "Commissioning Pack": commissioning.render,
    # Future modules (one per session, Playbook §4):
    # "Commissioning Pack": commissioning.render,
    # "Procurement Planner": procurement.render,
    # "Audit Log":          audit.render,
}


def main() -> None:
    st.set_page_config(
        page_title="DocSync Scheduler",
        page_icon="📁",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    init_db()
    apply_migrations()

    render_sidebar()
    choice = st.sidebar.radio("Navigation", list(PAGES.keys()), key="nav")
    PAGES[choice]()


if __name__ == "__main__":
    main()
