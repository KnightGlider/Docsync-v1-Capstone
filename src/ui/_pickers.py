"""Smart picker widgets — selectbox wrappers with free-type fallback."""

from __future__ import annotations

import streamlit as st

from src.services import lookups_service

_OTHER = "— Other (type below) —"
_NONE = "— None —"


def equipment_tag_picker(
    project_id: str,
    key: str,
    label: str = "Equipment tag",
    value: str | None = None,
    allow_freetype: bool = True,
    required: bool = False,
) -> str | None:
    """
    Equipment tag picker with optional free-type fallback.

    Returns the selected tag string or None.
    """
    tags = lookups_service.equipment_tags(project_id)

    # Build options: keep optional fields blank until a user chooses a value.
    options = tags[:] if required else [_NONE, *tags]
    if value and value not in options:
        options.insert(1 if not required else 0, value)

    # Add _OTHER if free-type is allowed
    if allow_freetype:
        options.append(_OTHER)

    # Find the initial index
    initial_index = 0
    if value and value in options:
        initial_index = options.index(value)

    selected = st.selectbox(label, options=options, index=initial_index, key=key)

    if selected == _OTHER:
        free_text = st.text_input(f"{label} (type here)", key=f"{key}_free")
        return free_text or None
    if selected == _NONE:
        return None

    return selected or None


def document_picker(
    project_id: str,
    key: str,
    label: str = "Document",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """
    Document picker that returns document_id.

    Each item is a dict with 'document_id', 'filename', 'revision' keys.
    """
    docs = lookups_service.documents_for_picker(project_id)

    # Build label list and map to document_ids
    labels = []
    doc_ids = []
    for doc in docs:
        doc_id = doc["document_id"]
        filename = doc["filename"]
        revision = doc.get("revision", "—")
        label_str = f"{filename} ({revision})"
        labels.append(label_str)
        doc_ids.append(doc_id)

    # If value is provided and not in doc_ids, prepend it
    if value and value not in doc_ids:
        labels.insert(0, value)
        doc_ids.insert(0, value)

    # Add _OTHER if free-type is allowed
    if allow_freetype:
        labels.append(_OTHER)
        doc_ids.append(_OTHER)

    # Find initial index
    initial_index = 0
    if value and value in doc_ids:
        initial_index = doc_ids.index(value)

    selected_label = st.selectbox(label, options=labels, index=initial_index, key=key)

    if selected_label == _OTHER:
        free_text = st.text_input(f"{label} (type here)", key=f"{key}_free")
        return free_text or None

    # Return the document_id, not the label
    selected_idx = labels.index(selected_label)
    return doc_ids[selected_idx] or None


def person_picker(
    project_id: str,
    key: str,
    label: str = "Person",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """
    Person picker from people_seen (names from RFI/defect/action tables).

    Returns the selected person name or None.
    """
    people = lookups_service.people_seen(project_id)

    # Keep optional fields blank until a user chooses a value.
    options = [_NONE, *people]
    if value and value not in options:
        options.insert(1, value)

    # Add _OTHER if free-type is allowed
    if allow_freetype:
        options.append(_OTHER)

    # Find initial index
    initial_index = 0
    if value and value in options:
        initial_index = options.index(value)

    selected = st.selectbox(label, options=options, index=initial_index, key=key)

    if selected == _OTHER:
        free_text = st.text_input(f"{label} (type here)", key=f"{key}_free")
        return free_text or None
    if selected == _NONE:
        return None

    return selected or None


def level_picker(
    project_id: str,
    key: str,
    label: str = "Level",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """
    Level picker from levels_seen (level values from documents).

    Returns the selected level or None.
    """
    levels = lookups_service.levels_seen(project_id)

    # If value is provided and not in levels, prepend it
    options = levels[:]
    if value and value not in options:
        options.insert(0, value)

    # Add _OTHER if free-type is allowed
    if allow_freetype:
        options.append(_OTHER)

    # Find initial index
    initial_index = 0
    if value and value in options:
        initial_index = options.index(value)

    selected = st.selectbox(label, options=options, index=initial_index, key=key)

    if selected == _OTHER:
        free_text = st.text_input(f"{label} (type here)", key=f"{key}_free")
        return free_text or None

    return selected or None


def area_picker(
    project_id: str,
    key: str,
    label: str = "Area",
    value: str | None = None,
    allow_freetype: bool = True,
) -> str | None:
    """
    Area picker from areas_seen (areas from documents and action_items).

    Returns the selected area or None.
    """
    areas = lookups_service.areas_seen(project_id)

    # If value is provided and not in areas, prepend it
    options = areas[:]
    if value and value not in options:
        options.insert(0, value)

    # Add _OTHER if free-type is allowed
    if allow_freetype:
        options.append(_OTHER)

    # Find initial index
    initial_index = 0
    if value and value in options:
        initial_index = options.index(value)

    selected = st.selectbox(label, options=options, index=initial_index, key=key)

    if selected == _OTHER:
        free_text = st.text_input(f"{label} (type here)", key=f"{key}_free")
        return free_text or None

    return selected or None
