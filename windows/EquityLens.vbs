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
sh.Run """" & base & "\runtime\pythonw.exe"" """ & base & "\backend\desktop_runtime.py"" open", 0, False
