"""Tests for the Wave 2 density helpers."""

import streamlit as st


def test_compact_css_injected_when_active(monkeypatch):
    injected = []
    monkeypatch.setattr(st, "session_state", {"_compact_mode": True})
    monkeypatch.setattr(
        st,
        "markdown",
        lambda content, **kwargs: injected.append(content),
    )

    from src.ui._components import inject_compact_css

    inject_compact_css()

    assert any("block-container" in content for content in injected)


def test_compact_css_not_injected_when_inactive(monkeypatch):
    injected = []
    monkeypatch.setattr(st, "session_state", {"_compact_mode": False})
    monkeypatch.setattr(
        st,
        "markdown",
        lambda content, **kwargs: injected.append(content),
    )

    from src.ui._components import inject_compact_css

    inject_compact_css()

    assert not injected
