' DocSync HVAC — Silent launcher
' Run via:  wscript.exe launcher.vbs
' Effect:   starts Streamlit hidden, opens Edge in standalone app mode (no browser chrome)

Option Explicit

Dim oShell, oFSO
Set oShell = CreateObject("WScript.Shell")
Set oFSO   = CreateObject("Scripting.FileSystemObject")

Dim sAppDir, sUrl
sAppDir = oFSO.GetParentFolderName(WScript.ScriptFullName)
sUrl    = "http://localhost:8501"

' ── Is Streamlit already running? ────────────────────────────────────────────
Dim oHTTP, bRunning
Set oHTTP = CreateObject("MSXML2.XMLHTTP")
bRunning  = False

On Error Resume Next
oHTTP.Open "GET", sUrl, False
oHTTP.Send
If Err.Number = 0 Then
    If oHTTP.Status = 200 Then bRunning = True
End If
On Error GoTo 0

' ── Start Streamlit if not already running ───────────────────────────────────
If Not bRunning Then
    Dim sDataDir, sPython, sApp, sCmd
    sDataDir = oShell.ExpandEnvironmentStrings("%APPDATA%") & "\DocSync HVAC"
    sPython  = sAppDir & "\python\python.exe"
    sApp     = sAppDir & "\app\app.py"

    ' No spaces around & — cmd.exe would treat the space as part of the var value
    sCmd = "cmd /c " & _
           "set DATA_DIR="    & sDataDir & "\data"                & "&" & _
           "set DB_PATH="     & sDataDir & "\data\db\docsync.sqlite" & "&" & _
           "set OUTPUTS_DIR=" & sDataDir & "\outputs"             & "&" & _
           "set LOCAL_AI_ENABLED=true"                            & "&" & _
           "set APP_ENV=production"                               & "&" & _
           "set LOG_LEVEL=WARNING"                                & "&" & _
           """" & sPython & """ -m streamlit run """ & sApp & """" & _
           " --server.headless true --server.port 8501 --server.address localhost" & _
           " --browser.gatherUsageStats false --logger.level warning"

    ' SW_HIDE = 0 — no terminal window
    oShell.Run sCmd, 0, False

    ' Wait up to 40 seconds for Streamlit to become ready
    Dim i
    For i = 1 To 40
        WScript.Sleep 1000
        On Error Resume Next
        oHTTP.Open "GET", sUrl, False
        oHTTP.Send
        If Err.Number = 0 Then
            If oHTTP.Status = 200 Then
                bRunning = True
                Exit For
            End If
        End If
        On Error GoTo 0
    Next
End If

' ── Open in Edge app mode — dedicated window, no tabs or address bar ─────────
Dim sEdge
sEdge = "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
If Not oFSO.FileExists(sEdge) Then
    sEdge = "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
End If

If oFSO.FileExists(sEdge) Then
    ' --app strips browser chrome; --window-size sets initial size
    oShell.Run """" & sEdge & """ --app=" & sUrl & " --window-size=1440,900", 1, False
Else
    ' Fallback: open in the default browser (e.g. Chrome)
    oShell.Run sUrl, 1, False
End If
