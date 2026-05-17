"""DOCX generators for CITC and ITP sheets."""

from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls
from docx.shared import Pt, RGBColor


def _set_cell_background(cell, color_hex: str) -> None:
    """Set background color of a table cell."""
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    # Check if there is already a shd element
    shd = tcPr.find(qn('w:shd'))
    if shd is not None:
        tcPr.remove(shd)
    shading_elm = parse_xml(rf'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    tcPr.append(shading_elm)


def _set_table_borders(table) -> None:
    """Add simple borders to a table (requires oxml)."""
    tblPr = table._tbl.tblPr
    tblBorders = OxmlElement('w:tblBorders')
    for border_name in ['top', 'left', 'bottom', 'right', 'insideH', 'insideV']:
        border = OxmlElement(f'w:{border_name}')
        border.set(qn('w:val'), 'single')
        border.set(qn('w:sz'), '4')
        border.set(qn('w:space'), '0')
        border.set(qn('w:color'), '000000')
        tblBorders.append(border)
    tblPr.append(tblBorders)


def _add_page_number(run):
    """Add a page number field to a run."""
    fldChar1 = OxmlElement('w:fldChar')
    fldChar1.set(qn('w:fldCharType'), 'begin')
    instrText = OxmlElement('w:instrText')
    instrText.set(qn('xml:space'), 'preserve')
    instrText.text = "PAGE"
    fldChar2 = OxmlElement('w:fldChar')
    fldChar2.set(qn('w:fldCharType'), 'separate')
    fldChar3 = OxmlElement('w:fldChar')
    fldChar3.set(qn('w:fldCharType'), 'end')
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def _add_num_pages(run):
    """Add a num pages field to a run."""
    fldChar1 = OxmlElement('w:fldChar')
    fldChar1.set(qn('w:fldCharType'), 'begin')
    instrText = OxmlElement('w:instrText')
    instrText.set(qn('xml:space'), 'preserve')
    instrText.text = "NUMPAGES"
    fldChar2 = OxmlElement('w:fldChar')
    fldChar2.set(qn('w:fldCharType'), 'separate')
    fldChar3 = OxmlElement('w:fldChar')
    fldChar3.set(qn('w:fldCharType'), 'end')
    run._r.append(fldChar1)
    run._r.append(instrText)
    run._r.append(fldChar2)
    run._r.append(fldChar3)


def build_citc_docx(project_name: str, sheets_data: list[dict], output_path: str | Path) -> Path:
    """Generate a DOCX file containing functional CITC sheets."""
    doc = Document()
    
    for idx, data in enumerate(sheets_data):
        if idx > 0:
            section = doc.add_section(WD_SECTION.NEW_PAGE)
        else:
            section = doc.sections[0]
            
        tag = data["tag"]
        doc.add_heading(f"{tag} — CITC Sheet", level=1)
        
        # Header table
        hdr_table = doc.add_table(rows=0, cols=2)
        _set_table_borders(hdr_table)
        hdr_info = data.get("header_info", {})
        for k, v in hdr_info.items():
            row = hdr_table.add_row()
            row.cells[0].text = k.capitalize()
            row.cells[1].text = str(v)
            row.cells[0].paragraphs[0].runs[0].font.bold = True
            
        # Signature line row
        sig_row1 = hdr_table.add_row()
        sig_row1.cells[0].text = "Contract No / Date"
        sig_row1.cells[1].text = ""
        sig_row1.cells[0].paragraphs[0].runs[0].font.bold = True
        
        sig_row2 = hdr_table.add_row()
        sig_row2.cells[0].text = "Commissioning Co / Witness"
        sig_row2.cells[1].text = ""
        sig_row2.cells[0].paragraphs[0].runs[0].font.bold = True

        doc.add_paragraph()
        
        # Checklist table
        chk_table = doc.add_table(rows=1, cols=7)
        _set_table_borders(chk_table)
        hdr_cells = chk_table.rows[0].cells
        for i, text in enumerate(["#", "Checkpoint", "Category", "Design Value", "Measured Value", "Result", "Sign-off"]):
            hdr_cells[i].text = text
            hdr_cells[i].paragraphs[0].runs[0].font.bold = True
            
        for i, item in enumerate(data.get("items", [])):
            row = chk_table.add_row()
            row.cells[0].text = str(i + 1)
            row.cells[1].text = item.get("label", "")
            row.cells[2].text = item.get("category", "")
            
            chk_type = item.get("checkpoint_type", "pass_fail")
            if chk_type == "comment_only":
                row.cells[3].merge(row.cells[4])
                row.cells[3].text = "Document reference / comments:"
                row.cells[3].paragraphs[0].runs[0].font.italic = True
            else:
                if item.get("label") in data.get("gap_labels", []):
                    _set_cell_background(row.cells[3], "FFC000")
                    row.cells[3].text = "⚠ Check schedule"
                else:
                    row.cells[3].text = item.get("expected_value", "")
            
        # Footer
        footer = section.footer
        footer.is_linked_to_previous = False
        p = footer.paragraphs[0]
        p.text = f"{project_name}  ·  CITC  ·  {tag}  ·  Page "
        _add_page_number(p.add_run())
        p.add_run(" of ")
        _add_num_pages(p.add_run())
        p.add_run("  ·  Draft — not for sign-off")
        
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_p))
    return out_p


