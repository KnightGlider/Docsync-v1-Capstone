"""Tests for the Wave 2 empty_state component."""

import streamlit as st


def test_empty_state_renders_without_action(monkeypatch):
    calls = []
    monkeypatch.setattr(st, "markdown", lambda *args, **kwargs: calls.append(args))
    monkeypatch.setattr(st, "button", lambda *args, **kwargs: False)

    from src.ui._components import empty_state

    empty_state("X", "No defects", "Log defects as you find them")

    rendered = " ".join(str(call) for call in calls)
    assert "No defects" in rendered
    assert "Log defects" in rendered


def test_empty_state_with_action_button(monkeypatch):
    pressed = []
    monkeypatch.setattr(st, "markdown", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        st,
        "button",
        lambda label, **kwargs: pressed.append(label) or False,
    )

    from src.ui._components import empty_state

    empty_state("X", "All done", "Nothing here", action_label="Do something")

    assert "Do something" in pressed
