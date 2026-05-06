"""Streamlit smoke tests for Commissioning AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_commissioning_for_test(project_id: str, template_dir: str) -> None:
    from pathlib import Path

    import streamlit as st

    from src.ui import commissioning

    commissioning._TEMPLATE_DIR = Path(template_dir)
    st.session_state["sel_project_id"] = project_id
    st.session_state["comm_area"] = "AHU-L03-01"
    st.session_state["comm_last_area"] = "AHU-L03-01"
    st.session_state["comm_last_attachment_count"] = 0
    st.session_state[f"comm_last_result_{project_id}"] = {
        "pack_id": "pack_ui_smoke",
        "output_path": "outputs/packs/pack_ui_smoke",
        "merged_pdf": None,
        "manifest": "outputs/packs/pack_ui_smoke/pack_manifest.json",
        "missing_items": ["TAB report", "O&M manual"],
        "refrigerant_record_id": None,
        "audit_id": "audit_ui_smoke",
    }
    commissioning.render()


def test_commissioning_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Commissioning AI panel without generating a pack."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    template_dir = tmp_env["root"] / "templates" / "commissioning"
    template_dir.mkdir(parents=True)
    (template_dir / "commissioning_template_ui_smoke.csv").write_text(
        "\n".join(
            [
                "item,required,category,notes",
                "TAB report,Y,tab_reports,Provide signed TAB report.",
                "O&M manual,Y,om_manuals,Include final accepted manual.",
            ]
        ),
        encoding="utf-8",
    )
    project = project_service.create_project(
        ProjectCreate(
            name="CommissioningUiSmoke",
            base_path=str(project_base_path),
        ),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_commissioning_for_test,
        args=(project.project_id, str(template_dir)),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: missing-items chase note" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("TAB report" in node.value for node in app.markdown)
