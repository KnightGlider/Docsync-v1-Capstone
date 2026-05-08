"""
Trial Project demo seed — Phase 2 of capstone sprint.

Run from the project root:
    python seed_trial_project.py

What this creates
-----------------
1. "Trial Project" project record
2. Realistic HVAC equipment schedule (AHUs, FCUs, VAVs, EFs, pumps)
3. Tag sources (drawing / schedule / schematic CSVs) + reconciliation run
4. Action register items linked to the project
5. Two open defects
6. Procurement plan items
7. data/demo/trial/ folder structure ready for your real files

What you do AFTER running this script
--------------------------------------
* Drop your real PDFs / DOCX / XLSX into  data/demo/trial/docs/
* Open the app  →  Document Register  →  Upload Document
  Use "Browse" source and point to those files.
* Run an AI analysis on each uploaded document from the Register page.
* The rest of the demo data (equipment, actions, defects, procurement) is
  already in the database — navigate to each page and it will be there.
"""

from __future__ import annotations

import csv
import io
import sys
from datetime import date, timedelta
from pathlib import Path

# ── make imports work from the project root ------------------------------────
sys.path.insert(0, str(Path(__file__).parent))

# Ensure UTF-8 output on Windows consoles
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

from src import config  # noqa: E402 – side-effect: loads settings
from src.domain.models import (  # noqa: E402
    ActionCreate,
    DefectCreate,
    DefectPatch,
    ProcurementItem,
    ProcurementPlanRequest,
    ProjectCreate,
    TagApproveRequest,
    TagReconcileRequest,
    TagSourcePaths,
)
from src.domain.enums import DefectSeverity, DefectStatus  # noqa: E402
from src.infrastructure.equipment_io import read_equipment_csv  # noqa: E402
from src.persistence.db import get_conn  # noqa: E402
from src.persistence.repositories import projects_get_by_name  # noqa: E402
from src.services import (  # noqa: E402
    action_service,
    defect_service,
    equipment_service,
    procurement_service,
    project_service,
    tag_service,
)

# ── constants ------------------------------------------------------------─────
PROJECT_NAME = "Trial Project"
ACTOR = "local_user"
TODAY = date.today()


# ── helpers ------------------------------------------------------------──────
def _project_exists() -> str | None:
    """Return project_id if Trial Project already in DB, else None."""
    with get_conn() as conn:
        row = projects_get_by_name(conn, PROJECT_NAME)
    return row["project_id"] if row else None


