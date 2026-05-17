"""Streamlit smoke tests for Revision Compare AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_compare_for_test(project_id: str) -> None:
    import streamlit as st

    from src.ui import compare

    st.session_state["sel_project_id"] = project_id
    st.session_state["cmp_last_left_label"] = "Rev B - uploaded 01/04/2026"
    st.session_state["cmp_last_right_label"] = "Rev C - uploaded 08/04/2026"
    st.session_state[f"cmp_last_result_{project_id}"] = {
        "compare_id": "cmp_ui_smoke",
        "summary": {
            "metadata_changes": [
                {"field": "revision", "before": "B", "after": "C"},
                {
                    "field": "status",
                    "before": "For Review",
                    "after": "For Construction",
                },
            ],
            "text_diff_status": "completed",
            "text_diff_reason": None,
            "likely_changed_sections": 2,
        },
        "report_path": None,
    }
    compare.render()


def _render_compare_with_equipment_review_for_test(project_id: str) -> None:
    import streamlit as st

    from src.infrastructure.exporters import write_summary_json
    from src.infrastructure.file_store import output_dir
    from src.ui import compare

    st.session_state["sel_project_id"] = project_id
    st.session_state["cmp_last_left_label"] = "Rev B - uploaded 01/04/2026"
    st.session_state["cmp_last_right_label"] = "Rev C - uploaded 08/04/2026"
    st.session_state[f"cmp_last_result_{project_id}"] = {
        "compare_id": "cmp_ui_smoke",
        "summary": {
            "metadata_changes": [],
            "text_diff_status": "completed",
            "text_diff_reason": None,
            "likely_changed_sections": 1,
        },
        "report_path": None,
    }
    write_summary_json(
        output_dir("compare", "cmp_ui_smoke") / "summary.json",
        {
            "text_diff_preview": "+ AHU-L03-01 supply air 1,450 L/s",
            "equipment_airflow_comparison": [
                {
                    "equipment_tag": "AHU-L03-01",
                    "left_airflow": "1,200 L/S",
                    "right_airflow": "1,450 L/S",
                    "status": "changed",
                    "comment": "Airflow value differs between revisions.",
                },
                {
                    "equipment_tag": "FCU-L03-01",
                    "left_airflow": "220 L/S",
                    "right_airflow": "220 L/S",
                    "status": "matches",
                    "comment": "Airflow value appears unchanged.",
                },
                {
                    "equipment_tag": "FCU-L03-02",
                    "left_airflow": "TBD",
                    "right_airflow": "280 L/S",
                    "status": "needs_review",
                    "comment": "Left revision value was not clear in extracted text.",
                },
            ],
        },
    )
    st.session_state["ai_compare_cmp_ui_smoke"] = (
        "| AHU-L03-01 | 1,200 L/S | 1,450 L/S | changed |\n\n"
        "- **What changed** — AHU airflow changed.\n"
        "- **Site considerations** — Check balancing."
    )
    compare.render()


def test_compare_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Compare AI draft panel without requiring PDFs or Ollama."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="CompareUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_compare_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: change summary" in node.value for node in app.markdown)
    assert any(
        "AI: schedule impact predictor" in node.value for node in app.markdown
    )
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("Compare id:" in node.value for node in app.caption)


def test_compare_ai_review_renders_coloured_equipment_table(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="CompareUiTable", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_compare_with_equipment_review_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    markdown = "\n".join(node.value for node in app.markdown)
    assert not app.exception
    assert "ds-ai-compare-table" in markdown
    assert "AHU-L03-01" in markdown
    assert "1,450 L/S" in markdown
    assert "Changed" in markdown
    assert "FCU-L03-01" in markdown
    assert "Match" in markdown
    assert "Manual double-check checklist" in markdown
    # FCU-L03-02 is a "needs_review" row — it appears in the HTML equipment table
    # (rendered via st.markdown) and in the checklist (st.data_editor, not captured
    # by app.dataframe in Streamlit 1.56 testing API).
    assert "FCU-L03-02" in markdown
