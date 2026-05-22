"""Equipment Attachments page.

Two tabs
--------
  📂 Project Calibration Certs
      Generic calibration certificates and supporting docs that apply to ALL
      commissioning checklists in this project (e.g. balometer cert, manometer
      cert, method statement). Uploaded once here; referenced / bundled into
      every export pack.

  📎 Session Attachments
      Browse and add per-session attachments (markups, photos, site notes)
      tied to a specific checklist fill session. Wraps comm_session_service
      upload/delete so technicians have a single attachment hub.
"""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from src.infrastructure.fmt import fmt_date_au, fmt_datetime_au
from src.services import comm_session_service, equipment_attachment_service

_CATEGORY_LABELS = equipment_attachment_service.CATEGORY_LABELS
_CATEGORIES = equipment_attachment_service.CATEGORIES


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _expiry_badge(expiry: str | None) -> str:
    """Return coloured HTML badge for cert expiry status."""
    if not expiry:
        return ""
    from datetime import date

    try:
        exp = date.fromisoformat(expiry[:10])
    except ValueError:
        return ""
    today = date.today()
    diff = (exp - today).days
    if diff < 0:
        return '<span style="background:#FBE1DC;color:#9B2D20;padding:2px 7px;border-radius:10px;font-size:0.8em">⚠️ Expired</span>'
    elif diff <= 30:
        return f'<span style="background:#FFF3CD;color:#7D5A00;padding:2px 7px;border-radius:10px;font-size:0.8em">⚡ Expires {fmt_date_au(expiry)}</span>'
    else:
        return f'<span style="background:#DCF3E5;color:#246B43;padding:2px 7px;border-radius:10px;font-size:0.8em">✅ Valid to {fmt_date_au(expiry)}</span>'


# ---------------------------------------------------------------------------
# Tab 1 — Project Calibration Certs
# ---------------------------------------------------------------------------


