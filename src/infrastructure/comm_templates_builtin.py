"""Built-in commissioning / ITP templates for common HVAC equipment.

Each entry is a dict with:
  name            str
  equipment_type  str  (short code — used as the group header in the UI)
  description     str
  items           list of item dicts:
    label           str
    category        str  (pre_commissioning|mechanical|electrical|controls|
                          performance|safety|certificates)
    required        bool
    checkpoint_type str  (pass_fail|measure|comment_only)
    expected_value  str|None
    notes           str|None

Seeded once into `comm_templates` (is_builtin=1, project_id=NULL).
"""

from __future__ import annotations

BUILTIN_TEMPLATES: list[dict] = [
    # ------------------------------------------------------------------ AHU --
    {
        "name": "Air Handling Unit (AHU) — Full Commissioning",
        "equipment_type": "AHU",
        "description": (
            "Comprehensive commissioning checklist for central air handling units "
            "including filter banks, supply/return fans, heating/cooling coils, "
            "economiser, VFD, and BMS controls."
        ),
        "items": [
            # Pre-commissioning
            {"label": "AHU unit is installed level and plumb", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check all four mounting points with a spirit level."},
            {"label": "All access panels / doors close and seal correctly", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flexible connections to supply and return ducts installed", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condensate drain pan clean and drain line clear, trap formed", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Trap depth ≥ negative static pressure (Pa / 10 mm)."},
            {"label": "Fresh air / relief dampers move freely — no binding", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Filter bank installed — correct grade and direction", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check filter efficiency class per spec (e.g., G4, F7, F9)."},
            # Mechanical
            {"label": "Supply fan shaft / impeller free to rotate by hand", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Return / exhaust fan shaft / impeller free to rotate", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Belt tension and alignment checked (belt-drive units)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for direct-drive."},
            {"label": "Bearing grease points lubricated (grease-type bearings)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Heating / cooling coil fins clean and undamaged", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Chilled water coil — isolating valves operate correctly", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Hot water / LPHW coil — isolating valves operate correctly", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            # Electrical
            {"label": "Power supply voltage confirmed at VFD/MCC panel", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "415 V ± 10 % (3-phase)", "notes": None},
            {"label": "Supply fan motor insulation resistance (IR) test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ (500 V DC megger)", "notes": None},
            {"label": "Return fan motor insulation resistance (IR) test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ (500 V DC megger)", "notes": None},
            {"label": "VFD supply fan — parameters programmed per schedule", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Min/max Hz, ramp times, motor protection."},
            {"label": "VFD return fan — parameters programmed per schedule", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Motor protection relay / overloads set per nameplate", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            # Controls
            {"label": "BMS controller / DDC panel powered and communicating", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Supply air temperature sensor calibration verified", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "± 0.5 °C of reference", "notes": None},
            {"label": "Return air temperature sensor calibration verified", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "± 0.5 °C of reference", "notes": None},
            {"label": "Supply duct static pressure sensor calibration verified", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "± 5 Pa of reference", "notes": None},
            {"label": "CO₂ sensor calibration verified (CO₂-based DCV units)", "category": "controls", "required": False, "checkpoint_type": "measure", "expected_value": "± 50 ppm of reference", "notes": None},
            {"label": "Cooling valve actuator — full stroke open/close", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Heating valve actuator — full stroke open/close", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Economiser damper actuator — full stroke open/close", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Freeze-stat (low-limit) setpoint programmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": "Typically 4–6 °C", "notes": None},
            # Performance
            {"label": "Supply air total volume (TAB) measured", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record measured l/s."},
            {"label": "Return air total volume (TAB) measured", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record measured l/s."},
            {"label": "Supply fan running current (FLA) — all phases", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "≤ motor nameplate FLA", "notes": "Record A (L1/L2/L3)."},
            {"label": "Return fan running current (FLA) — all phases", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "≤ motor nameplate FLA", "notes": "Record A (L1/L2/L3)."},
            {"label": "Fan vibration within acceptable limits", "category": "performance", "required": False, "checkpoint_type": "measure", "expected_value": "< 2.5 mm/s RMS (Class B per ISO 10816)", "notes": None},
            {"label": "Supply air temperature at design leaving conditions", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design schedule", "notes": "Record °C actual vs design."},
            # Safety
            {"label": "Freeze protection — shutdown test performed", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Lower freeze-stat setpoint, confirm AHU trips and alarm generated."},
            {"label": "Smoke detector / FDAS interlocks tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "AHU shuts down on smoke detector activation."},
            {"label": "Fire dampers in supply / return verified to close on signal", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "E-stop push button tested — unit stops", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            # Certificates
            {"label": "TAB report attached (supply + return flows)", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": "Upload via Attach Documents section."},
            {"label": "Electrical test certificate (IR tests, wiring check)", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "VFD commissioning report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "BMS point-to-point schedule signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------------ FCU --
    {
        "name": "Fan Coil Unit (FCU) — Commissioning",
        "equipment_type": "FCU",
        "description": (
            "Commissioning checklist for terminal fan coil units (ceiling-mounted, "
            "concealed ducted, or console types) covering mechanical, electrical, "
            "controls, and TAB."
        ),
        "items": [
            {"label": "FCU installed at correct location and height per drawings", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flexible connections to supply and return air grilles", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condensate drain connected and pitched to tray / drain", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum fall 1:50 to drain outlet."},
            {"label": "Filter installed — correct grade per spec", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CHW / HW pipework connections correct (supply / return)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "2-pipe or 4-pipe configuration confirmed per schedule", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Coil air-purge / de-aeration completed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Control valve(s) — open/close stroke tested manually", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Motor IR test (500 V DC)", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ", "notes": None},
            {"label": "Running current — all speed taps", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≤ nameplate FLA", "notes": "Record Low / Med / High A."},
            {"label": "Fan motor rotational direction verified", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Thermostat / room controller wired and powered", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS point tested — on/off, setpoint, mode", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Supply air volume measured (design speed)", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s at each speed."},
            {"label": "Supply air temperature — cooling mode", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design schedule", "notes": "Record °C SAT."},
            {"label": "Supply air temperature — heating mode", "category": "performance", "required": False, "checkpoint_type": "measure", "expected_value": "Per design schedule", "notes": "4-pipe / HW coil only."},
            {"label": "TAB report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ----------------------------------------------------------------- FAN --
    {
        "name": "Fan (Supply / Return / Exhaust) — Commissioning",
        "equipment_type": "Fan",
        "description": (
            "General-purpose commissioning checklist for in-line, axial, centrifugal, "
            "and plate fans used for supply, return, exhaust, or carpark ventilation."
        ),
        "items": [
            {"label": "Fan installed level / plumb, anti-vibration mounts fitted", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flexible connections fitted — supply and discharge", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Impeller rotates freely by hand — no rubbing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Belt tension and alignment (belt-drive)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Skip for direct-drive."},
            {"label": "Sheave / pulley alignment within 3 mm", "category": "mechanical", "required": False, "checkpoint_type": "measure", "expected_value": "< 3 mm offset", "notes": None},
            {"label": "Bearings checked — pre-lubricated or greased", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Motor IR test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ (500 V DC)", "notes": None},
            {"label": "Supply voltage confirmed", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "415 V ± 10 % (3-phase)", "notes": None},
            {"label": "Overload relay set per nameplate FLA", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Direction of rotation confirmed (bump test)", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Phase swap if required."},
            {"label": "VFD parameters programmed (where VFD fitted)", "category": "electrical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS / controls point tested (run/stop, speed ref)", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Measured airflow volume", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s."},
            {"label": "Running current at duty speed", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "≤ nameplate FLA", "notes": "Record A (all phases)."},
            {"label": "Vibration level acceptable", "category": "performance", "required": False, "checkpoint_type": "measure", "expected_value": "< 2.5 mm/s RMS", "notes": None},
            {"label": "Smoke / fire interlock tested (life-safety fans)", "category": "safety", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "TAB report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Electrical test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # --------------------------------------------------------------- Chiller --
    {
        "name": "Chiller — Commissioning",
        "equipment_type": "Chiller",
        "description": (
            "Commissioning checklist for water-cooled or air-cooled chillers, "
            "covering refrigerant charge, water-side startup, controls, and "
            "performance verification."
        ),
        "items": [
            {"label": "Chiller installed level, vibration isolators fitted", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Chilled water circuit flushed, cleaned, and chemically treated", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Glycol concentration checked where specified."},
            {"label": "Condenser water circuit flushed (water-cooled)", "category": "pre_commissioning", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for air-cooled."},
            {"label": "Refrigerant charge weight recorded per nameplate", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "Per nameplate / factory charge", "notes": "Record refrigerant type and kg."},
            {"label": "Refrigerant leak test — no leaks detected", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": "0 leak points detected", "notes": "Electronic leak detector or nitrogen pressure test."},
            {"label": "Compressor oil level within sight glass range", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CHW flow rate at chiller confirmed", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 5 %", "notes": "Record l/s."},
            {"label": "CW flow rate at chiller confirmed (water-cooled)", "category": "mechanical", "required": False, "checkpoint_type": "measure", "expected_value": "Per schedule ± 5 %", "notes": "Record l/s."},
            {"label": "Isolation and service valves operate correctly", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply voltage confirmed", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "415 V ± 10 %", "notes": None},
            {"label": "Compressor motor IR test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ (500 V DC)", "notes": None},
            {"label": "Chiller control panel powered, no fault codes", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS / BACnet / Modbus integration confirmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Chilled water supply setpoint programmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per design (e.g., 6 °C)", "notes": None},
            {"label": "High pressure safety cutout setpoint confirmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer spec", "notes": None},
            {"label": "Low pressure safety cutout setpoint confirmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer spec", "notes": None},
            {"label": "Low CHW flow / no-flow protection tested", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Close CHW isolation valve — chiller must trip."},
            {"label": "Measured leaving CHW temperature (LCHWT)", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design schedule (e.g., 6 °C)", "notes": None},
            {"label": "Measured entering CHW temperature (ECHWT)", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design schedule (e.g., 12 °C)", "notes": None},
            {"label": "Compressor running current — all phases", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "≤ nameplate FLA", "notes": "Record A (L1/L2/L3)."},
            {"label": "Chiller capacity / COP within acceptable range", "category": "performance", "required": False, "checkpoint_type": "measure", "expected_value": "Per manufacturer performance data", "notes": None},
            {"label": "Anti-freeze / freeze protection tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Simulate low CHW temperature — chiller shuts down."},
            {"label": "High discharge temperature protection tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "ARC refrigerant licence on site (refrigerant handling)", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Factory commissioning report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Refrigerant charge certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Water treatment / chemical dosing report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------- Heat Exchanger --
    {
        "name": "Heat Exchanger (HEX / LPHW / Plate) — Commissioning",
        "equipment_type": "HEX",
        "description": (
            "Commissioning checklist for plate heat exchangers, run-around coil "
            "heat recovery, or low-pressure hot water heat exchangers."
        ),
        "items": [
            {"label": "HEX installed correctly — supports / hangers fitted", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Primary and secondary circuits correctly connected", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify flow direction arrows match piping."},
            {"label": "Circuits flushed before connection", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Hydraulic pressure test — no leaks at design pressure", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "1.5 × design pressure — hold 1 hr", "notes": "Record test pressure (kPa) and duration."},
            {"label": "Primary flow rate at HEX", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s."},
            {"label": "Secondary flow rate at HEX", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s."},
            {"label": "Isolation and balancing valves operate correctly", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Leaving primary temperature at full load", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design", "notes": "Record °C."},
            {"label": "Leaving secondary temperature at full load", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design", "notes": "Record °C."},
            {"label": "Pressure drop across HEX (primary)", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer data", "notes": "Record kPa."},
            {"label": "Pressure drop across HEX (secondary)", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer data", "notes": "Record kPa."},
            {"label": "Pressure test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # --------------------------------------------------------- Dehumidifier --
    {
        "name": "Dehumidifier (DHU) — Commissioning",
        "equipment_type": "DHU",
        "description": (
            "Commissioning checklist for refrigerant-cycle or desiccant dehumidifiers "
            "used in high-humidity or precision-controlled environments."
        ),
        "items": [
            {"label": "DHU installed and free-standing / wall-mounted correctly", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condensate drain connected and sloped to waste", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Air inlet / outlet clear of obstructions", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Filter installed — correct grade", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Refrigerant leak test — no leaks", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Evaporator coil and fins undamaged", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Motor IR test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ", "notes": None},
            {"label": "Running current at full load", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≤ nameplate FLA", "notes": None},
            {"label": "Humidistat / controller setpoint programmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per design RH setpoint", "notes": "Record % RH."},
            {"label": "BMS integration — run status and humidity point confirmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Measured moisture removal rate", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule litres/hr", "notes": None},
            {"label": "Leaving RH confirmed at setpoint", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design", "notes": "Record % RH."},
            {"label": "Overflow / high-water cutout tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
        ],
    },
    # ----------------------------------------------------------- Humidifier --
    {
        "name": "Humidifier (Steam / HUM) — Commissioning",
        "equipment_type": "HUM",
        "description": (
            "Commissioning checklist for steam or evaporative humidifiers installed "
            "within AHU ducts or as standalone units."
        ),
        "items": [
            {"label": "Humidifier element / steam manifold installed correctly in duct", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Absorption distance per manufacturer spec."},
            {"label": "Drain / blowdown line connected and sloped to waste", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Water supply connected — correct pressure range", "category": "pre_commissioning", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer spec (kPa)", "notes": None},
            {"label": "Water quality (conductivity) within acceptable range", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "< 1250 μS/cm (typical)", "notes": "Hard water may require softener."},
            {"label": "Steam cylinder / electrodes clean and free of scale", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply voltage confirmed", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "Per nameplate", "notes": None},
            {"label": "Electrode current draw within range", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer data", "notes": None},
            {"label": "Humidistat / dew-point controller setpoint programmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per design % RH", "notes": None},
            {"label": "BMS integration — on/off, demand signal, fault status", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "High-limit humidity cutout setpoint set and tested", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Prevents condensation downstream."},
            {"label": "Measured output at full demand", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule kg/hr", "notes": None},
            {"label": "Supply RH confirmed at design setpoint", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design % RH", "notes": None},
            {"label": "Overflow / high-water protection tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
        ],
    },
    # ----------------------------------------------------------- Evaporator --
    {
        "name": "Evaporator (DX / Split) — Commissioning",
        "equipment_type": "Evaporator",
        "description": (
            "Commissioning checklist for DX evaporator coils in split-system "
            "air conditioners, VRF indoor units, or standalone DX coil sections."
        ),
        "items": [
            {"label": "Indoor unit installed at correct location and level", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Refrigerant line-set installed and insulated (no kinks)", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condensate drain connected and primed", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "System evacuated to ≤ 200 microns before charging", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "≤ 200 microns (hold 30 min)", "notes": "Record micron gauge reading and time."},
            {"label": "Refrigerant charge per manufacturer spec (R32/R410A/etc.)", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "Per nameplate kg", "notes": "Record refrigerant type, pre-charge, and added kg."},
            {"label": "Refrigerant leak test — no leaks", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Coil fins undamaged and clean", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Indoor unit motor IR test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ", "notes": None},
            {"label": "Control wiring to outdoor unit verified per wiring diagram", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Thermostat / remote controller programmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS integration point tested (where applicable)", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Suction pressure / superheat at full cooling load", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer data", "notes": "Record kPa and °C SH."},
            {"label": "Discharge pressure at full load", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer data", "notes": "Record kPa."},
            {"label": "Supply air temperature — cooling mode (design conditions)", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule", "notes": "Record °C."},
            {"label": "Airflow volume at indoor unit", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s."},
            {"label": "ARC licence on site — refrigerant handling", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "ARC refrigerant charge certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ----------------------------------------------------------------- VAV --
    {
        "name": "VAV Box — Commissioning",
        "equipment_type": "VAV",
        "description": (
            "Commissioning checklist for single-duct or dual-duct variable air "
            "volume (VAV) terminal boxes with or without reheat coils."
        ),
        "items": [
            {"label": "VAV box installed level and plumb", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flexible duct connections — supply to box and from box to diffuser(s)", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Reheat coil (HW or electric) pipework / wiring connected", "category": "pre_commissioning", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for cooling-only VAV."},
            {"label": "Inlet pressure sensor connection — pitot / flow-station", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Damper blade rotates freely — full stroke open/closed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "VAV controller powered and communicating with BMS (BACnet/LonWorks)", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Maximum airflow setpoint programmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule l/s", "notes": None},
            {"label": "Minimum airflow setpoint (and cooling-only minimum) programmed", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule l/s (≥ ventilation minimum)", "notes": None},
            {"label": "Room temperature sensor calibration verified", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "± 0.5 °C of reference", "notes": None},
            {"label": "Actuator — modulates from closed to open on BMS command", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Measured supply airflow at maximum setpoint", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s."},
            {"label": "Measured supply airflow at minimum setpoint", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 10 %", "notes": "Record l/s."},
            {"label": "Reheat coil — measured supply air temperature at full heat", "category": "performance", "required": False, "checkpoint_type": "measure", "expected_value": "Per design", "notes": "Record °C."},
            {"label": "TAB report attached (max/min airflows)", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "BMS point-to-point sign-off attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # -------------------------------------------------------- Cooling Tower --
    {
        "name": "Cooling Tower — Commissioning",
        "equipment_type": "CoolingTower",
        "description": (
            "Commissioning checklist for open or closed-circuit cooling towers "
            "serving water-cooled chiller plant."
        ),
        "items": [
            {"label": "Tower basin / sump clean — no debris or biological growth", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Fill media clean and undamaged", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Drift eliminators installed correctly", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Blowdown / bleed valve and make-up float valve operate", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CW pipework connections correct (in / out)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Fan blade pitch correct — no rubbing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Fan motor IR test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ (500 V DC)", "notes": None},
            {"label": "Motor running current at duty", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≤ nameplate FLA", "notes": "Record A."},
            {"label": "Fan direction of rotation — draw-through or blow-through", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS integration — run, speed, water temp points confirmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CW supply setpoint programmed (approach temperature)", "category": "controls", "required": True, "checkpoint_type": "measure", "expected_value": "Per design (e.g., 29 °C)", "notes": None},
            {"label": "CW flow rate confirmed at cooling tower", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule ± 5 %", "notes": "Record l/s."},
            {"label": "CW leaving temperature at design wet-bulb conditions", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per design", "notes": "Record °C."},
            {"label": "Legionella risk assessment / water management plan in place", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "AS/NZS 3666 compliance."},
            {"label": "Initial chemical dosing completed — water treatment report", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Water treatment commissioning report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Legionella risk assessment attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ----------------------------------------------------------------- Pump --
    {
        "name": "Pump (CHWS / HWS / CWS) — Commissioning",
        "equipment_type": "Pump",
        "description": (
            "Commissioning checklist for in-line or base-mounted centrifugal pumps "
            "serving chilled water, condenser water, or hot water systems."
        ),
        "items": [
            {"label": "Pump and motor aligned — coupling check complete", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": "Angular + parallel alignment ≤ 0.1 mm", "notes": None},
            {"label": "Anti-vibration mounts / flexible connections fitted", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pipework connected — no strain on pump casing", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "System flushed before pump start-up", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pump rotates freely by hand", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Mechanical seal condition — no visible leaks", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Suction and discharge isolating valves operate correctly", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Strainer basket clean before start-up", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Motor IR test", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "≥ 1 MΩ (500 V DC)", "notes": None},
            {"label": "Direction of rotation (bump test)", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Overload relay set per nameplate FLA", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "VFD parameters programmed (where VFD fitted)", "category": "electrical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Differential pressure setpoint programmed (VFD pumps)", "category": "controls", "required": False, "checkpoint_type": "measure", "expected_value": "Per design kPa", "notes": None},
            {"label": "BMS integration — run status, speed, DP point confirmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Measured flow rate", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per schedule l/s ± 5 %", "notes": None},
            {"label": "Measured head at duty point", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per pump curve", "notes": "Record kPa."},
            {"label": "Motor running current at duty", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "≤ nameplate FLA", "notes": "Record A (all phases)."},
            {"label": "No-flow / dry-run protection tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Close isolating valves — pump trips on flow switch / DP."},
            {"label": "Electrical test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # -------------------------------------------------------------- VRF/VRV --
    {
        "name": "VRF/VRV System — Commissioning",
        "equipment_type": "VRF",
        "description": (
            "Commissioning checklist for variable refrigerant flow (VRF/VRV) "
            "systems covering outdoor unit, indoor units, refrigerant piping, "
            "and centralised controller."
        ),
        "items": [
            {"label": "Outdoor unit installed level on anti-vibration mounts", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Minimum clearances met around outdoor unit (manufacturer spec)", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "All indoor units installed and levelled", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Refrigerant piping insulated — no kinks or traps", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condensate drain fitted — each indoor unit", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pipe length / height difference within manufacturer limits", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": "Per manufacturer selection software", "notes": None},
            {"label": "System evacuated — all circuits (≤ 200 microns, hold 30 min)", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "≤ 200 microns", "notes": None},
            {"label": "Additional refrigerant charge calculated and recorded", "category": "mechanical", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer piping-length formula", "notes": "Record kg added to factory charge."},
            {"label": "Refrigerant leak test — no leaks at joints / flare fittings", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Branch selector boxes / refrigerant distribution units verified", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "H-type or simultaneous heating/cooling systems."},
            {"label": "Power supply voltage confirmed at outdoor unit", "category": "electrical", "required": True, "checkpoint_type": "measure", "expected_value": "Per nameplate", "notes": None},
            {"label": "Inter-unit communication wiring — correct polarity", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Address / unit numbers programmed per layout drawing", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Centralised controller — all indoor units detected", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Individual remote controller per indoor unit programmed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS / Modbus / BACnet gateway confirmed (where applicable)", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Auto-configuration / trial operation run without error codes", "category": "performance", "required": True, "checkpoint_type": "pass_fail", "expected_value": "No fault codes after auto-config", "notes": "Record any codes and actions taken."},
            {"label": "Each indoor unit — cooling mode verified", "category": "performance", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Each indoor unit — heating mode verified (heat-pump systems)", "category": "performance", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Suction pressure / superheat at full cooling", "category": "performance", "required": True, "checkpoint_type": "measure", "expected_value": "Per manufacturer data", "notes": None},
            {"label": "ARC refrigerant licence on site", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Manufacturer commissioning / auto-config report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "ARC refrigerant certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------ General ITP Template --
    {
        "name": "Generic ITP — Inspection and Test Plan",
        "equipment_type": "ITP",
        "description": (
            "A blank Inspection and Test Plan (ITP) template for use when no "
            "equipment-specific template applies. Add custom checkpoint items as needed."
        ),
        "items": [
            {"label": "Pre-installation inspection complete", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Confirm equipment matches delivery docket and specification."},
            {"label": "Installation inspection — civil / structural supports", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Mechanical installation complete", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical installation complete", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Controls / BMS integration complete", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Functional test complete", "category": "performance", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Safety devices tested", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Test certificates / reports attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Defects / punchlist items resolved", "category": "performance", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": "List any outstanding items in comment."},
        ],
    },
    # ============================================================ ITP TEMPLATES ==
    # Installation-level ITPs — binary install checks only (pass_fail / comment_only).
    # No measured values or design values — those belong in the CITC templates above.
    # template_type = "ITP" distinguishes these from CITC templates at the same tag prefix.

    # ------------------------------------------------------------ AHU ITP ------
    {
        "name": "Air Handling Unit (AHU) — Installation ITP",
        "equipment_type": "AHU",
        "template_type": "ITP",
        "description": (
            "Installation Inspection and Test Plan for air handling units. "
            "Covers delivery, structural support, ductwork, pipework, electrical "
            "rough-in, seismic restraint, and pre-commission handover."
        ),
        "items": [
            # Pre-installation
            {"label": "Delivery / receiving inspection — equipment matches delivery docket and specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check model, capacity, tag number. Record any transit damage."},
            {"label": "Equipment stored in dry, covered area — casing, coils, and controls undamaged", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Structural base / concrete inertia pad prepared, level, and certified", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Obtain structural engineer sign-off where specified."},
            {"label": "Seismic restraint anchor points confirmed on structure", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify fixing method matches seismic design drawing."},
            # Mechanical
            {"label": "AHU installed level and plumb on all four mounting points", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Spirit level check. Record any shimming."},
            {"label": "Anti-vibration mounts / inertia base installed — deflection within spec", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed and torqued per design drawing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flexible duct connections to supply and return ducts installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum 150 mm flexible section. No kinks."},
            {"label": "Supply ductwork installed and connected to AHU discharge", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Return / exhaust ductwork installed and connected to AHU return", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Ductwork sealed (tape / mastic) and pressure tested where specified", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Per spec leakage class. Attach test report."},
            {"label": "Condensate drain pan installed — drain line fitted, pitched, and trapped", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum fall 1:50. Trap depth per AHU neg. static."},
            {"label": "Chilled water pipework connected (supply / return) — correct orientation", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check supply vs return labelling matches P&ID."},
            {"label": "Hot water / LPHW pipework connected (where applicable)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Control valve(s) installed in correct flow direction — union connections fitted", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check flow arrow on valve body."},
            {"label": "Strainers installed upstream of all control valves — cleaned before filling", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pipework pressure tested — no leaks at AHU connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record test pressure and duration. Attach certificate."},
            {"label": "Ductwork insulation installed — AHU connections and plenums", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pipework insulation installed — CHW / HW connections to AHU", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Fire dampers in supply / return ducts installed — free operation confirmed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Manual open/close check. Fusible link intact."},
            {"label": "Access panels and maintenance access clear and unobstructed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Min 600 mm clear in front of access panels."},
            # Electrical
            {"label": "Power supply cabling installed — conduit / cable tray route complete", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "Earthing / bonding installed and labelled at AHU casing", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "MCC / VFD panel installed and secured", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            # Controls
            {"label": "BMS / DDC controller panel installed and cabling roughed in", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Power to panel confirmed — no terminations required at ITP stage."},
            {"label": "Sensors (temperature, static pressure, CO₂) mounted in correct locations", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify locations match BMS points list."},
            # Safety
            {"label": "Emergency stop push button installed and accessible", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Safety labels and hazard signage installed per AS/NZS 4600", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag number label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            # Certificates
            {"label": "Structural / civil support inspection certificate received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off by licensed electrician", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pipework pressure test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory test certificate and O&M manuals received on site", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": "Confirm commissioning team notified minimum 48 hrs in advance."},
        ],
    },
    # ------------------------------------------------------------ FCU ITP ------
    {
        "name": "Fan Coil Unit (FCU) — Installation ITP",
        "equipment_type": "FCU",
        "template_type": "ITP",
        "description": (
            "Installation ITP for ceiling-mounted, concealed ducted, or console fan coil units. "
            "Covers delivery, mounting, pipework, ductwork, electrical rough-in, "
            "and pre-commission handover."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, capacity, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any transit damage."},
            {"label": "FCU installed at correct location and height per reflected ceiling plan", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check coordination with ceiling grid and lights."},
            {"label": "FCU installed level — no visible slope to casing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check with spirit level."},
            {"label": "Suspension / hanger rods installed — anti-vibration mounts fitted", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check hanger rod length is equal on all four corners."},
            {"label": "Seismic restraint installed per design drawing (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Supply air flexible duct connected — no kinks, minimum 150 mm", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Return air connection / ceiling return grille installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CHW / HW pipework connected — supply / return in correct orientation", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify labels match P&ID."},
            {"label": "2-pipe or 4-pipe configuration correct per equipment schedule", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Isolation valves and commissioning set installed at FCU connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condensate drain connected and pitched to tray / drain — minimum fall 1:50", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pipework pressure tested — no leaks at FCU connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Attach pressure test certificate."},
            {"label": "Pipework insulation installed at FCU connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply wiring installed — correct circuit per electrical drawings", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "Thermostat / room controller wired and mounted at correct height", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Typically 1 200 mm AFF."},
            {"label": "BMS cabling roughed in (where BMS-controlled FCU)", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pipework pressure test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------ Fan ITP ------
    {
        "name": "Fan (Supply / Return / Exhaust) — Installation ITP",
        "equipment_type": "Fan",
        "template_type": "ITP",
        "description": (
            "Installation ITP for in-line, axial, centrifugal, and plate fans "
            "used for supply, return, exhaust, or carpark ventilation."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, capacity, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any transit damage to casing or impeller."},
            {"label": "Fan installed at correct location per mechanical drawings", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Fan installed level / plumb — anti-vibration mounts fitted", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed per design drawing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flexible connections fitted — supply and discharge sides", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum 150 mm flexible. No kinks."},
            {"label": "Supply / discharge ductwork installed and connected", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Belt-drive guard installed and secured (belt-drive units)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for direct-drive."},
            {"label": "Fire / smoke damper installed at fan discharge (life-safety fans)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check free operation manually."},
            {"label": "Power supply cabling and conduit installed", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "Earthing / bonding installed at fan casing", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "MCC / starter / VFD panel installed and wired (where applicable)", "category": "electrical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS run / stop / speed cabling roughed in", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Emergency stop accessible and labelled", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ---------------------------------------------------------- Chiller ITP ---
    {
        "name": "Chiller — Installation ITP",
        "equipment_type": "Chiller",
        "template_type": "ITP",
        "description": (
            "Installation ITP for water-cooled or air-cooled chillers. "
            "Covers delivery, structural base, pipework, electrical rough-in, "
            "refrigerant containment, and pre-commission handover."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, refrigerant type, capacity, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check factory charge label. Record any transit damage."},
            {"label": "Factory holding charge (nitrogen) intact — pressure gauge reads positive", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "If pressure is zero, notify manufacturer before proceeding."},
            {"label": "Structural concrete base / pad prepared, level, and certified", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Obtain structural engineer sign-off."},
            {"label": "Chiller installed level on vibration isolators", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Spirit level check. Record deflection of spring isolators."},
            {"label": "Seismic restraints installed and torqued per design drawing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Chilled water pipework connected — supply / return correct orientation", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify against P&ID. Check flow arrow."},
            {"label": "Condenser water pipework connected (water-cooled only)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for air-cooled chillers."},
            {"label": "Isolation valves, strainers, and commissioning sets installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flow switches / differential pressure switches installed at chiller", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CHW circuit flushed and cleaned before connection to chiller", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Flush debris to drain — do NOT flush through chiller evaporator."},
            {"label": "Pipework pressure tested — no leaks at chiller connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Hydrostatic test at 1.5× design pressure for min 1 hr. Attach certificate."},
            {"label": "Pipework insulation installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply cabling and conduit installed", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off. Check voltage matches nameplate."},
            {"label": "Earthing / bonding installed at chiller frame and panel", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS / BACnet / Modbus cabling installed and terminated at gateway", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "ARC-licensed technician engaged for refrigerant handling", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify ARC licence number before refrigerant work commences."},
            {"label": "Refrigerant containment plan in place — emergency response sheet on site", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Structural base inspection certificate received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pipework pressure test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory test certificate received on site", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "O&M manuals received on site", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team and ARC technician", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------ HEX ITP ------
    {
        "name": "Heat Exchanger (HEX / LPHW / Plate) — Installation ITP",
        "equipment_type": "HEX",
        "template_type": "ITP",
        "description": (
            "Installation ITP for plate heat exchangers, run-around coil heat recovery, "
            "or low-pressure hot water heat exchangers."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any damage to plates or frame."},
            {"label": "HEX installed at correct location — supports and hangers fitted", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Primary circuit pipework connected — flow direction correct per P&ID", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify flow direction arrows on HEX body."},
            {"label": "Secondary circuit pipework connected — flow direction correct", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Both circuits flushed clean before connection to HEX", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Flush to drain — do NOT flush through HEX plates."},
            {"label": "Isolation valves, strainers, and commissioning sets installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Hydraulic pressure test completed — both circuits tested separately", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "1.5× design pressure held for 1 hr minimum. Attach certificate."},
            {"label": "Pipework insulation installed on all HEX connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply wiring installed (pump / controls where applicable)", "category": "electrical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS cabling installed for temperature sensors / flow switches", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pressure test certificate attached (both circuits)", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------ DHU ITP ------
    {
        "name": "Dehumidifier (DHU) — Installation ITP",
        "equipment_type": "DHU",
        "template_type": "ITP",
        "description": (
            "Installation ITP for refrigerant-cycle or desiccant dehumidifiers."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any transit damage."},
            {"label": "Factory holding charge (nitrogen) intact — pressure reads positive", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "DHU installed at correct location — floor-standing or wall-mounted correctly", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Air inlet and outlet clear of obstructions — minimum clearances met", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Per manufacturer installation manual."},
            {"label": "Condensate drain connected and sloped to waste — minimum fall 1:50", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Ductwork connected (ducted models) — flexible connections fitted", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for standalone units."},
            {"label": "Power supply wiring installed — correct circuit per electrical drawings", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "ARC-licensed technician engaged for refrigerant topping (if required)", "category": "safety", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------ HUM ITP ------
    {
        "name": "Humidifier (Steam / HUM) — Installation ITP",
        "equipment_type": "HUM",
        "template_type": "ITP",
        "description": (
            "Installation ITP for steam or evaporative humidifiers in AHU ducts or standalone."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any damage to steam cylinder or electrodes."},
            {"label": "Humidifier element / steam manifold installed in duct at correct location", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify absorption distance from outlet per manufacturer spec."},
            {"label": "Water supply connected — correct pressure range confirmed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Water supply isolating valve installed upstream of humidifier", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Drain / blowdown line connected and sloped to waste", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum fall 1:50. Do not connect to condensate drain."},
            {"label": "Pipework pressure tested — no leaks at connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "High-limit humidity sensor installed in duct downstream of manifold", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Prevents condensation — verify location per drawing."},
            {"label": "Power supply wiring installed — correct ampacity for electrode draw", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "BMS on/off and demand signal cabling installed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------ Evaporator ITP ----
    {
        "name": "Evaporator (DX / Split) — Installation ITP",
        "equipment_type": "Evaporator",
        "template_type": "ITP",
        "description": (
            "Installation ITP for DX evaporator coils in split-system air conditioners, "
            "VRF indoor units, or standalone DX coil sections."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, refrigerant type, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check factory charge label. Record any transit damage."},
            {"label": "Indoor unit installed at correct location and height per drawings", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Indoor unit installed level — anti-vibration mounts / hangers fitted", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Refrigerant line-set installed — insulated, no kinks, no sharp bends", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify pipe sizing matches manufacturer selection."},
            {"label": "Refrigerant pipe-work leak tested with nitrogen before evacuation", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Hold nitrogen pressure 24 hrs — no drop."},
            {"label": "System evacuated to ≤ 200 microns — reading held for 30 minutes", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "ARC-licensed technician required. Record micron gauge reading."},
            {"label": "Refrigerant charged to manufacturer specification", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record refrigerant type and kg added. ARC licence on site."},
            {"label": "Condensate drain connected and primed — pitched to waste", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Supply / return ductwork connected (ducted units)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for wall-split or cassette units."},
            {"label": "Power supply wiring installed — indoor and outdoor units", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "Inter-unit communications / control wiring installed — correct polarity", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS integration cabling installed (where BMS-connected unit)", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "ARC-licensed technician on site during refrigerant handling", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify ARC licence number before refrigerant work."},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Nitrogen leak test record attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "ARC refrigerant charge certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------ VAV ITP ------
    {
        "name": "VAV Box — Installation ITP",
        "equipment_type": "VAV",
        "template_type": "ITP",
        "description": (
            "Installation ITP for single-duct or dual-duct VAV terminal boxes "
            "with or without reheat coils."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, size, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check box inlet size and reheat type."},
            {"label": "VAV box installed at correct location per ductwork drawing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "VAV box installed level — hangers / supports secured", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Inlet duct connected to VAV box — flexible connection fitted", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum 1.5× inlet diameter straight duct upstream of box."},
            {"label": "Discharge duct / flexible connection to diffuser(s) installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Reheat coil (HW / electric) pipework / wiring connected", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Not applicable for cooling-only VAV."},
            {"label": "Reheat pipework pressure tested — no leaks", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "HW reheat only. Attach pressure test certificate."},
            {"label": "Power supply wiring installed (electric reheat / controls)", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "VAV controller / actuator power and signal wiring installed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS / BACnet communications cable installed and terminated", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Room temperature sensor mounted and wired at correct height", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Typically 1 200–1 500 mm AFF, away from heat sources."},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------ Cooling Tower ITP -
    {
        "name": "Cooling Tower — Installation ITP",
        "equipment_type": "CoolingTower",
        "template_type": "ITP",
        "description": (
            "Installation ITP for open or closed-circuit cooling towers "
            "serving water-cooled chiller plant."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, capacity, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any damage to fill, drift eliminators, or basin."},
            {"label": "Structural steel / concrete mounting pad certified and level", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Obtain structural engineer sign-off."},
            {"label": "Cooling tower installed level on anti-vibration mounts", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed and torqued per design drawing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Condenser water pipework connected — supply / return correct", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify against P&ID. Check flow direction."},
            {"label": "Make-up water supply connected — float valve installed", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Blowdown / bleed valve installed and piped to drain", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Basin filled and overflow level checked", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "CW circuit flushed and cleaned before filling tower", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Flush debris before circulating through tower."},
            {"label": "Pipework pressure tested — no leaks at tower connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Attach pressure test certificate."},
            {"label": "Fan guard / safety mesh installed and secured", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply cabling and conduit installed", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "Earthing / bonding installed at tower casing and basin", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS cabling installed — run, speed, water temperature, and fault points", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Legionella risk assessment received — water management plan on site", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "AS/NZS 3666 requirement. Must be in place before water fill."},
            {"label": "Initial chemical dosing completed by licensed water treatment contractor", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Structural base inspection certificate received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pipework pressure test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Water treatment / chemical dosing report attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Legionella risk assessment attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ------------------------------------------------------------ Pump ITP -----
    {
        "name": "Pump (CHWS / HWS / CWS) — Installation ITP",
        "equipment_type": "Pump",
        "template_type": "ITP",
        "description": (
            "Installation ITP for in-line or base-mounted centrifugal pumps "
            "serving chilled water, condenser water, or hot water systems."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — model, flow/head, and tag match specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record any damage to pump casing, shaft, or coupling."},
            {"label": "Pump baseplate / inertia base prepared and grouted — certified level", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Pump installed on anti-vibration mounts — mounts correctly loaded", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Suction and discharge pipework connected — no strain on pump casing", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Pipe loads must not be transferred to pump flanges."},
            {"label": "Flexible connections installed — suction and discharge sides", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Suction strainer installed — basket clean before filling", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Isolation valves and commissioning set installed suction and discharge", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Non-return / check valve installed on discharge (where specified)", "category": "mechanical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Differential pressure gauge / transmitter installed across pump", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "System flushed before pump start-up", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Flush debris to drain — do NOT flush through pump."},
            {"label": "Pipework pressure tested — no leaks at pump connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Attach pressure test certificate."},
            {"label": "Pipework insulation installed at pump connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Power supply cabling and conduit installed", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "MCC / VFD starter panel installed and wired (where VFD fitted)", "category": "electrical", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Earthing / bonding installed at pump frame and motor", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS run / stop / speed / DP cabling installed", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Flow switch / DP switch installed and wired for no-flow protection", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag label installed — matches drawing", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Rotating equipment guard fitted and secured", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pipework pressure test certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
    # ----------------------------------------------------------- VRF ITP -------
    {
        "name": "VRF/VRV System — Installation ITP",
        "equipment_type": "VRF",
        "template_type": "ITP",
        "description": (
            "Installation ITP for variable refrigerant flow (VRF/VRV) systems "
            "covering outdoor unit, indoor units, refrigerant piping, and controls wiring."
        ),
        "items": [
            {"label": "Delivery / receiving inspection — outdoor unit and all indoor units match delivery docket and specification", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check model, refrigerant type, factory charge. Record any transit damage."},
            {"label": "Factory holding charge (nitrogen) intact on outdoor unit", "category": "pre_commissioning", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Pressure gauge reads positive. Notify manufacturer if zero."},
            {"label": "Outdoor unit installed level on anti-vibration mounts — concrete pad / roof frame", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Minimum clearances met around outdoor unit per manufacturer spec", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check top, side, and discharge clearances."},
            {"label": "Seismic restraints installed on outdoor unit", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "All indoor units installed at correct locations — levelled and secured", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Seismic restraints installed on all indoor units (where required)", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Refrigerant piping installed — correct sizing, insulated, no kinks or traps", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify pipe sizing matches manufacturer selection software output."},
            {"label": "Pipe length and height differences within manufacturer limits", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check total equivalent length and max height difference. Record values."},
            {"label": "Branch pipe / header junction boxes installed at correct locations", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Refrigerant piping nitrogen leak tested — joints and flare connections", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Hold nitrogen pressure 24 hrs — no drop. ARC licence required."},
            {"label": "All circuits evacuated to ≤ 200 microns — reading held 30 min", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "ARC-licensed technician required. Record micron readings."},
            {"label": "Additional refrigerant charge calculated and added per manufacturer formula", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Record kg factory charge + kg added = total charge. ARC certificate required."},
            {"label": "Condensate drain fitted to each indoor unit — pitched to waste", "category": "mechanical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Minimum fall 1:50. Pump-type drains powered and operational."},
            {"label": "Power supply cabling installed — outdoor unit and all indoor units", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Licensed electrician sign-off required."},
            {"label": "Inter-unit communications wiring installed — correct polarity and shielding", "category": "electrical", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Check daisy-chain topology per manufacturer wiring diagram."},
            {"label": "Address / unit numbers set on all indoor units per layout drawing", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Centralised controller installed and wired", "category": "controls", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "BMS / Modbus / BACnet gateway installed and wired (where applicable)", "category": "controls", "required": False, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "ARC-licensed technician on site during all refrigerant handling", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Verify licence number before any refrigerant work."},
            {"label": "Refrigerant containment plan and MSDS on site", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": None},
            {"label": "Equipment tag labels installed on outdoor unit and all indoor units", "category": "safety", "required": True, "checkpoint_type": "pass_fail", "expected_value": None, "notes": "Match tags to layout drawing."},
            {"label": "Electrical rough-in inspection signed off", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Nitrogen leak test records attached — all circuits", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "ARC refrigerant charge certificate attached", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Manufacturer selection software output attached (pipe sizing verification)", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Factory documentation and O&M manuals received for all units", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
            {"label": "Pre-commissioning notification issued to commissioning team", "category": "certificates", "required": True, "checkpoint_type": "comment_only", "expected_value": None, "notes": None},
        ],
    },
]

CHECKPOINT_CATEGORIES: list[str] = [
    "pre_commissioning",
    "mechanical",
    "electrical",
    "controls",
    "performance",
    "safety",
    "certificates",
    "general",
]

CHECKPOINT_TYPES: list[str] = ["pass_fail", "measure", "comment_only"]

RESULT_TYPES: list[str] = ["Pass", "Fail", "N/A", "Comment"]

UPLOAD_CATEGORIES: list[str] = [
    "certificates",
    "test_reports",
    "markups",
    "photos",
    "manufacturer_docs",
    "other",
]

EQUIPMENT_TYPES: list[str] = sorted(
    {t["equipment_type"] for t in BUILTIN_TEMPLATES}
)
