param(
    [switch]$Gui,
    [switch]$Installed,
    [string]$Bin = "$env:LOCALAPPDATA\Programs\FreeCAD 26.3\bin"
)
$ErrorActionPreference = 'Stop'
Push-Location (Split-Path $PSScriptRoot -Parent)
$oldRoot = $env:THIN_TEST
$oldStage = $env:THIN_STAGE
try {
    & "$Bin\python.exe" -c "import FreeCAD;import runpy;runpy.run_path('tests/run.py',run_name='__main__')"
    if ($LASTEXITCODE -ne 0) { throw 'Ошибка тестов ядра' }
    if ($Gui) {
        $env:THIN_TEST = (Get-Location).Path
        New-Item -ItemType Directory -Path .check -Force | Out-Null
        foreach ($stage in 'create','restore') {
            $env:THIN_STAGE = $stage
            $log = ".check\$stage.txt"
            Set-Content -LiteralPath $log -Value 'Запуск' -Encoding UTF8
            $options = '-u ".check\user.cfg" -s ".check\system.cfg" -M "{0}" "{0}\tests\gui.FCMacro"' -f $env:THIN_TEST
            if ($Installed) { $options = $options.Replace(' -M "' + $env:THIN_TEST + '"', '') }
            $options += ' --log-file "' + $env:THIN_TEST + '\.check\' + $stage + '.log"'
            $proc = Start-Process -FilePath "$Bin\freecad.exe" -ArgumentList $options -WindowStyle Hidden -PassThru
            if (-not $proc.WaitForExit(120000)) { throw "Тайм-аут GUI, PID $($proc.Id)" }
            $result = Get-Content -LiteralPath $log -Encoding UTF8
            $result
            if ($proc.ExitCode -ne 0 -or @($result)[-1] -ne 'OK') { throw "Ошибка GUI ($stage)" }
        }
    }
} finally {
    $env:THIN_TEST = $oldRoot
    $env:THIN_STAGE = $oldStage
    Pop-Location
}