def _render_project_certs(project_id: str) -> None:
    st.markdown(
        "Upload **generic calibration certificates** and supporting documents "
        "that apply across all commissioning checklists in this project — "
        "e.g. balometer cert, manometer cert, method statements. "
        "These are bundled into every Export Pack ZIP automatically."
    )
    st.markdown("---")

    # ── Upload form ──────────────────────────────────────────────────────────
    with st.expander("➕ Add new attachment", expanded=False):
        c1, c2 = st.columns(2)
        instrument_name = c1.text_input(
            "Instrument / document name",
            placeholder="e.g. Shortridge FlowHood ADM-860C",
            key="ea_instrument_name",
        )
        category = c2.selectbox(
            "Category",
            options=_CATEGORIES,
            format_func=lambda x: _CATEGORY_LABELS.get(x, x),
            key="ea_category",
        )
        c3, c4 = st.columns(2)
        cert_number = c3.text_input(
            "Certificate / reference number",
            placeholder="e.g. CAL-2026-1042",
            key="ea_cert_number",
        )
        c5, c6 = st.columns(2)
        valid_from = c5.date_input("Valid from", value=None, key="ea_valid_from")
        expiry_date = c6.date_input("Expiry date", value=None, key="ea_expiry_date")
        notes = st.text_area(
            "Notes (optional)",
            placeholder="e.g. Annual NATA-accredited calibration",
            height=80,
            key="ea_notes",
        )
        uploaded_file = st.file_uploader(
            "Attach file (PDF, image, DOCX, etc.)",
            key="ea_file",
            type=["pdf", "png", "jpg", "jpeg", "docx", "doc", "xlsx", "txt"],
        )
        if st.button("💾 Save attachment", key="ea_save_btn", type="primary"):
            if not instrument_name.strip():
                st.error("Instrument / document name is required.")
            elif uploaded_file is None:
                st.error("Please upload a file.")
            else:
                try:
                    equipment_attachment_service.add(
                        project_id=project_id,
                        instrument_name=instrument_name.strip(),
                        category=category,
                        cert_number=cert_number.strip() or None,
                        valid_from=valid_from.isoformat() if valid_from else None,
                        expiry_date=expiry_date.isoformat() if expiry_date else None,
                        filename=uploaded_file.name,
                        file_bytes=uploaded_file.read(),
                        notes=notes.strip() or None,
                        actor=st.session_state.get("user_name", "user"),
                    )
                    st.success(f"✅ Saved **{uploaded_file.name}** for *{instrument_name.strip()}*.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Failed to save: {exc}")

    # ── Existing certs ────────────────────────────────────────────────────────
    attachments = equipment_attachment_service.list(project_id)
    if not attachments:
        st.info("No project-level attachments yet. Add calibration certs above.")
        return

    st.markdown(f"**{len(attachments)} attachment(s) on file**")

    for att in attachments:
        att_id = att["attachment_id"]
        cat_label = _CATEGORY_LABELS.get(att.get("category", ""), att.get("category", ""))
        expiry_html = _expiry_badge(att.get("expiry_date"))

        with st.expander(
            f"📄 {att['instrument_name']} — {cat_label}",
            expanded=False,
        ):
            c1, c2 = st.columns([3, 1])
            with c1:
                if att.get("cert_number"):
                    st.markdown(f"**Cert #:** {att['cert_number']}")
                col_a, col_b = st.columns(2)
                if att.get("valid_from"):
                    col_a.markdown(f"**Valid from:** {fmt_date_au(att['valid_from'])}")
                if att.get("expiry_date"):
                    col_b.markdown(f"**Expiry:** {fmt_date_au(att['expiry_date'])}")
                    if expiry_html:
                        st.markdown(expiry_html, unsafe_allow_html=True)
                if att.get("notes"):
                    st.markdown(f"**Notes:** {att['notes']}")
                st.caption(
                    f"File: {att['filename']}  •  Added: {fmt_datetime_au(att.get('created_at'))}"
                )

            with c2:
                # Download button
                file_bytes = equipment_attachment_service.get_file_bytes(att_id)
                if file_bytes:
                    st.download_button(
                        "⬇️ Download",
                        data=file_bytes,
                        file_name=att["filename"],
                        key=f"ea_dl_{att_id}",
                    )
                else:
                    st.warning("File missing")

                # Delete
                if st.button("🗑️ Delete", key=f"ea_del_{att_id}"):
                    st.session_state[f"ea_confirm_del_{att_id}"] = True

            if st.session_state.get(f"ea_confirm_del_{att_id}"):
                st.warning(
                    f"Delete **{att['instrument_name']}** ({att['filename']})? This cannot be undone."
                )
                col_yes, col_no = st.columns(2)
                if col_yes.button("Yes, delete", key=f"ea_del_yes_{att_id}", type="primary"):
                    equipment_attachment_service.delete(att_id)
                    st.session_state.pop(f"ea_confirm_del_{att_id}", None)
                    st.success("Deleted.")
                    st.rerun()
                if col_no.button("Cancel", key=f"ea_del_no_{att_id}"):
                    st.session_state.pop(f"ea_confirm_del_{att_id}", None)
                    st.rerun()


# ---------------------------------------------------------------------------
# Tab 2 — Session Attachments
# ---------------------------------------------------------------------------


