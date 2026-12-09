Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
appScript = dir & "\siddhi_voice_flow.pyw"

pyCandidates = Array( _
    dir & "\.venv\Scripts\pythonw.exe", _
    fso.GetParentFolderName(dir) & "\SiddhiVoiceVenv\Scripts\pythonw.exe" _
)

pyExe = "pythonw.exe"
For Each candidate In pyCandidates
    If fso.FileExists(candidate) Then
        pyExe = candidate
        Exit For
    End If
Next

exePath = dir & "\dist\SiddhiVoiceFlow.exe"
If fso.FileExists(appScript) Then
    shell.Run """" & pyExe & """ """ & appScript & """", 0, False
ElseIf fso.FileExists(exePath) Then
    shell.Run """" & exePath & """", 0, False
End If