def build_itp_docx(itp_data: dict, output_path: str | Path) -> Path:
    """Generate a DOCX file containing installation test plans."""
    doc = Document()
    
    # Cover page
    doc.add_heading(itp_data.get("project_name", "Project"), level=0)
    doc.add_heading("Installation Test Plan (ITP)", level=1)
    doc.add_paragraph(f"Generated at: {itp_data.get('generated_at', '')}")
    
    doc.add_heading("Legend", level=2)
    legend_p = doc.add_paragraph()
    legend_p.add_run("H = Hold Point").bold = True
    legend_p.add_run(" (Work cannot proceed without sign-off)\n")
    legend_p.add_run("W = Witness Point").bold = True
    legend_p.add_run(" (Client/Engineer notified to witness)\n")
    legend_p.add_run("R = Review").bold = True
    legend_p.add_run(" (Review of documentation/certificates)\n")
    legend_p.add_run("C = Contractor Sign-off").bold = True
    legend_p.add_run(" (Routine checks by contractor)")
    
    doc.add_page_break()
    
    # Summary table
    doc.add_heading("Summary", level=2)
    sum_table = doc.add_table(rows=1, cols=5)
    _set_table_borders(sum_table)
    for i, text in enumerate(["Tag", "Equipment Type", "Template", "Hold Points", "Witness Points"]):
        sum_table.rows[0].cells[i].text = text
        sum_table.rows[0].cells[i].paragraphs[0].runs[0].font.bold = True
        
    for tag_data in itp_data.get("tags", []):
        row = sum_table.add_row()
        row.cells[0].text = tag_data.get("tag", "")
        # Get counts
        h_cnt = sum(1 for x in tag_data.get("items", []) if x.get("hold_point") == "H")
        w_cnt = sum(1 for x in tag_data.get("items", []) if x.get("hold_point") == "W")
        row.cells[1].text = tag_data.get("equipment_type", "")
        row.cells[2].text = tag_data.get("template_name", "")
        row.cells[3].text = str(h_cnt)
        row.cells[4].text = str(w_cnt)
        
    # Per-tag sections
    for tag_data in itp_data.get("tags", []):
        doc.add_section(WD_SECTION.NEW_PAGE)
        tag = tag_data.get("tag", "")
        doc.add_heading(f"{tag} — ITP", level=1)
        
        table = doc.add_table(rows=1, cols=9)
        _set_table_borders(table)
        for i, text in enumerate(["#", "Activity / Checkpoint", "Category", "Hold Point", "Contractor ✓", "Subcon ✓", "Engineer ✓", "Client ✓", "Date"]):
            table.rows[0].cells[i].text = text
            table.rows[0].cells[i].paragraphs[0].runs[0].font.bold = True
            
        for i, item in enumerate(tag_data.get("items", [])):
            row = table.add_row()
            row.cells[0].text = str(i + 1)
            row.cells[1].text = item.get("label", "")
            row.cells[2].text = item.get("category", "")
            hp = item.get("hold_point", "C")
            row.cells[3].text = hp
            
            if hp == "H":
                _set_cell_background(row.cells[3], "FFD7D7")
            elif hp == "W":
                _set_cell_background(row.cells[3], "FFFBCC")
            elif hp == "R":
                _set_cell_background(row.cells[3], "D7E8FF")
                
    out_p = Path(output_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_p))
    return out_p
