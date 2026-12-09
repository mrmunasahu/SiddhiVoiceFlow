WScript.Sleep 5000
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
shell.Run "wscript.exe """ & dir & "\Run_Voice_Flow.vbs""", 0, False
