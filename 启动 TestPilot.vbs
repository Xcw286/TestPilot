' TestPilot Launcher
' Locates and launches TestPilot.exe

Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)

Sub Main()
    Dim exeDir

    If fso.FileExists(scriptDir & "\dist\TestPilot\TestPilot.exe") Then
        exeDir = scriptDir & "\dist\TestPilot"
    ElseIf fso.FileExists(scriptDir & "\TestPilot.exe") Then
        exeDir = scriptDir
    Else
        MsgBox "TestPilot.exe not found.", vbCritical, "TestPilot"
        Exit Sub
    End If

    shell.CurrentDirectory = exeDir
    shell.Run """" & exeDir & "\TestPilot.exe""", 1, False
End Sub

Main
