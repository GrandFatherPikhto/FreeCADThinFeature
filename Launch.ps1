param(
    [string]$FreeCAD = "$env:LOCALAPPDATA\Programs\FreeCAD 26.3\bin\freecad.exe"
)
$ErrorActionPreference = 'Stop'
& $FreeCAD -M $PSScriptRoot