def _render_session_attachments(project_id: str) -> None:
    st.markdown(
        "Upload **session-specific attachments** (site markups, photos, test notes) "
        "tied to a particular commissioning checklist fill session. "
        "These are included in that session's Export Pack ZIP."
    )
    st.markdown("---")

    # Load all sessions for this project
    sessions = comm_session_service.list_sessions(project_id)
    if not sessions:
        st.info("No commissioning fill sessions found for this project. "
                "Create one in **Commissioning Pack → Fill Checklist**.")
        return

    session_options = {
        f"{s['area_or_system']} ({s['status'].title()}) — {fmt_datetime_au(s.get('created_at'))}": s["session_id"]
        for s in sessions
    }
    chosen_label = st.selectbox(
        "Select session",
        options=list(session_options.keys()),
        key="ea_sess_select",
    )
    session_id = session_options[chosen_label]
    sess = comm_session_service.get_session(session_id)

    st.markdown(f"**Template:** {sess.get('template_name', '—')}  •  "
                f"**Status:** {sess.get('status', '—').title()}")

    # ── Upload form ──────────────────────────────────────────────────────────
    from src.infrastructure.comm_templates_builtin import UPLOAD_CATEGORIES  # noqa

    with st.expander("➕ Add attachment to this session", expanded=False):
        c1, c2 = st.columns(2)
        label = c1.text_input("Label / description", key="ea_sess_label",
                               placeholder="e.g. Site markup Page 3")
        upload_cat = c2.selectbox("Category", options=list(UPLOAD_CATEGORIES),
                                  key="ea_sess_cat")
        sess_file = st.file_uploader(
            "File",
            key="ea_sess_file",
            type=["pdf", "png", "jpg", "jpeg", "docx", "xlsx", "txt"],
        )
        if st.button("💾 Attach", key="ea_sess_save", type="primary"):
            if sess_file is None:
                st.error("Please choose a file to upload.")
            else:
                try:
                    comm_session_service.upload_attachment(
                        session_id=session_id,
                        filename=sess_file.name,
                        file_bytes=sess_file.read(),
                        label=label.strip() or None,
                        category=upload_cat,
                    )
                    st.success(f"Attached **{sess_file.name}**.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"Upload failed: {exc}")

    # ── Existing uploads ─────────────────────────────────────────────────────
    uploads = sess.get("uploads", [])
    if not uploads:
        st.info("No attachments yet for this session.")
        return

    st.markdown(f"**{len(uploads)} attachment(s)**")
    for upl in uploads:
        uid = upl["upload_id"]
        path = Path(upl["stored_path"])
        with st.expander(
            f"📎 {upl.get('label') or upl['filename']} — {upl.get('category', '')}",
            expanded=False,
        ):
            st.caption(
                f"File: {upl['filename']}  •  Added: {fmt_datetime_au(upl.get('created_at'))}"
            )
            c1, c2 = st.columns([3, 1])
            with c2:
                if path.exists():
                    data = path.read_bytes()
                    st.download_button(
                        "⬇️ Download",
                        data=data,
                        file_name=upl["filename"],
                        key=f"ea_sess_dl_{uid}",
                    )
                else:
                    st.warning("File missing")
                if st.button("🗑️ Delete", key=f"ea_sess_del_{uid}"):
                    st.session_state[f"ea_sess_confirm_{uid}"] = True

            if st.session_state.get(f"ea_sess_confirm_{uid}"):
                st.warning("Delete this attachment? This cannot be undone.")
                col_y, col_n = st.columns(2)
                if col_y.button("Yes, delete", key=f"ea_sess_del_yes_{uid}", type="primary"):
                    comm_session_service.delete_attachment(uid)
                    st.session_state.pop(f"ea_sess_confirm_{uid}", None)
                    st.success("Deleted.")
                    st.rerun()
                if col_n.button("Cancel", key=f"ea_sess_del_no_{uid}"):
                    st.session_state.pop(f"ea_sess_confirm_{uid}", None)
                    st.rerun()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def render() -> None:
    st.title("🗂️ Equipment Attachments")
    project_id = st.session_state.get("sel_project_id")
    if not project_id:
        st.warning("Select a project from the sidebar first.")
        return

    # Expiry summary banner
    attachments = equipment_attachment_service.list(project_id)
    expired = [a for a in attachments if _cert_expired(a.get("expiry_date"))]
    expiring_soon = [
        a for a in attachments
        if not _cert_expired(a.get("expiry_date")) and _cert_expiring_soon(a.get("expiry_date"))
    ]
    if expired:
        st.error(
            f"⚠️ **{len(expired)} certificate(s) expired** — check Project Certs tab and renew."
        )
    elif expiring_soon:
        st.warning(
            f"⚡ **{len(expiring_soon)} certificate(s) expiring within 30 days** — plan renewals."
        )

    tab1, tab2 = st.tabs(["📂 Project Calibration Certs", "📎 Session Attachments"])
    with tab1:
        _render_project_certs(project_id)
    with tab2:
        _render_session_attachments(project_id)


def _cert_expired(expiry: str | None) -> bool:
    if not expiry:
        return False
    from datetime import date

    try:
        return date.fromisoformat(expiry[:10]) < date.today()
    except ValueError:
        return False


def _cert_expiring_soon(expiry: str | None) -> bool:
    if not expiry:
        return False
    from datetime import date, timedelta

    try:
        return date.today() <= date.fromisoformat(expiry[:10]) <= date.today() + timedelta(days=30)
    except ValueError:
        return False
