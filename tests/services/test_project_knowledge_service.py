"""Tests for project-wide local AI knowledge chat."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from src import config
from src.domain.errors import LocalAiUnavailableError, ValidationError
from src.domain.models import DefectCreate, DocumentFilters, ProjectCreate, RfiCreate
from src.services import (
    audit_service,
    defect_service,
    local_ai_service,
    project_knowledge_service,
    project_service,
    register_service,
    rfi_service,
)


@pytest.fixture
def project_id(tmp_env, project_base_path) -> str:
    project = project_service.create_project(
        ProjectCreate(name="KnowledgeTest", base_path=str(project_base_path)),
        actor="test_actor",
    )
    return project.project_id


def _enable_ai(monkeypatch: pytest.MonkeyPatch, model: str = "gemma4:e4b") -> None:
    monkeypatch.setattr(
        config,
        "settings",
        replace(
            config.settings,
            local_ai_enabled=True,
            local_ai_model=model,
            local_ai_base_url="http://localhost:11434",
        ),
    )


def test_search_finds_register_text_and_rfi_evidence(project_id):
    register_service.upload_documents(
        project_id,
        [
            (
                "L03-HVAC-Addendum-02-RevB.txt",
                (
                    b"Addendum 02 changed AHU-L03-01 access panel clearance "
                    b"and diffuser coordination scope."
                ),
            )
        ],
        actor="doc_control",
    )
    rfi_service.create(
        project_id,
        RfiCreate(
            number="RFI-021",
            title="Clarify AHU-L03-01 access panel clearance",
            raised_date=date(2026, 5, 1),
            query_text="Confirm revised access clearance from Addendum 02.",
            related_equipment_tag="AHU-L03-01",
        ),
        actor="engineer",
    )

    hits = project_knowledge_service.search(
        project_id,
        "When did AHU-L03-01 access panel clearance change?",
    )

    citations = [hit.source.citation for hit in hits]
    assert any("Document Register" in citation for citation in citations)
    assert any("RFIs > RFI-021" in citation for citation in citations)
    assert any("Addendum 02" in hit.excerpt for hit in hits)


def test_search_can_include_project_folder_files(project_id, project_base_path: Path):
    scope = project_base_path / "scope_notes.md"
    scope.write_text(
        "Scope note: mechanical contractor owns attenuator access doors.",
        encoding="utf-8",
    )

    hits = project_knowledge_service.search(
        project_id,
        "Who owns attenuator access doors?",
        include_project_files=True,
    )

    assert hits
    assert hits[0].source.source_type == "project_file"
    assert "Project folder > scope_notes.md" in hits[0].source.citation


def test_build_messages_requires_evidence_citations():
    source = project_knowledge_service.KnowledgeSource(
        source_id="rfi:rfi_123",
        source_type="rfi",
        title="RFI RFI-001",
        citation="RFIs > RFI-001",
        text="Query text about access panels.",
    )
    hit = project_knowledge_service.KnowledgeHit(
        source=source,
        score=12,
        excerpt="Query text about access panels.",
    )

    messages = project_knowledge_service.build_messages(
        "What is unclear about access panels?",
        [hit],
    )

    system = messages[0]["content"].lower()
    user = messages[1]["content"]
    assert "answer only from the provided evidence" in system
    assert "do not invent dates" in system
    assert "[K1] RFIs > RFI-001" in user
    assert "**Short answer**" in user


def test_answer_question_calls_local_ai_and_audits_lightweight_metadata(
    monkeypatch,
    project_id,
):
    _enable_ai(monkeypatch)
    defect_service.create(
        project_id,
        DefectCreate(
            location="Level 03 plantroom",
            equipment_tag="AHU-L03-01",
            description="Access panel fouls chilled water valve set.",
            severity="High",
            raised_date=date(2026, 5, 2),
        ),
        actor="qa",
    )
    seen: dict = {}

    def fake_chat(messages, *, model=None, temperature=0.1):
        seen["messages"] = messages
        seen["model"] = model
        seen["temperature"] = temperature
        return local_ai_service.LocalAiResponse(
            model=model or "gemma4:e4b",
            content=(
                "- **Short answer** — The access issue is recorded against "
                "AHU-L03-01. [K1]\n"
                "- **Evidence** — [K1] identifies the high defect.\n"
                "- **Gaps / uncertainty** — Scope owner is not confirmed.\n"
                "- **Suggested next check** — Review the related drawing."
            ),
            raw={"ok": True},
        )

    monkeypatch.setattr(project_knowledge_service.local_ai_service, "chat", fake_chat)

    result = project_knowledge_service.answer_question(
        project_id,
        "What access issue is open for AHU-L03-01?",
        actor="reviewer",
    )

    assert result.model == "gemma4:e4b"
    assert "AHU-L03-01" in result.answer
    assert result.audit_id is not None
    assert seen["model"] == "gemma4:e4b"
    assert seen["temperature"] == 0.1
    assert "What access issue is open" in seen["messages"][1]["content"]

    events = audit_service.list_events(
        project_id=project_id,
        event_types=["ai_assist"],
    )
    assert len(events) == 1
    payload = events[0].payload
    assert payload["task"] == "project_knowledge_chat"
    assert payload["model"] == "gemma4:e4b"
    assert payload["draft_only"] is True
    assert payload["context_counts"]["evidence"] >= 1
    assert payload["question_length"] > 0
    assert "prompt" not in payload
    assert "response" not in payload


def test_answer_question_without_evidence_does_not_call_ai_or_audit(
    monkeypatch,
    project_id,
):
    _enable_ai(monkeypatch)

    def fail_chat(*_args, **_kwargs):
        raise AssertionError("chat should not be called without evidence")

    monkeypatch.setattr(project_knowledge_service.local_ai_service, "chat", fail_chat)

    result = project_knowledge_service.answer_question(
        project_id,
        "ZXQ unavailable nonsense term",
        actor="reviewer",
    )

    assert result.model is None
    assert result.audit_id is None
    assert "could not find matching evidence" in result.answer.lower()
    assert audit_service.list_events(
        project_id=project_id,
        event_types=["ai_assist"],
    ) == []


def test_answer_question_unavailable_ai_does_not_emit_audit(monkeypatch, project_id):
    _enable_ai(monkeypatch)
    register_service.upload_documents(
        project_id,
        [("scope.txt", b"Scope includes FCU condensate drain coordination.")],
        actor="doc_control",
    )

    def fake_chat(*_args, **_kwargs):
        raise LocalAiUnavailableError("offline", {"model": "gemma4:e4b"})

    monkeypatch.setattr(project_knowledge_service.local_ai_service, "chat", fake_chat)

    with pytest.raises(LocalAiUnavailableError):
        project_knowledge_service.answer_question(
            project_id,
            "What does the scope include for FCU condensate?",
            actor="reviewer",
        )

    assert audit_service.list_events(
        project_id=project_id,
        event_types=["ai_assist"],
    ) == []


def test_blank_question_rejected(project_id):
    with pytest.raises(ValidationError):
        project_knowledge_service.search(project_id, "   ")


def test_collect_sources_reads_registered_documents(project_id):
    register_service.upload_documents(
        project_id,
        [("SOW-HVAC-RevA.txt", b"Scope of works includes fire mode testing.")],
        actor="doc_control",
    )
    docs = register_service.list_documents(project_id, DocumentFilters(limit=10))

    sources = project_knowledge_service.collect_sources(project_id)

    assert docs
    assert any(
        source.source_id == f"document:{docs[0].document_id}"
        and "fire mode testing" in source.text
        for source in sources
    )


def test_score_source_does_not_treat_are_as_compare_token(project_id):
    """Regression: 'are' must be a stop word so 'Which RFIs are open?' does not
    substring-match 'compare' and boost Revision Compare sources above RFI ones.

    Specifically tests that:
    1. 'are' is stripped as a stop word so it never becomes a search token
    2. An RFI source scores higher than a Compare source for that query
    """
    from src.services.project_knowledge_service import (
        KnowledgeSource,
        _query_tokens,
        _score_source,
    )

    query = "Which RFIs are open?"
    tokens = _query_tokens(query)

    # "are" must be stripped as a stop word — it substring-matches "compare"
    assert "are" not in tokens, (
        "'are' was not removed as a stop word; it will substring-match 'compare' "
        "and falsely boost Revision Compare sources"
    )

    rfi_source = KnowledgeSource(
        source_id="rfi:1",
        source_type="rfi",
        title="Open RFI: Duct sizing clarification",
        citation="RFIs > RFI-001",
        text="This RFI is open and awaiting response. Related to duct sizing for AHU-L03.",
        metadata={},
    )
    compare_source = KnowledgeSource(
        source_id="compare:1",
        source_type="compare",
        title="Revision compare cmp_abc123",
        citation="Revision Compare > cmp_abc123",
        text="Revision comparison of drawing RevA versus RevB. Text diff status: changed.",
        metadata={},
    )

    rfi_score = _score_source(rfi_source, rfi_source.text.lower(), tokens, query.lower())
    compare_score = _score_source(
        compare_source, compare_source.text.lower(), tokens, query.lower()
    )

    assert rfi_score > compare_score, (
        f"RFI source (score={rfi_score}) should rank above Compare source "
        f"(score={compare_score}) for query '{query}'"
    )
