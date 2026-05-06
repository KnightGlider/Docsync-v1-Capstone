"""Streamlit smoke tests for Procurement Planner AI affordances."""

from __future__ import annotations

from dataclasses import replace

from streamlit.testing.v1 import AppTest

from src import config
from src.domain.models import ProjectCreate
from src.services import project_service


def _render_procurement_for_test(project_id: str) -> None:
    import streamlit as st

    from src.domain.models import (
        NegativeWindow,
        ProcurementItemResult,
        ProcurementPlanResult,
    )
    from src.ui import procurement

    st.session_state["sel_project_id"] = project_id
    st.session_state[f"proc_last_result_{project_id}"] = ProcurementPlanResult(
        plan_id="proc_ui_smoke",
        items=[
            ProcurementItemResult(
                item_name="AHU-L03-01",
                order_by_date="2026-04-03",
                deposit_outflow={
                    "event_date": "2026-04-03",
                    "amount": 15000.0,
                    "type": "outflow",
                    "note": "Deposit AHU-L03-01",
                },
                delivery_outflow={
                    "event_date": "2026-05-12",
                    "amount": 35000.0,
                    "type": "outflow",
                    "note": "Delivery AHU-L03-01",
                },
                risk_flag=True,
                risk_reason="Order date falls before current cash inflow.",
                mitigation_prompt="Consider later deposit or earlier claim.",
            )
        ],
        cashflow_series=[
            {"date": "2026-04-03", "balance": -15000.0},
            {"date": "2026-04-10", "balance": -5000.0},
        ],
        negative_windows=[
            NegativeWindow(
                start="2026-04-03",
                end="2026-04-10",
                duration_days=8,
                max_shortfall=15000.0,
            )
        ],
    )
    procurement.render()


def test_procurement_ai_panel_renders_when_ollama_unavailable(
    tmp_env,
    project_base_path,
    monkeypatch,
):
    """Smoke-test the Procurement AI panel without running a plan or Ollama."""
    monkeypatch.setattr(
        config,
        "settings",
        replace(config.settings, local_ai_enabled=False),
    )
    project = project_service.create_project(
        ProjectCreate(name="ProcurementUiSmoke", base_path=str(project_base_path)),
        actor="test_actor",
    )

    app = AppTest.from_function(
        _render_procurement_for_test,
        args=(project.project_id,),
        default_timeout=15,
    )
    app.run()

    assert not app.exception
    assert any("AI: cashflow mitigation plan" in node.value for node in app.markdown)
    assert any("Local AI is disabled" in node.value for node in app.warning)
    assert any("Plan id: `proc_ui_smoke`" in node.value for node in app.caption)
