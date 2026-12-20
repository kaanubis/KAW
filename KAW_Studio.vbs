Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
baseDir = fso.GetParentFolderName(WScript.ScriptFullName)

' Portable auto-relocation if bundled ./python/ exists
localPy = baseDir & "\python\pythonw.exe"
relocScript = baseDir & "\core\relocate_portable.py"
If fso.FileExists(localPy) And fso.FileExists(relocScript) Then
  shell.Run """" & localPy & """ """ & relocScript & """", 0, True
End If

pyw = baseDir & "\env_core\Scripts\pythonw.exe"
script = baseDir & "\core\kaw_desktop.py"

If fso.FileExists(pyw) Then
  shell.CurrentDirectory = baseDir
  shell.Run """" & pyw & """ """ & script & """", 0, False
Else
  MsgBox "env_core not found in " & baseDir & vbCrLf & "Run install_kaw.bat first.", vbCritical, "KaAnubis Audio Workbench (KAW)"
End If
