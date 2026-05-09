"""Tests for PDF and Excel tag extraction in tag_io."""

from __future__ import annotations

from html import escape
from zipfile import ZipFile

import pytest


def _write_xlsx(path, headers: list[str], rows: list[list[str]]) -> None:
    def cell_ref(col_idx: int, row_idx: int) -> str:
        name = ""
        col = col_idx + 1
        while col:
            col, rem = divmod(col - 1, 26)
            name = chr(65 + rem) + name
        return f"{name}{row_idx}"

    sheet_rows = []
    for row_idx, row in enumerate([headers, *rows], start=1):
        cells = []
        for col_idx, value in enumerate(row):
            cells.append(
                f'<c r="{cell_ref(col_idx, row_idx)}" t="inlineStr">'
                f"<is><t>{escape(str(value))}</t></is></c>"
            )
        sheet_rows.append(f'<row r="{row_idx}">{"".join(cells)}</row>')

    with ZipFile(path, "w") as zf:
        zf.writestr(
            "[Content_Types].xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" '
                'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                "</Types>"
            ),
        )
        zf.writestr(
            "xl/workbook.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"/>'
                "</sheets></workbook>"
            ),
        )
        zf.writestr(
            "xl/worksheets/sheet1.xml",
            (
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>'
            ),
        )


def test_read_tag_pdf_extracts_hvac_tags(tmp_path):
    """pypdf text extraction feeds the HVAC tag regex."""
    from unittest.mock import MagicMock, patch

    fake_page = MagicMock()
    fake_page.extract_text.return_value = (
        "Drawing: ECJ-ME-01\n"
        "Equipment schedule:\n"
        "AHU-L03-01  Supply air unit level 3\n"
        "FCU-B01-02  Fan coil basement\n"
        "HWP-01      Hot water pump\n"
        "Page 1 of 10\n"
    )
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    pdf = tmp_path / "drawing.pdf"
    pdf.write_bytes(b"%PDF fake")

    with patch("pypdf.PdfReader", return_value=fake_reader):
        from src.infrastructure.tag_io import read_tag_pdf

        tags, info = read_tag_pdf(pdf)

    assert "AHU-L03-01" in tags
    assert "FCU-B01-02" in tags
    assert "HWP-01" in tags
    assert info["source_type"] == "pdf"
    assert info["row_count"] == len(tags)


def test_read_tag_pdf_deduplicates(tmp_path):
    from unittest.mock import MagicMock, patch

    fake_page = MagicMock()
    fake_page.extract_text.return_value = "AHU-L03-01\nAHU-L03-01\nFCU-01-01\n"
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    pdf = tmp_path / "dup.pdf"
    pdf.write_bytes(b"%PDF fake")

    with patch("pypdf.PdfReader", return_value=fake_reader):
        from src.infrastructure.tag_io import read_tag_pdf

        tags, _ = read_tag_pdf(pdf)

    assert tags.count("AHU-L03-01") == 1


def test_read_tag_pdf_missing_file():
    from src.domain.errors import CsvParseError
    from src.infrastructure.tag_io import read_tag_pdf

    with pytest.raises(CsvParseError):
        read_tag_pdf("/nonexistent/file.pdf")


def test_read_tag_excel_named_tag_column(tmp_path):
    xl = tmp_path / "schedule.xlsx"
    _write_xlsx(
        xl,
        ["Tag", "Description"],
        [
            ["AHU-L03-01", "Unit A"],
            ["FCU-B01-02", "Unit B"],
            ["HWP-01", "Pump"],
            ["", "ignore"],
        ],
    )

    from src.infrastructure.tag_io import read_tag_excel

    tags, info = read_tag_excel(xl)

    assert "AHU-L03-01" in tags
    assert "FCU-B01-02" in tags
    assert info["source_type"] == "excel"
    assert info["tag_column_found"] == "Tag"


def test_read_tag_excel_fallback_scan(tmp_path):
    """No recognised header: fallback scans all string columns."""
    xl = tmp_path / "schedule.xlsx"
    _write_xlsx(
        xl,
        ["Description", "Notes"],
        [["AHU-L03-01 supply unit", "see drawing"], ["FCU-01-01 coil", "approved"]],
    )

    from src.infrastructure.tag_io import read_tag_excel

    tags, info = read_tag_excel(xl)

    assert "AHU-L03-01" in tags
    assert "FCU-01-01" in tags
    assert info["tag_column_found"] is None


def test_read_tag_excel_fallback_handles_duplicate_headers(tmp_path):
    """Duplicate headers make df[name] return a DataFrame; parser uses positions."""
    xl = tmp_path / "schedule.xlsx"
    _write_xlsx(
        xl,
        ["Description", "Description"],
        [["AHU-L03-01 supply unit", "FCU-01-01 coil"]],
    )

    from src.infrastructure.tag_io import read_tag_excel

    tags, info = read_tag_excel(xl)

    assert "AHU-L03-01" in tags
    assert "FCU-01-01" in tags
    assert info["tag_column_found"] is None


def test_read_tag_excel_missing_file():
    from src.domain.errors import CsvParseError
    from src.infrastructure.tag_io import read_tag_excel

    with pytest.raises(CsvParseError):
        read_tag_excel("/nonexistent/file.xlsx")


def test_read_tag_source_routes_csv(tmp_path):
    """Router delegates .csv to existing read_tag_csv."""
    csv_file = tmp_path / "tags.csv"
    csv_file.write_text("tag\nAHU-L03-01\nFCU-01-01\n", encoding="utf-8")

    from src.infrastructure.tag_io import read_tag_source

    tags, _ = read_tag_source(csv_file)
    assert "AHU-L03-01" in tags


def test_read_tag_source_unsupported_extension(tmp_path):
    from src.domain.errors import CsvParseError
    from src.infrastructure.tag_io import read_tag_source

    bad = tmp_path / "tags.txt"
    bad.write_text("AHU-L03-01")
    with pytest.raises(CsvParseError, match="Unsupported"):
        read_tag_source(bad)
