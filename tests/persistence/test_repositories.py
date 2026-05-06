from __future__ import annotations

from typing import Any

from src.persistence import repositories
from src.persistence.db import get_conn

NOW = "2026-05-06T00:00:00Z"


class ExplodingConnection:
    def execute(self, *args: Any, **kwargs: Any) -> None:
        raise AssertionError("execute should not be called")


def _project_row(project_id: str, name: str) -> dict[str, Any]:
    return {
        "project_id": project_id,
        "name": name,
        "base_path": f"C:/tmp/{project_id}",
        "created_at": NOW,
        "updated_at": NOW,
    }


def _document_row(
    project_id: str, document_id: str, *, ai_priority: str | None = None
) -> dict[str, Any]:
    return {
        "document_id": document_id,
        "project_id": project_id,
        "family_id": f"fam_{document_id}",
        "title": f"Document {document_id}",
        "filename": f"{document_id}.pdf",
        "stored_path": f"C:/tmp/{project_id}/{document_id}.pdf",
        "level": "L1",
        "discipline": "HVAC",
        "status": "Draft",
        "current_rev": "A",
        "manual_override": 0,
        "ai_priority": ai_priority,
        "created_at": NOW,
        "updated_at": NOW,
    }


def _document_version_row(
    document_id: str, version_id: str, *, notes: str | None = None
) -> dict[str, Any]:
    return {
        "version_id": version_id,
        "document_id": document_id,
        "revision": "A",
        "issue_date": None,
        "checksum": "abc123",
        "upload_date": NOW,
        "notes": notes,
    }


def _tag_run_row(project_id: str, tag_run_id: str) -> dict[str, Any]:
    return {
        "tag_run_id": tag_run_id,
        "project_id": project_id,
        "source_a_path": None,
        "source_b_path": None,
        "source_c_path": None,
        "suggestion_count": 0,
        "missing_count": 0,
        "duplicate_count": 0,
        "mapping_path": None,
        "approved_flag": 0,
        "approved_at": None,
        "approved_by": None,
        "created_at": NOW,
    }


def _tag_mapping_row(
    tag_run_id: str, mapping_id: str, from_tag: str, *, approved_flag: int = 0
) -> dict[str, Any]:
    return {
        "mapping_id": mapping_id,
        "tag_run_id": tag_run_id,
        "from_tag": from_tag,
        "to_tag": f"{from_tag}-N",
        "rule_applied": "exact",
        "confidence": 1.0,
        "approved_flag": approved_flag,
    }


def _audit_row(
    audit_id: str,
    *,
    project_id: str | None,
    event_type: str,
    actor: str = "tester",
    occurred_at: str = NOW,
) -> dict[str, Any]:
    return {
        "audit_id": audit_id,
        "event_type": event_type,
        "project_id": project_id,
        "actor": actor,
        "occurred_at": occurred_at,
        "payload_json": None,
        "correlation_id": None,
    }


def test_documents_patch_empty_fields_returns_without_execute():
    repositories.documents_patch(ExplodingConnection(), "doc_any", {})


def test_action_update_empty_fields_returns_without_execute():
    repositories.action_update(ExplodingConnection(), "action_any", {})


def test_tag_mappings_approve_empty_ids_returns_zero_without_execute():
    assert repositories.tag_mappings_approve(ExplodingConnection(), "run_any", []) == 0


def test_audit_events_list_all_none_filters_returns_all_rows(tmp_env):
    with get_conn() as conn:
        repositories.projects_insert(conn, _project_row("proj_audit_a", "Audit A"))
        repositories.projects_insert(conn, _project_row("proj_audit_b", "Audit B"))
        repositories.audit_events_insert(
            conn,
            _audit_row(
                "audit_all_a",
                project_id="proj_audit_a",
                event_type="project_create",
                occurred_at="2026-05-06T00:00:00Z",
            ),
        )
        repositories.audit_events_insert(
            conn,
            _audit_row(
                "audit_all_b",
                project_id="proj_audit_b",
                event_type="document_upload",
                occurred_at="2026-05-06T00:01:00Z",
            ),
        )

        rows = repositories.audit_events_list(
            conn,
            project_id=None,
            limit=10,
            event_types=None,
            actor=None,
            occurred_after_iso=None,
            occurred_before_iso=None,
        )

    assert {row["audit_id"] for row in rows} == {"audit_all_a", "audit_all_b"}


def test_document_version_nullable_notes_round_trips_as_none(tmp_env):
    with get_conn() as conn:
        repositories.projects_insert(conn, _project_row("proj_nullable", "Nullable"))
        repositories.documents_insert(
            conn, _document_row("proj_nullable", "doc_nullable")
        )
        repositories.document_versions_insert(
            conn, _document_version_row("doc_nullable", "ver_nullable", notes=None)
        )

        row = repositories.document_versions_get(conn, "ver_nullable")

    assert row is not None
    assert row["notes"] is None


def test_documents_list_unranked_matches_null_priority(tmp_env):
    with get_conn() as conn:
        repositories.projects_insert(conn, _project_row("proj_unranked", "Unranked"))
        repositories.documents_insert(
            conn, _document_row("proj_unranked", "doc_none", ai_priority=None)
        )
        repositories.documents_insert(
            conn, _document_row("proj_unranked", "doc_high", ai_priority="High")
        )

        rows = repositories.documents_list(
            conn, "proj_unranked", ai_priority="__UNRANKED__", limit=10
        )

    assert {row["document_id"] for row in rows} == {"doc_none"}


def test_tag_mappings_approve_only_touches_requested_ids(tmp_env):
    with get_conn() as conn:
        repositories.projects_insert(conn, _project_row("proj_tags", "Tags"))
        repositories.tag_runs_insert(conn, _tag_run_row("proj_tags", "run_tags"))
        repositories.tag_mappings_insert_many(
            conn,
            [
                _tag_mapping_row("run_tags", "map_a", "AHU-01"),
                _tag_mapping_row("run_tags", "map_b", "AHU-02"),
            ],
        )

        touched = repositories.tag_mappings_approve(conn, "run_tags", ["map_a"])
        rows = repositories.tag_mappings_for_run(conn, "run_tags")

    flags = {row["mapping_id"]: row["approved_flag"] for row in rows}
    assert touched == 1
    assert flags == {"map_a": 1, "map_b": 0}


def test_audit_events_list_filters_event_type_and_actor(tmp_env):
    with get_conn() as conn:
        repositories.projects_insert(conn, _project_row("proj_filter", "Filter"))
        repositories.audit_events_insert(
            conn,
            _audit_row(
                "audit_filter_a",
                project_id="proj_filter",
                event_type="document_upload",
                actor="alice",
                occurred_at="2026-05-06T00:00:00Z",
            ),
        )
        repositories.audit_events_insert(
            conn,
            _audit_row(
                "audit_filter_b",
                project_id="proj_filter",
                event_type="project_create",
                actor="alice",
                occurred_at="2026-05-06T00:01:00Z",
            ),
        )
        repositories.audit_events_insert(
            conn,
            _audit_row(
                "audit_filter_c",
                project_id="proj_filter",
                event_type="document_upload",
                actor="bob",
                occurred_at="2026-05-06T00:02:00Z",
            ),
        )

        rows = repositories.audit_events_list(
            conn,
            project_id="proj_filter",
            limit=10,
            event_types=["document_upload"],
            actor="ali",
        )

    assert [row["audit_id"] for row in rows] == ["audit_filter_a"]
