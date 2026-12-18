' Start the Discord bot fully hidden, with a tray icon.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir
venvPy = dir & "\.venv\Scripts\python.exe"

' First run: create a private Python environment (hidden)
If Not fso.FileExists(venvPy) Then
  sh.Run "cmd /c py -m venv .venv || python -m venv .venv", 0, True
End If
If Not fso.FileExists(venvPy) Then
  MsgBox "Could not create the Python environment. Is Python installed?", 16, "Discord Bot"
  WScript.Quit 1
End If

' Install / update packages (hidden), output goes to setup.log
rc = sh.Run("cmd /c """"" & venvPy & """ -m pip install -q -r requirements.txt > setup.log 2>&1""", 0, True)
If rc <> 0 Then
  MsgBox "Package install failed. See setup.log in the bot folder.", 16, "Discord Bot"
  WScript.Quit 1
End If

' Run the tray app with pythonw (no console window)
sh.Run """" & dir & "\.venv\Scripts\pythonw.exe"" """ & dir & "\tray.pyw""", 0, False
