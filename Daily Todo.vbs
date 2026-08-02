' Launches the widget with no console window.
' Double-click this, or drop a shortcut to it in shell:startup to run at login.
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
CreateObject("WScript.Shell").Run "pythonw.exe """ & here & "\todo.py""", 0, False
