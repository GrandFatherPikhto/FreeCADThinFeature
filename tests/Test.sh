#!/usr/bin/env bash
# Проверки внутри установленного Flatpak org.freecad.FreeCAD.
set -euo pipefail

if [[ $# -gt 1 || ($# -eq 1 && $1 != --gui) ]]; then
    echo 'Использование: ./tests/Test.sh [--gui]' >&2
    exit 2
fi

project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd -- "$project_root"
mkdir -p -- .check

flatpak run --filesystem="$project_root" \
    --env=PYTHONPATH=/app/freecad/lib \
    --command=python3 org.freecad.FreeCAD -c '
import sys
import FreeCAD as App
import runpy
print("FreeCAD:", App.Version(), "Python:", sys.version, flush=True)
runpy.run_path("tests/run.py", run_name="__main__")
' 2>&1 | tee .check/core.txt

if [[ ${1:-} == --gui ]]; then
    for stage in create restore; do
        log="$project_root/.check/$stage.txt"
        printf 'Запуск\n' > "$log"
        THIN_TEST="$project_root" THIN_STAGE="$stage" \
            timeout --kill-after=5s 120s "$project_root/Launch.sh" \
            --log-file "$project_root/.check/$stage.log" \
            "$project_root/tests/gui.FCMacro"
        cat -- "$log"
        if [[ $(tail -n 1 -- "$log") != OK ]]; then
            echo "Ошибка GUI ($stage). Журнал: $log" >&2
            exit 1
        fi
    done
fi
