from __future__ import annotations

from html import escape
from zipfile import ZipFile

from src.infrastructure import excel_tools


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


def test_xlsx_preview_fallback_reads_first_sheet(tmp_path):
    path = tmp_path / "schedule.xlsx"
    _write_xlsx(
        path,
        ["Tag", "Airflow"],
        [["AHU-01", "300 L/s"], ["FCU-02", "80 L/s"]],
    )

    sheets, selected, df = excel_tools.read_excel_preview(path)

    assert sheets == ["Sheet1"]
    assert selected == "Sheet1"
    assert list(df.columns) == ["Column 1", "Column 2"]
    assert df.iloc[0].to_dict() == {"Column 1": "Tag", "Column 2": "Airflow"}
    assert df.iloc[1].to_dict() == {"Column 1": "AHU-01", "Column 2": "300 L/s"}


def test_excel_text_flattens_rows_for_equipment_index(tmp_path):
    path = tmp_path / "schedule.xlsx"
    _write_xlsx(path, ["Tag", "Airflow"], [["AHU-01", "300 L/s"]])

    text = excel_tools.excel_text(path)

    assert "Column 1\tColumn 2" in text
    assert "Tag\tAirflow" in text
    assert "AHU-01\t300 L/s" in text


def test_xlsx_fallback_handles_sparse_header_row(tmp_path):
    path = tmp_path / "sparse.xlsx"
    _write_xlsx(path, [], [["AHU-01", "300 L/s", "Level 8"]])

    sheets, selected, df = excel_tools.read_excel_preview(path)

    assert sheets == ["Sheet1"]
    assert selected == "Sheet1"
    assert list(df.columns) == ["Column 1", "Column 2", "Column 3"]
    assert df.iloc[0].to_dict() == {
        "Column 1": "AHU-01",
        "Column 2": "300 L/s",
        "Column 3": "Level 8",
    }
