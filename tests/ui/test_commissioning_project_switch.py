"""Streamlit smoke tests for Commissioning page project isolation."""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from src.domain.models import ProjectCreate
from src.services import project_service


def _render_commissioning_after_project_switch(
    project_a_id: str, project_b_id: str, template_dir: str
) -> None:
    from pathlib import Path

    import streamlit as st

    from src.ui import commissioning

    commissioning._TEMPLATE_DIR = Path(template_dir)
    st.session_state["comm_last_project_id"] = project_a_id
    st.session_state["comm_attachments"] = {
        "TAB report": {
            "source": "browse",
            "path": "C:/tmp/project-a-tab-report.pdf",
        }
    }
    st.session_state["sel_project_id"] = project_b_id
    commissioning.render()
    st.caption(
        f"comm_attachments_empty={not bool(st.session_state.get('comm_attachments'))}"
    )


def test_commissioning_project_switch_clears_browse_attachment_state(
    tmp_env, project_base_path
):
    template_dir = tmp_env["root"] / "templates" / "commissioning"
    template_dir.mkdir(parents=True)
    (template_dir / "commissioning_template_switch_smoke.csv").write_text(
        "\n".join(
            [
                "item,required,category,notes",
                "TAB report,Y,tab_reports,Provide signed TAB report.",
            ]
        ),
        encoding="utf-8",
    )
    project_a = project_service.create_project(
        ProjectCreate(name="CommissioningSwitchA", base_path=str(project_base_path)),
        actor="test_actor",
    )
    project_b_path = tmp_env["root"] / "site" / "project_b"
    project_b_path.mkdir(parents=True)
    project_b = project_service.create_project(
        ProjectCreate(name="CommissioningSwitchB", base_path=str(project_b_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_commissioning_after_project_switch,
        args=(project_a.project_id, project_b.project_id, str(template_dir)),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any(
        "comm_attachments_empty=True" in node.value for node in app.caption
    )
