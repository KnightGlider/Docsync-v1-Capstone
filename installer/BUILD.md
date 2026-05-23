# Building the DocSync HVAC Installer

## What you need (one-time)

| Tool | Download |
|------|----------|
| **Inno Setup 7** | https://jrsoftware.org/isdl.php |
| **Internet connection** | For `prepare_build.bat` only — the final installer works offline |

Python and all dependencies are bundled automatically.

---

## Step 1 — Add an icon

Put a 256×256 `.ico` file at:
```
installer/assets/icon.ico
installer/assets/wizard_small.bmp   (55×58 px, optional — shown on wizard pages)
```

You can convert a PNG to ICO free at https://convertico.com

---

## Step 2 — Prepare the build (run once, needs internet)

```bat
cd installer
prepare_build.bat
```

This downloads:
- Python 3.13 embeddable (~12 MB) → `installer/build/python/`
- All dependency wheels (~250 MB) → `installer/build/wheels/`

Takes 5–10 minutes. Only needed once (or when updating dependencies).

---

## Step 3 — Compile the installer

**Option A — GUI:**
1. Open Inno Setup 7
2. File → Open → `installer/DocSync_HVAC.iss`
3. Build → Compile (F9)

**Option B — Command line:**
```bat
"C:\Program Files (x86)\Inno Setup 7\ISCC.exe" installer\DocSync_HVAC.iss
```

Output: `installer/build/output/DocSync_HVAC_Setup_v1.0.0.exe` (~300–400 MB)

---

## What the installer does

| Step | Action |
|------|--------|
| Welcome | Shows app name + version |
| Install dir | Default: `%LOCALAPPDATA%\DocSync HVAC\` (no admin rights needed) |
| AI Setup | Auto-detects GPU VRAM, recommends Ollama model, shows pull command |
| Desktop icon | Optional (checked by default) |
| Post-install | Runs `setup_python.bat` — installs deps from bundled wheels (no internet) |
| Done | "Launch DocSync HVAC" checkbox |

---

## User data location

All project data is stored in the user's AppData, separate from the install dir.
This means updates/reinstalls never wipe user data.

```
%APPDATA%\DocSync HVAC\
  data\
    db\docsync.sqlite      ← all projects
    uploads\               ← uploaded documents
    library\               ← document library copies
  outputs\                 ← exports, reports
```

---

## Updating the app

1. Update the source code
2. Bump `#define MyAppVersion` in `DocSync_HVAC.iss`
3. Re-run prepare_build.bat if dependencies changed
4. Recompile → distribute new `DocSync_HVAC_Setup_v1.x.x.exe`
5. User runs new installer over old — user data in `%APPDATA%` is untouched

---

## Ollama model recommendations (shown in installer)

| Hardware | Model | Download size |
|----------|-------|---------------|
| 14+ GB VRAM | gemma3:27b | 17 GB |
| 10–13 GB VRAM | gemma3:12b | 8.1 GB |
| 5–9 GB VRAM | gemma3:4b | 3.3 GB |
| < 5 GB VRAM | gemma3:1b | 0.8 GB |
| No GPU, 32+ GB RAM | gemma3:4b | 3.3 GB (CPU) |
| No GPU, < 32 GB RAM | gemma3:1b | 0.8 GB (CPU) |
