Option Explicit
Dim fs, sh, root, f, tag, base, rx
Set fs = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
root = fs.GetParentFolderName(WScript.ScriptFullName)
Set f = fs.OpenTextFile(root & "\current.txt", 1)
tag = Trim(f.ReadAll)
f.Close
Set rx = New RegExp
rx.Pattern = "^v[0-9]+\.[0-9]+\.[0-9]+$"
If Not rx.Test(tag) Then WScript.Quit 1
base = root & "\versions\" & tag
Dim action
action = "open"
If WScript.Arguments.Count > 0 Then
  If LCase(WScript.Arguments(0)) = "/background" Then action = "background"
End If
sh.Run """" & base & "\runtime\pythonw.exe"" """ & base & "\backend\desktop_runtime.py"" " & action, 0, False