def _make_csv_bytes(headers: list[str], rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    return buf.getvalue().encode()


def _write_csv(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(headers)
        w.writerows(rows)


def _step(msg: str) -> None:
    print(f"  ✓  {msg}")


# ── step 1: project --------------------------------------------------────────
def seed_project() -> str:
    pid = _project_exists()
    if pid:
        print(f"[1] Project '{PROJECT_NAME}' already exists → {pid}")
        return pid

    data_base = Path(config.settings.data_dir) / "projects" / "trial"
    data_base.mkdir(parents=True, exist_ok=True)

    result = project_service.create_project(
        ProjectCreate(
            name=PROJECT_NAME,
            description=(
                "HVAC mechanical services upgrade — Level 1 to 3, commercial office building. "
                "Includes AHU replacement, VAV system upgrade, BMS integration, and "
                "commissioning of all new mechanical services."
            ),
            base_path=str(data_base),
        ),
        actor=ACTOR,
    )
    _step(f"Created project '{PROJECT_NAME}' → {result.project_id}")
    return result.project_id


# ── step 2: equipment schedule ----------------------------------------───────
EQUIPMENT_ROWS = [
    # tag, duty_description, manufacturer, model, capacity_kw, location
    ["AHU-L03-01", "Air Handling Unit - Level 3 Plant Room (North)", "Daikin",    "AHU-N5000",  "45.0",  "L3 Plant Room North"],
    ["AHU-L03-02", "Air Handling Unit - Level 3 Plant Room (South)", "Daikin",    "AHU-S5000",  "38.5",  "L3 Plant Room South"],
    ["FCU-L01-01", "Fan Coil Unit - Level 1 Open Office Zone A",     "Fantech",   "FC-EC-1200", "3.2",   "L1 Ceiling void - grid ref A3"],
    ["FCU-L01-02", "Fan Coil Unit - Level 1 Open Office Zone B",     "Fantech",   "FC-EC-1200", "3.2",   "L1 Ceiling void - grid ref B3"],
    ["FCU-L01-03", "Fan Coil Unit - Level 1 Boardroom",              "Fantech",   "FC-EC-800",  "2.4",   "L1 Ceiling void - grid ref C1"],
    ["FCU-L02-01", "Fan Coil Unit - Level 2 Open Office Zone A",     "Fantech",   "FC-EC-1200", "3.2",   "L2 Ceiling void - grid ref A3"],
    ["FCU-L02-02", "Fan Coil Unit - Level 2 Open Office Zone B",     "Fantech",   "FC-EC-1200", "3.2",   "L2 Ceiling void - grid ref B3"],
    ["FCU-L02-03", "Fan Coil Unit - Level 2 Meeting Room 1",         "Fantech",   "FC-EC-600",  "1.8",   "L2 Ceiling void - grid ref D2"],
    ["FCU-L02-04", "Fan Coil Unit - Level 2 Meeting Room 2",         "Fantech",   "FC-EC-600",  "1.8",   "L2 Ceiling void - grid ref D4"],
    ["VAV-L02-01", "VAV Box - Level 2 Zone 1 (North)",               "Trox",      "TVZ-200",    "0",     "L2 Ceiling - grid ref A1-A4"],
    ["VAV-L02-02", "VAV Box - Level 2 Zone 2 (Central)",             "Trox",      "TVZ-200",    "0",     "L2 Ceiling - grid ref B2-B5"],
    ["VAV-L02-03", "VAV Box - Level 2 Zone 3 (South)",               "Trox",      "TVZ-200",    "0",     "L2 Ceiling - grid ref C3-C6"],
    ["VAV-L03-01", "VAV Box - Level 3 Zone 1",                       "Trox",      "TVZ-250",    "0",     "L3 Ceiling - grid ref A1-A3"],
    ["VAV-L03-02", "VAV Box - Level 3 Zone 2",                       "Trox",      "TVZ-250",    "0",     "L3 Ceiling - grid ref B1-B3"],
    ["EF-L03-01",  "Exhaust Fan - Level 3 Toilets (North core)",      "Fantech",   "KV-250",     "0.75",  "L3 Roof"],
    ["EF-L03-02",  "Exhaust Fan - Level 3 Kitchen/Amenities",         "Fantech",   "KV-315",     "1.1",   "L3 Roof"],
    ["CWP-B1-01",  "Chilled Water Pump - Primary (duty)",             "Grundfos",  "CM10-4",     "7.5",   "B1 Plant Room"],
    ["CWP-B1-02",  "Chilled Water Pump - Standby",                    "Grundfos",  "CM10-4",     "7.5",   "B1 Plant Room"],
    ["CT-RF-01",   "Cooling Tower",                                   "BAC",       "VXT-150",    "150",   "Roof"],
]

EQUIPMENT_HEADERS = [
    "tag", "duty_description", "manufacturer", "model",
    "capacity_kw", "location",
]


def seed_equipment(project_id: str) -> None:
    existing = equipment_service.list_equipment(project_id)
    if existing:
        print(f"[2] Equipment schedule already has {len(existing)} rows -> skipping")
        return

    equip_csv_path = Path("data") / "demo" / "trial" / "equipment_schedule.csv"
    _write_csv(equip_csv_path, EQUIPMENT_HEADERS, EQUIPMENT_ROWS)

    items, _info = read_equipment_csv(equip_csv_path)
    rows_touched = equipment_service.import_schedule(
        project_id=project_id,
        items=items,
        actor=ACTOR,
    )
    _step(f"Imported {rows_touched} equipment items from CSV")


# ── step 3: tag sources + reconciliation ------------------------------───────
# Three CSV sources: drawing register, equipment schedule, schematic/BMS
TAG_DRAWING = [
    ["AHU-L03-01"], ["AHU-L03-02"], ["FCU-L01-01"], ["FCU-L01-02"], ["FCU-L01-03"],
    ["FCU-L02-01"], ["FCU-L02-02"], ["FCU-L02-03"], ["FCU-L02-04"],
    ["VAV-L02-01"], ["VAV-L02-02"], ["VAV-L02-03"], ["VAV-L03-01"], ["VAV-L03-02"],
    ["EF-L03-01"], ["EF-L03-02"], ["CWP-B1-01"], ["CWP-B1-02"], ["CT-RF-01"],
]

# Schedule source — note slight tag variations (missing dash, extra suffix) to demo reconciliation
TAG_SCHEDULE = [
    ["AHU L03-01"], ["AHU L03-02"], ["FCU-L01-01"], ["FCU-L01-02"], ["FCU-L01-03"],
    ["FCU-L02-01"], ["FCU-L02-02"], ["FCU-L02-03"], ["FCU-L02-04"],
    ["VAV-L02-01"], ["VAV-L02-02"], ["VAV-L02-03"], ["VAV-L03-01"], ["VAV-L03-02"],
    ["EF-L03-01"], ["EF-L03-02"], ["CWP-B101"],    ["CWP-B102"],    ["CT-RF-01"],
]

# Schematic/BMS source — some tags missing, one extra (decommissioned unit)
TAG_SCHEMATIC = [
    ["AHU-L03-01"], ["AHU-L03-02"], ["FCU-L01-01"], ["FCU-L01-02"],
    ["FCU-L02-01"], ["FCU-L02-02"], ["FCU-L02-03"],
    ["VAV-L02-01"], ["VAV-L02-02"], ["VAV-L03-01"],
    ["EF-L03-01"], ["EF-L03-02"], ["CWP-B1-01"], ["CWP-B1-02"], ["CT-RF-01"],
    ["AHU-L01-01"],  # decommissioned — creates intentional mismatch to demo gap detection
]


def seed_tags(project_id: str) -> None:
    from src.persistence.repositories import tag_runs_for_project, tag_mappings_for_run
    from src.services import audit_service as _audit_svc

    with get_conn() as conn:
        runs = tag_runs_for_project(conn, project_id)

    tag_dir = Path("data") / "demo" / "trial" / "tags"
    src_a = tag_dir / "drawing.csv"
    src_b = tag_dir / "schedule.csv"
    src_c = tag_dir / "schematic.csv"

    if not runs:
        # First run — write CSVs, import, and reconcile
        _write_csv(src_a, ["tag"], TAG_DRAWING)
        _write_csv(src_b, ["tag"], TAG_SCHEDULE)
        _write_csv(src_c, ["tag"], TAG_SCHEMATIC)

        tag_service.import_tag_sources(
            project_id=project_id,
            paths=TagSourcePaths(
                source_a_path=str(src_a),
                source_b_path=str(src_b),
                source_c_path=str(src_c),
            ),
            actor=ACTOR,
        )

        rec = tag_service.reconcile(
            project_id=project_id,
            req=TagReconcileRequest(
                source_a_path=str(src_a),
                source_b_path=str(src_b),
                source_c_path=str(src_c),
                similarity_threshold=0.88,
            ),
            actor=ACTOR,
        )
        run_id = rec.run_id
        summary_line = (
            f"Tags: {rec.summary['source_a_count']} drawing / "
            f"{rec.summary['source_b_count']} schedule / "
            f"{rec.summary['source_c_count']} schematic — "
            f"{rec.summary['suggested_mapping_count']} mappings, "
            f"{rec.summary['missing_count']} missing"
        )
    else:
        # Reconcile run already exists — use the most recent one
        run_id = runs[0]["tag_run_id"]
        print(f"[3] Tag runs already exist ({len(runs)}) -> using run {run_id[:12]}...")
        summary_line = f"Tags: using existing run {run_id[:12]}..."

    # Check whether approve has already been done (separate idempotency guard)
    approve_events = _audit_svc.list_events(
        project_id=project_id, event_types=["tag_approve"], limit=5
    )
    if approve_events:
        print(f"[3] Tag approve already done ({len(approve_events)} events) -> skipping approve")
        _step(summary_line + ", approve already applied")
        return

    # Approve high-confidence mappings from the run
    with get_conn() as conn:
        mappings = tag_mappings_for_run(conn, run_id)

    high_conf = [
        m["mapping_id"] for m in mappings if (m.get("confidence") or 0) >= 0.88
    ]
    if high_conf:
        tag_service.approve(
            project_id=project_id,
            run_id=run_id,
            req=TagApproveRequest(approved_mapping_ids=high_conf, actor=ACTOR),
            actor=ACTOR,
        )
        _step(summary_line + f", {len(high_conf)} approved")
    else:
        _step(summary_line + ", no high-confidence mappings to approve")


# ── step 4: action register --------------------------------------------------
ACTION_ITEMS = [
    dict(
        title="Confirm AHU-L03-01 design airflow rating with manufacturer",
        description=(
            "Equipment schedule Rev B shows airflow as 2.5 m³/s but duct sizing "
            "drawing DA-L03-001 Rev A sizes for 3.0 m³/s. Confirm correct design "
            "parameter with Daikin before fabrication commences."
        ),
        priority="High",
        status="Open",
        due_date=TODAY + timedelta(days=7),
        assignee="Mechanical Engineer",
        notes="Identified from equipment schedule / drawing mismatch",
    ),
    dict(
        title="Obtain BMS points schedule for AHU integration",
        description=(
            "BMS subcontractor has not yet provided the points schedule for AHU-L03-01 "
            "and AHU-L03-02. Required before control wiring design can be finalised. "
            "Follow up with BMS contractor."
        ),
        priority="High",
        status="Open",
        due_date=TODAY + timedelta(days=10),
        assignee="Services Coordinator",
        notes="Identified from BMS scope gap in specification",
    ),
    dict(
        title="Clarify smoke damper control interface — AHU-L03-02",
        description=(
            "Specification Section 15900 requires smoke damper control to integrate "
            "with the EWIS panel, but the M&E services drawing does not show the "
            "wiring interface. Raise RFI or obtain clarification from the ESD consultant."
        ),
        priority="Critical",
        status="Open",
        due_date=TODAY + timedelta(days=5),
        assignee="Document Controller",
        notes="Identified from spec vs drawing review",
    ),
    dict(
        title="Update commissioning checklist — Level 3 mechanical plant room",
        description=(
            "Current commissioning checklist does not reflect the addition of VAV-L03-01 "
            "and VAV-L03-02. Update checklist and reissue to commissioning agent before "
            "pre-commissioning inspection."
        ),
        priority="Medium",
        status="Open",
        due_date=TODAY + timedelta(days=14),
        assignee="Commissioning Engineer",
        notes="Identified from commissioning checklist review",
    ),
    dict(
        title="Verify electrical load for CT-RF-01 cooling tower",
        description=(
            "Cooling tower CT-RF-01 was added to the project after the electrical "
            "load schedule was issued. Confirm the electrical consultant has included "
            "the 150 kW load in the MCC schedule and updated the supply cable sizing."
        ),
        priority="Medium",
        status="Open",
        due_date=TODAY + timedelta(days=12),
        assignee="Electrical Coordinator",
        notes="Identified from interdisciplinary scope review",
    ),
    dict(
        title="Review insulation specification for L3 supply ductwork",
        description=(
            "Site inspection on Level 3 found insulation missing on supply duct between "
            "AHU-L03-01 discharge and VAV boxes VAV-L03-01 and VAV-L03-02. Confirm "
            "correct insulation thickness and arrange re-installation before ceiling close-out."
        ),
        priority="High",
        status="Open",
        due_date=TODAY + timedelta(days=3),
        assignee="Site Engineer",
        notes="Identified from site defect inspection",
    ),
]


def seed_actions(project_id: str) -> None:
    existing = action_service.list(project_id)
    if existing:
        print(f"[4] Actions already exist ({len(existing)}) → skipping")
        return

    for item in ACTION_ITEMS:
        action_service.create(
            project_id=project_id,
            req=ActionCreate(
                title=item["title"],
                description=item["description"],
                priority=item["priority"],
                status=item["status"],
                due_date=item["due_date"],
                assignee=item.get("assignee"),
                notes=item.get("notes"),
            ),
            actor=ACTOR,
        )

    _step(f"Created {len(ACTION_ITEMS)} action items")


# ── step 5: defects --------------------------------------------------────────
DEFECTS = [
    dict(
        description=(
            "Duct insulation incomplete — Level 3 supply duct (AHU-L03-01 discharge). "
            "Supply duct insulation is missing on the section between AHU-L03-01 discharge "
            "and VAV boxes VAV-L03-01 / VAV-L03-02 (approximately 8 m of 600×400 duct). "
            "Risk of condensation and energy loss. Must be rectified before ceiling close-out."
        ),
        severity="High",
        location="Level 3 — Plant room discharge, between grid refs B2 and C3",
        equipment_tag="AHU-L03-01",
    ),
    dict(
        description=(
            "AHU-L03-02 maintenance access panel missing hardware. "
            "The access panel on the return air side of AHU-L03-02 is installed without "
            "the specified quick-release fasteners. Panel is held with temporary screws. "
            "Manufacturer to supply correct hardware and arrange installation."
        ),
        severity="Medium",
        location="Level 3 — Plant room south, AHU-L03-02 return air section",
        equipment_tag="AHU-L03-02",
    ),
]


def seed_defects(project_id: str) -> None:
    existing = defect_service.list(project_id)
    if existing:
        print(f"[5] Defects already exist ({len(existing)}) → skipping")
        return

    for d in DEFECTS:
        defect_service.create(
            project_id=project_id,
            req=DefectCreate(
                description=d["description"],
                severity=d["severity"],
                location=d.get("location"),
                equipment_tag=d.get("equipment_tag"),
                raised_date=TODAY,
            ),
            actor=ACTOR,
        )

    _step(f"Created {len(DEFECTS)} defects")


# ── step 6: procurement plan --------------------------------------------------
PROCUREMENT_ITEMS = [
    ProcurementItem(
        item_name="AHU-L03-01 & AHU-L03-02 — supply and installation (Daikin)",
        lead_days=84,
        buffer_days=10,
        need_date=TODAY + timedelta(days=120),
        total_cost=185000.0,
        deposit_pct=30.0,
        delivery_pct=60.0,
    ),
    ProcurementItem(
        item_name="VAV boxes — supply and installation (Trox TVZ series)",
        lead_days=42,
        buffer_days=7,
        need_date=TODAY + timedelta(days=90),
        total_cost=48000.0,
        deposit_pct=25.0,
        delivery_pct=65.0,
    ),
    ProcurementItem(
        item_name="BMS integration works — programming and commissioning",
        lead_days=28,
        buffer_days=14,
        need_date=TODAY + timedelta(days=110),
        total_cost=62000.0,
        deposit_pct=20.0,
        delivery_pct=70.0,
    ),
    ProcurementItem(
        item_name="Ductwork fabrication and installation — Levels 1–3",
        lead_days=21,
        buffer_days=5,
        need_date=TODAY + timedelta(days=60),
        total_cost=95000.0,
        deposit_pct=25.0,
        delivery_pct=65.0,
    ),
    ProcurementItem(
        item_name="Thermal insulation — ductwork and pipework",
        lead_days=14,
        buffer_days=5,
        need_date=TODAY + timedelta(days=75),
        total_cost=28000.0,
        deposit_pct=20.0,
        delivery_pct=70.0,
    ),
]


def seed_procurement(project_id: str) -> None:
    from src.services import audit_service as _audit
    events = _audit.list_events(
        project_id=project_id, limit=5, event_types=["procurement_plan"]
    )
    if events:
        print("[6] Procurement plan already seeded → skipping")
        return

    procurement_service.plan(
        project_id=project_id,
        req=ProcurementPlanRequest(items=PROCUREMENT_ITEMS),
        actor=ACTOR,
    )
    _step(f"Created procurement plan with {len(PROCUREMENT_ITEMS)} items")


# ── step 7: demo docs folder ----------------------------------------─────────
def ensure_docs_folder() -> Path:
    docs_dir = Path("data") / "demo" / "trial" / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)
    return docs_dir


# ── main ------------------------------------------------------------─────────
def main() -> None:
    print("\n======================================================")
    print("  DocSync Scheduler - Trial Project seed")
    print("======================================================\n")

    project_id = seed_project()
    seed_equipment(project_id)
    seed_tags(project_id)
    seed_actions(project_id)
    seed_defects(project_id)
    seed_procurement(project_id)
    docs_dir = ensure_docs_folder()

    print(f"""
======================================================
  Seed complete!  project_id = {project_id}
======================================================

Next steps
----------
1. Drop your real HVAC files into:
       {docs_dir.resolve()}

   Supported formats: PDF, DOCX, XLSX
   Suggested files to start with:
     • Mechanical equipment schedule (PDF or XLSX)
     • AHU specification or product data sheet (PDF)
     • Services drawing or duct layout (PDF)
     • Any revised document (to demo comparison workflow)

2. Start the app:
       $env:LOCAL_AI_ENABLED = "true"
       $env:LOCAL_AI_MODEL = "gemma4:e4b"
       python -m streamlit run app.py

3. Select "Trial Project" in the sidebar.

4. Go to Document Register → Upload Document.
   Use "Browse" and point to your files in the docs folder above.
   Fill in: Title, Discipline, Status, Revision.

5. After uploading, click "Analyse with AI" on the document
   to run the AI summary + HVAC scope + gap detection workflow.

6. The rest of the demo data is already loaded:
     ✓  {len(EQUIPMENT_ROWS)} equipment items  (Equipment Schedule page)
     ✓  {len(ACTION_ITEMS)} action items      (Action Register page)
     ✓  {len(DEFECTS)} defects             (Defects page)
     ✓  {len(PROCUREMENT_ITEMS)} procurement items  (Procurement Planner page)
     ✓  Tag reconciliation run with intentional mismatches to demo AI
""")


if __name__ == "__main__":
    main()
