[CmdletBinding(SupportsShouldProcess)]
param([string]$ModPath = (Join-Path $env:APPDATA 'FreeCAD\v26-3\Mod'))

$ErrorActionPreference = 'Stop'
$mod = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ModPath)
$name = 'FreeCADThinFeature'
$link = Join-Path $mod $name
$previous = Join-Path (Split-Path -Parent $PSScriptRoot) 'FreeCADOffset'
$installer = Join-Path $PSScriptRoot 'Install.ps1'
$backup = $null
if (Test-Path -LiteralPath $mod -PathType Container) {
    $entry = Get-ChildItem -LiteralPath $mod -Force | Where-Object { $_.Name -eq $name }
    if ($entry -and $entry.LinkType -eq 'Junction' -and $previous -in $entry.Target) {
        if (Test-Path -LiteralPath $previous) { throw "Старый проект существует: $previous" }
        if (!$PSCmdlet.ShouldProcess($link, "Перенаправить ссылку с $previous на $PSScriptRoot")) { return }
        $backup = "$link.old-$([guid]::NewGuid().ToString('N'))"
        [IO.Directory]::Move($link, $backup)
        Write-Output "Старая ссылка сохранена: $backup"
    }
}
try {
    & $installer -ModPath $mod -WhatIf:$WhatIfPreference
    if ($WhatIfPreference) { return }
    foreach ($file in 'InitGui.py','Resources\icons\ThinFeature.svg') {
        if (!(Test-Path -LiteralPath (Join-Path $link $file) -PathType Leaf)) {
            throw "Не найден файл модуля: $file"
        }
    }
    Write-Output "Проверено: $link -> $PSScriptRoot"
} catch {
    if ($backup -and !(Get-ChildItem -LiteralPath $mod -Force | Where-Object { $_.Name -eq $name })) {
        [IO.Directory]::Move($backup, $link)
    }
    throw
}
