[CmdletBinding(SupportsShouldProcess)]
param(
    [string]$ModPath = (Join-Path $env:APPDATA 'FreeCAD\v26-3\Mod')
)

$ErrorActionPreference = 'Stop'
$target = $PSScriptRoot
foreach ($file in 'Init.py', 'InitGui.py', 'thinfeature\feature.py', 'Resources\icons\ThinFeature.svg') {
    if (-not (Test-Path -LiteralPath (Join-Path $target $file) -PathType Leaf)) {
        throw "В каталоге проекта отсутствует $file"
    }
}
$mod = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($ModPath)
$link = Join-Path $mod 'FreeCADThinFeature'
$existing = Get-Item -LiteralPath $link -Force -ErrorAction SilentlyContinue
if ($existing) {
    if ($existing.LinkType -eq 'Junction' -and $target -in $existing.Target) {
        Write-Output "Буртик уже подключён. Ссылка ведёт в $target"
        return
    }
    throw "Путь занят. Ничего не изменено. $link ($($existing.LinkType) $($existing.Target))"
}
if ($PSCmdlet.ShouldProcess($link, "Создать ссылку на $target")) {
    if (-not (Test-Path -LiteralPath $mod -PathType Container)) {
        New-Item -ItemType Directory -Path $mod -Force | Out-Null
    }
    New-Item -ItemType Junction -Path $link -Target $target | Out-Null
    $installed = Get-Item -LiteralPath $link -Force
    if ($installed.LinkType -ne 'Junction' -or $target -notin $installed.Target) {
        throw "Не удалось проверить ссылку $link"
    }
    Write-Output "Буртик подключён через $link. Сохрани документы и перезапусти FreeCAD."
}

