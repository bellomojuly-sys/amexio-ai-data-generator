Option Explicit

Const AppUrl = "http://127.0.0.1:5000/"
Const SettingsUrl = "http://127.0.0.1:5000/api/generator/settings"
Const Site = "generator\Second_demo_generator\site\"

Dim shell, files, root, command, status, attempt, checkOnly
Set shell = CreateObject("WScript.Shell")
Set files = CreateObject("Scripting.FileSystemObject")
root = files.GetParentFolderName(WScript.ScriptFullName)
shell.CurrentDirectory = root
checkOnly = WScript.Arguments.Named.Exists("check")

status = AppStatus()
If status = "busy" Then Fail "Port 5000 is already responding, but it isn't the AMEXIO app."

If status <> "ready" Then
    If Not files.FileExists(Site & "python_bundle.json") _
        Or Not files.FileExists(Site & "v1_export.js") _
        Or Not files.FileExists(Site & "pyodide\pyodide.js") Then
        Fail "The browser assets are missing. Build them using the steps in README.md."
    End If

    command = PythonCommand()
    If command = "" Then Fail "Python 3 was not found. See README.md for setup."
    If Not StartServer(command) Then Fail "Python could not start the app. See README.md for setup."

    For attempt = 1 To 40
        WScript.Sleep 250
        status = AppStatus()
        If status = "ready" Then Exit For
        If status = "busy" Then Fail "Another service is responding on port 5000."
    Next

    If status <> "ready" Then
        Fail "The app did not respond. Run " & command & " -m app from the project folder to see the startup error."
    End If
End If

If checkOnly Then
    WScript.Echo "AMEXIO is ready at " & AppUrl
Else
    shell.Run AppUrl, 1, False
End If

Function AppStatus()
    Dim client, response
    AppStatus = "offline"
    On Error Resume Next
    Set client = CreateObject("WinHttp.WinHttpRequest.5.1")
    client.SetProxy 1
    client.SetTimeouts 500, 500, 500, 500
    client.Open "GET", SettingsUrl, False
    client.Send
    If Err.Number = 0 Then
        AppStatus = "busy"
        If client.Status = 200 Then
            response = Replace(client.ResponseText, " ", "")
            If InStr(response, """local"":true") > 0 Then AppStatus = "ready"
        End If
    End If
    On Error GoTo 0
End Function

Function PythonCommand()
    Dim relativePath, absolutePath, candidate
    PythonCommand = ""
    For Each relativePath In Array(".venv\Scripts\python.exe", ".venv\python\python.exe")
        absolutePath = files.BuildPath(root, relativePath)
        If files.FileExists(absolutePath) Then
            candidate = Chr(34) & absolutePath & Chr(34)
            If CanRunPython(candidate) Then
                PythonCommand = candidate
                Exit Function
            End If
        End If
    Next
    For Each candidate In Array("py -3", "python")
        If CanRunPython(candidate) Then
            PythonCommand = candidate
            Exit Function
        End If
    Next
End Function

Function CanRunPython(candidate)
    Dim result
    CanRunPython = False
    On Error Resume Next
    result = shell.Run(candidate & " -c ""import sys; sys.exit(sys.version_info.major != 3)""", 0, True)
    If Err.Number = 0 Then CanRunPython = (result = 0)
    On Error GoTo 0
End Function

Function StartServer(candidate)
    StartServer = False
    On Error Resume Next
    shell.Run candidate & " -m app", 0, False
    If Err.Number = 0 Then StartServer = True
    On Error GoTo 0
End Function

Sub Fail(message)
    If checkOnly Then
        WScript.Echo message
    Else
        MsgBox message, vbExclamation, "AMEXIO Data Generator"
    End If
    WScript.Quit 1
End Sub
