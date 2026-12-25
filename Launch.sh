#!/usr/bin/env bash
# Запуск рабочей копии в FreeCAD Flatpak с отдельным профилем.
set -euo pipefail

project_root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
profile="$project_root/.check/flatpak"
mkdir -p -- "$profile/data" "$profile/config"

exec flatpak run \
    --filesystem="$project_root" \
    --env=XDG_DATA_HOME="$profile/data" \
    --env=XDG_CONFIG_HOME="$profile/config" \
    --env=PYTHONPATH="$project_root" \
    org.freecad.FreeCAD \
    -M "$project_root" \
    -u "$profile/user.cfg" \
    -s "$profile/system.cfg" \
    "$@"
