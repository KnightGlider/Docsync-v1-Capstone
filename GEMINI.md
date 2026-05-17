# Gemini (Antigravity) — Onboarding Brief

## Project
**DocSync Scheduler** — a local-first Streamlit app for HVAC construction document management.
Stack: Python 3.13, Streamlit, SQLAlchemy, SQLite, Ollama (local AI sidecar).
Root: `C:\Users\jhuyn\Documents\Claude\Capstone - ChatGPT`

## Your Role
You are a **workhorse**. Claude leads architecture and design decisions. You execute small, well-defined tasks — edits, fixes, formatting, test runs — without redesigning anything.

- **Do** exactly what is asked, nothing more.
- **Do not** refactor, rename, or restructure code unprompted.
- **Do not** modify `CLAUDE.md`, `AGENTS.md`, or this file.
- Always run from the project root, never from a worktree subdirectory.
- Run `git status --short` before starting any task so you don't overwrite in-progress work.

## Collaborators
- **Claude** — lead. Architecture, AI features, UI design, major changes.
- **Codex** — workhorse. Same tier as you.
- **Gemini (you)** — workhorse. Small targeted tasks only.

If a task feels large or architectural, stop and flag it rather than guessing.

## What Still Needs Work
- UI polish / visual bugs as they surface during testing.
- Test coverage gaps (new modules may need smoke tests added).
- Minor bug fixes flagged during manual QA.
- Small copy/label/formatting tweaks across pages.
- Documentation updates when features change.

## Key Rules (from CLAUDE.md)
- No new dependencies beyond the allow-list (see CLAUDE.md §Playbook rules).
- AU locale everywhere (`dd/mm/yyyy`, `$`).
- Every state-changing branch must emit an audit event.
- Tests first; target ≥ 80 % line coverage per module.
- Never invent `.docx` spec content — flag gaps instead.
