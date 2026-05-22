"""Tests for Tag wizard session-state cleanup helper."""

from __future__ import annotations

import streamlit as st

from src.ui.tags import _clear_tag_wizard_state


def test_clear_removes_all_four_keys():
    project_id = "proj_test"
    st.session_state["tags_step"] = "review"
    st.session_state[f"tag_last_result_{project_id}"] = {"run_id": "r1"}
    st.session_state["tag_approved_ids"] = {"m1": True}
    st.session_state[f"tag_registered_sources_{project_id}"] = {"a": 1}

    _clear_tag_wizard_state(project_id)

    assert "tags_step" not in st.session_state
    assert f"tag_last_result_{project_id}" not in st.session_state
    assert "tag_approved_ids" not in st.session_state
    assert f"tag_registered_sources_{project_id}" not in st.session_state


def test_clear_is_safe_when_keys_absent():
    """Calling clear with no wizard keys set must not raise."""
    project_id = "proj_empty"
    # Ensure none of the keys are present
    for k in [
        "tags_step",
        f"tag_last_result_{project_id}",
        "tag_approved_ids",
        f"tag_registered_sources_{project_id}",
    ]:
        st.session_state.pop(k, None)

    _clear_tag_wizard_state(project_id)  # should not raise


def test_clear_only_removes_targeted_project_keys():
    """Keys for a different project_id must not be removed."""
    project_id = "proj_a"
    other_id = "proj_b"

    st.session_state[f"tag_last_result_{project_id}"] = {"run_id": "r1"}
    st.session_state[f"tag_registered_sources_{project_id}"] = {"a": 1}
    st.session_state[f"tag_last_result_{other_id}"] = {"run_id": "r2"}
    st.session_state[f"tag_registered_sources_{other_id}"] = {"b": 2}

    _clear_tag_wizard_state(project_id)

    assert f"tag_last_result_{project_id}" not in st.session_state
    assert f"tag_registered_sources_{project_id}" not in st.session_state
    # Other project keys must remain untouched
    assert f"tag_last_result_{other_id}" in st.session_state
    assert f"tag_registered_sources_{other_id}" in st.session_state
