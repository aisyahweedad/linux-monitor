Set shell = CreateObject("WScript.Shell")
Set svc = GetObject("winmgmts:{impersonationLevel=impersonate}!\\.\root\cimv2")
For Each p In svc.ExecQuery("SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name='python.exe' OR Name='pythonw.exe'")
    If Not IsNull(p.CommandLine) Then
        cmd = LCase(p.CommandLine)
        If InStr(cmd, "server.py") > 0 Or InStr(cmd, "collector.py") > 0 Then
            On Error Resume Next
            p.Terminate()
            On Error Goto 0
        End If
    End If
Next
WScript.Sleep 1000
shell.Run """C:\Users\User\linux-monitor\venv\Scripts\pythonw.exe"" ""C:\Users\User\linux-monitor\collector.py""", 0, False
shell.Run """C:\Users\User\linux-monitor\venv\Scripts\pythonw.exe"" ""C:\Users\User\linux-monitor\server.py""", 0, False
