; ─────────────────────────────────────────────────────────────────────────────
; DocSync HVAC — Inno Setup Installer Script
; ─────────────────────────────────────────────────────────────────────────────
; Prerequisites (run build\prepare_build.bat first):
;   installer\build\python\   — Python 3.13 embeddable (extracted + patched)
;   installer\build\wheels\   — all .whl files downloaded via pip download
;   installer\assets\icon.ico — application icon
; ─────────────────────────────────────────────────────────────────────────────

#define MyAppName      "DocSync HVAC"
#define MyAppVersion   "1.0.0"
#define MyAppPublisher "DocSync"
#define MyAppDir       ".."

[Setup]
AppId={{3F8A2C1D-B047-4E9A-8D62-FA0123456789}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://github.com
AppSupportURL=https://github.com
DefaultDirName={localappdata}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; No admin rights required — installs to %LOCALAPPDATA%
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=build\output
OutputBaseFilename=DocSync_HVAC_Setup_v{#MyAppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\assets\icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
WizardSmallImageFile=assets\wizard_small.bmp
; Show "Launch app" checkbox on final page
AlwaysShowComponentsList=no
; Uninstaller
UninstallDisplayName={#MyAppName}
CreateUninstallRegKey=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
; ── Bundled Python 3.13 embeddable ───────────────────────────────────────────
Source: "build\python\*"; DestDir: "{app}\python"; \
    Flags: recursesubdirs createallsubdirs ignoreversion

; ── Pre-downloaded dependency wheels ─────────────────────────────────────────
Source: "build\wheels\*"; DestDir: "{app}\wheels"; \
    Flags: recursesubdirs createallsubdirs ignoreversion

; ── Application source ───────────────────────────────────────────────────────
Source: "{#MyAppDir}\app.py";              DestDir: "{app}\app"
Source: "{#MyAppDir}\src\*";               DestDir: "{app}\app\src"; \
    Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#MyAppDir}\.streamlit\*";        DestDir: "{app}\app\.streamlit"; \
    Flags: recursesubdirs createallsubdirs ignoreversion
; App logo (used as favicon — shows in Edge app-mode taskbar button)
Source: "{#MyAppDir}\assets\logo.png";     DestDir: "{app}\app\assets"; \
    Flags: ignoreversion

; ── Launcher scripts ──────────────────────────────────────────────────────────
Source: "launcher.vbs";                    DestDir: "{app}"
Source: "launch.bat";                      DestDir: "{app}"
Source: "stop_docsync.bat";               DestDir: "{app}"
Source: "setup_python.bat";               DestDir: "{app}"

; ── Assets ───────────────────────────────────────────────────────────────────
Source: "assets\icon.ico";                 DestDir: "{app}\assets"

[Dirs]
; Create user data dirs in AppData (persist across updates)
Name: "{userappdata}\{#MyAppName}\data\db"
Name: "{userappdata}\{#MyAppName}\data\uploads"
Name: "{userappdata}\{#MyAppName}\data\library"
Name: "{userappdata}\{#MyAppName}\data\logs"
Name: "{userappdata}\{#MyAppName}\outputs"
Name: "{userappdata}\{#MyAppName}\outputs\compare"
Name: "{userappdata}\{#MyAppName}\outputs\tags"
Name: "{userappdata}\{#MyAppName}\outputs\packs"
Name: "{userappdata}\{#MyAppName}\outputs\citc"
Name: "{userappdata}\{#MyAppName}\outputs\status_reports"

[Icons]
; Start Menu — wscript.exe runs launcher.vbs silently (no terminal window)
Name: "{userprograms}\{#MyAppName}"; \
    Filename: "{sys}\wscript.exe"; \
    Parameters: """{app}\launcher.vbs"""; \
    WorkingDir: "{app}"; \
    IconFilename: "{app}\assets\icon.ico"
Name: "{userprograms}\Stop {#MyAppName}"; \
    Filename: "{app}\stop_docsync.bat"; \
    WorkingDir: "{app}"
Name: "{userprograms}\Uninstall {#MyAppName}"; Filename: "{uninstallexe}"
; Desktop shortcut — same silent launcher with logo icon
Name: "{userdesktop}\{#MyAppName}"; \
    Filename: "{sys}\wscript.exe"; \
    Parameters: """{app}\launcher.vbs"""; \
    WorkingDir: "{app}"; \
    IconFilename: "{app}\assets\icon.ico"; \
    Tasks: desktopicon

[Run]
; Post-install: set up Python environment from bundled wheels (no internet)
Filename: "{app}\setup_python.bat"; \
    Description: "Setting up Python environment (first time only)..."; \
    Flags: runhidden waituntilterminated

; Optional: launch app immediately after install (silent — no terminal)
Filename: "{sys}\wscript.exe"; \
    Parameters: """{app}\launcher.vbs"""; \
    WorkingDir: "{app}"; \
    Description: "Launch {#MyAppName} now"; \
    Flags: nowait postinstall skipifsilent

[UninstallRun]
; Kill any running instance before uninstall
Filename: "{app}\stop_docsync.bat"; RunOnceId: "StopDocSync"; Flags: runhidden waituntilterminated

; ─────────────────────────────────────────────────────────────────────────────
; CUSTOM AI SETUP WIZARD PAGE  (Pascal code)
; ─────────────────────────────────────────────────────────────────────────────
[Code]

var
  AIPage:           TWizardPage;
  lblHardware:      TLabel;
  lblModel:         TLabel;
  lblCommand:       TLabel;
  lblStep1:         TLabel;
  lblStep2:         TLabel;
  lblStep3:         TLabel;
  lblSkip:          TLabel;
  btnCopy:          TButton;
  RecommendedModel: String;
  OllamaURL:        String;

// ── Hardware detection ───────────────────────────────────────────────────────

function RunPS(Cmd: String; OutFile: String): Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(
    ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
    '-NonInteractive -ExecutionPolicy Bypass -Command "' + Cmd + '" > "' + OutFile + '"',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode
  );
end;

function ReadFirstLine(FilePath: String): String;
var
  Lines: TArrayOfString;
begin
  Result := '0';
  if LoadStringsFromFile(FilePath, Lines) then
    if GetArrayLength(Lines) > 0 then
      Result := Trim(Lines[0]);
end;

function DetectVRAMMB: Integer;
// NOTE: Win32_VideoController.AdapterRAM is a 32-bit field — cards with
// exactly 4GB, 8GB, etc. wrap to 0. We use nvidia-smi first (accurate for
// all NVIDIA cards), then fall back to WMI cast as uint64 for AMD/Intel.
var
  TmpFile: String;
begin
  TmpFile := ExpandConstant('{tmp}\docsync_vram.txt');
  RunPS(
    'try{' +
      // Try nvidia-smi first (reliable, returns MB directly)
      '$smi=@("C:\Windows\System32\nvidia-smi.exe",' +
             '"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe")' +
            '|Where-Object{Test-Path $_}|Select-Object -First 1;' +
      'if($smi){' +
        '$mem=& $smi --query-gpu=memory.total --format=csv,noheader,nounits 2>$null;' +
        '[int]($mem|Select-Object -First 1).Trim()' +
      '}else{' +
        // WMI fallback: cast to uint64 to handle 32-bit overflow correctly
        '$c=Get-WmiObject Win32_VideoController|Sort-Object AdapterRAM -Desc|Select-Object -First 1;' +
        '$r=[uint64]$c.AdapterRAM;' +
        'if($r -gt 0){[math]::Round($r/1MB)}else{0}' +
      '}' +
    '}catch{0}',
    TmpFile
  );
  Result := StrToIntDef(ReadFirstLine(TmpFile), 0);
end;

function DetectRAMGB: Integer;
var
  TmpFile: String;
begin
  TmpFile := ExpandConstant('{tmp}\docsync_ram.txt');
  RunPS(
    'try{[math]::Round((Get-WmiObject Win32_ComputerSystem).TotalPhysicalMemory/1GB)}catch{0}',
    TmpFile
  );
  Result := StrToIntDef(ReadFirstLine(TmpFile), 0);
end;

function DetectGPUName: String;
var
  TmpFile: String;
begin
  TmpFile := ExpandConstant('{tmp}\docsync_gpu.txt');
  RunPS(
    'try{' +
      '$smi=@("C:\Windows\System32\nvidia-smi.exe",' +
             '"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe")' +
            '|Where-Object{Test-Path $_}|Select-Object -First 1;' +
      'if($smi){' +
        '(& $smi --query-gpu=name --format=csv,noheader 2>$null|Select-Object -First 1).Trim()' +
      '}else{' +
        '(Get-WmiObject Win32_VideoController|Sort-Object AdapterRAM -Desc|Select-Object -First 1).Name' +
      '}' +
    '}catch{"Unknown GPU"}',
    TmpFile
  );
  Result := ReadFirstLine(TmpFile);
  if Result = '' then Result := 'Unknown GPU';
end;

// ── Copy command button handler ──────────────────────────────────────────────

procedure BtnCopyClick(Sender: TObject);
var
  ResultCode: Integer;
  Cmd: String;
begin
  Cmd := 'ollama pull ' + RecommendedModel;
  // Copy to clipboard via cmd /c echo | clip
  Exec(ExpandConstant('{sys}\cmd.exe'),
       '/c echo ' + Cmd + '| clip',
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  MsgBox('Copied to clipboard!' + #13#10 + #13#10 +
         'Run this in a terminal after installing Ollama:' + #13#10 +
         '  ' + Cmd,
         mbInformation, MB_OK);
end;

// ── Populate the AI page based on detected hardware ──────────────────────────

procedure PopulateAIPage;
var
  VramMB, RamGB: Integer;
  VramGB: Double;
  GPUName: String;
  HardwareText, ModelText, WhyText, DownloadSize: String;
begin
  VramMB  := DetectVRAMMB;
  RamGB   := DetectRAMGB;
  GPUName := DetectGPUName;
  VramGB  := VramMB / 1024.0;

  // ── Recommend model based on available VRAM ──
  if VramMB >= 14336 then
  begin
    RecommendedModel := 'gemma3:27b';
    ModelText        := 'gemma3:27b';
    DownloadSize     := '17 GB download';
    WhyText          := 'Best quality  —  your GPU can run the full 27B model.';
  end
  else if VramMB >= 10240 then
  begin
    RecommendedModel := 'gemma3:12b';
    ModelText        := 'gemma3:12b';
    DownloadSize     := '8.1 GB download';
    WhyText          := 'Better quality  —  great balance for your GPU.';
  end
  else if VramMB >= 5120 then
  begin
    RecommendedModel := 'gemma3:4b';
    ModelText        := 'gemma3:4b';
    DownloadSize     := '3.3 GB download';
    WhyText          := 'Good quality  —  fits comfortably in your GPU VRAM.';
  end
  else if VramMB > 0 then
  begin
    RecommendedModel := 'gemma3:1b';
    ModelText        := 'gemma3:1b';
    DownloadSize     := '0.8 GB download';
    WhyText          := 'Lightweight  —  your GPU has limited VRAM; this is the fastest fit.';
  end
  else if RamGB >= 32 then
  begin
    RecommendedModel := 'gemma3:4b';
    ModelText        := 'gemma3:4b';
    DownloadSize     := '3.3 GB download';
    WhyText          := 'Good quality  —  CPU mode. Slower than GPU but your RAM supports it.';
  end
  else
  begin
    RecommendedModel := 'gemma3:1b';
    ModelText        := 'gemma3:1b';
    DownloadSize     := '0.8 GB download';
    WhyText          := 'Lightweight  —  CPU mode. Consider more RAM for larger models.';
  end;

  // ── Hardware summary line ──
  if VramMB > 0 then
    HardwareText := 'GPU: ' + GPUName + '  (' +
                    Format('%.1f', [VramGB]) + ' GB VRAM)    RAM: ' +
                    IntToStr(RamGB) + ' GB'
  else
    HardwareText := 'No dedicated GPU detected    RAM: ' + IntToStr(RamGB) + ' GB  (CPU mode)';

  lblHardware.Caption := HardwareText;
  lblModel.Caption    := 'Recommended model:  ' + ModelText + '  (' + DownloadSize + ')';
  lblCommand.Caption  := 'ollama pull ' + RecommendedModel;

  OllamaURL := 'https://ollama.com/download';
end;

// ── Create the custom AI Setup wizard page ────────────────────────────────────

procedure CreateAIPage;
var
  y: Integer;
  lblIntro, lblOllama: TLabel;
begin
  AIPage := CreateCustomPage(
    wpSelectDir,
    'AI Setup — Local Ollama',
    'DocSync HVAC uses a local AI model running on your machine. Nothing is sent to the cloud.'
  );

  y := 8;

  // Intro
  lblIntro              := TLabel.Create(AIPage);
  lblIntro.Parent       := AIPage.Surface;
  lblIntro.Left         := 0;
  lblIntro.Top          := y;
  lblIntro.Width        := AIPage.Surface.Width;
  lblIntro.Caption      := 'All AI features run 100% locally via Ollama. No internet connection is needed ' +
                           'after the one-time model download.';
  lblIntro.WordWrap     := True;
  lblIntro.AutoSize     := False;
  lblIntro.Height       := 32;
  y := y + 36;

  // Detected hardware
  lblHardware              := TLabel.Create(AIPage);
  lblHardware.Parent       := AIPage.Surface;
  lblHardware.Left         := 0;
  lblHardware.Top          := y;
  lblHardware.Width        := AIPage.Surface.Width;
  lblHardware.Caption      := 'Detecting hardware...';
  lblHardware.Font.Style   := [fsBold];
  y := y + 20;

  // Recommended model
  lblModel              := TLabel.Create(AIPage);
  lblModel.Parent       := AIPage.Surface;
  lblModel.Left         := 0;
  lblModel.Top          := y;
  lblModel.Width        := AIPage.Surface.Width;
  lblModel.Caption      := '';
  lblModel.Font.Color   := clGreen;
  lblModel.Font.Style   := [fsBold];
  y := y + 20;

  // Separator
  y := y + 12;

  // Step 1
  lblStep1              := TLabel.Create(AIPage);
  lblStep1.Parent       := AIPage.Surface;
  lblStep1.Left         := 0;
  lblStep1.Top          := y;
  lblStep1.Width        := AIPage.Surface.Width;
  lblStep1.Caption      := 'Step 1 — Install Ollama (free, open source):';
  lblStep1.Font.Style   := [fsBold];
  y := y + 18;

  lblOllama              := TLabel.Create(AIPage);
  lblOllama.Parent       := AIPage.Surface;
  lblOllama.Left         := 16;
  lblOllama.Top          := y;
  lblOllama.Width        := AIPage.Surface.Width - 16;
  lblOllama.Caption      := 'https://ollama.com/download  — download and run the Windows installer';
  lblOllama.Font.Color   := clBlue;
  y := y + 22;

  // Step 2
  lblStep2              := TLabel.Create(AIPage);
  lblStep2.Parent       := AIPage.Surface;
  lblStep2.Left         := 0;
  lblStep2.Top          := y;
  lblStep2.Width        := AIPage.Surface.Width;
  lblStep2.Caption      := 'Step 2 — Open a terminal (Win + R → cmd) and run:';
  lblStep2.Font.Style   := [fsBold];
  y := y + 18;

  lblCommand              := TLabel.Create(AIPage);
  lblCommand.Parent       := AIPage.Surface;
  lblCommand.Left         := 16;
  lblCommand.Top          := y;
  lblCommand.Width        := AIPage.Surface.Width - 120;
  lblCommand.Caption      := 'ollama pull ...';
  lblCommand.Font.Name    := 'Courier New';
  lblCommand.Font.Size    := 9;
  lblCommand.Font.Color   := $00400000;

  btnCopy               := TButton.Create(AIPage);
  btnCopy.Parent        := AIPage.Surface;
  btnCopy.Left          := AIPage.Surface.Width - 100;
  btnCopy.Top           := y - 4;
  btnCopy.Width         := 96;
  btnCopy.Height        := 24;
  btnCopy.Caption       := 'Copy command';
  btnCopy.OnClick       := @BtnCopyClick;
  y := y + 30;

  // Step 3
  lblStep3              := TLabel.Create(AIPage);
  lblStep3.Parent       := AIPage.Surface;
  lblStep3.Left         := 0;
  lblStep3.Top          := y;
  lblStep3.Width        := AIPage.Surface.Width;
  lblStep3.Caption      := 'Step 3 — In DocSync HVAC, go to the Local AI Assistant page and set the model name.';
  lblStep3.WordWrap     := True;
  lblStep3.AutoSize     := False;
  lblStep3.Height       := 28;
  y := y + 32;

  // Skip note
  lblSkip               := TLabel.Create(AIPage);
  lblSkip.Parent        := AIPage.Surface;
  lblSkip.Left          := 0;
  lblSkip.Top           := y;
  lblSkip.Width         := AIPage.Surface.Width;
  lblSkip.Caption       := 'You can skip this and set up Ollama later — all other features work without it.';
  lblSkip.Font.Color    := clGray;
  lblSkip.Font.Style    := [fsItalic];
  lblSkip.WordWrap      := True;
  lblSkip.AutoSize      := False;
  lblSkip.Height        := 24;
end;

// ── Inno Setup event hooks ────────────────────────────────────────────────────

procedure InitializeWizard;
begin
  CreateAIPage;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if CurPageID = AIPage.ID then
    PopulateAIPage;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
end;
