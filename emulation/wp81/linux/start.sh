#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
set -eu
cd -- "$(dirname -- "$0")"
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
if [[ -z "${DISPLAY:-}" ]]; then
    echo "No graphical display. See README.md for wp.py boot and panel.py." >&2
    exit 1
fi
model=${1:-820}
name=${2:-setup}
options=()
if [[ -n "${3:-}" ]]; then
    case "$3" in 820|925|1020) options=(--panel "$3");; *) echo 'Unknown display profile' >&2; exit 2;; esac
fi
case "$model" in 820|925|1020) ;; *) echo 'Use 820, 925 or 1020' >&2; exit 2;; esac
if [[ ! $name =~ ^[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}$ ]]; then echo 'Invalid session name' >&2; exit 2; fi
state=${WP81_STATE:-"$PWD/state"}
if [[ ! -d "$state/$model/base" ]]; then
    echo "Prepare the $model first. See README.md." >&2
    exit 1
fi
if [[ -n "${3:-}" && ! -f "$state/$3/base/display.aml" ]]; then
    echo "Prepare the $3 display profile first. See README.md." >&2
    exit 1
fi
if [[ ! -d "$state/$model/runs/$name" ]]; then
    "$PY" wp.py new "$model" "$name"
fi
"$PY" wp.py boot "$model" "$name" "${options[@]}" &
child=$!
control() { "$PY" panel.py "$model" "$name" "$@"; }
for i in {1..80}; do
    sleep 0.15
    if ! kill -0 "$child" 2>/dev/null; then wait "$child"; exit 1; fi
    if [[ -e "$state/$model/runs/$name/qemu.pid" && -p "$state/$model/runs/$name/qmp.in" ]]; then
        sleep .4
        if ! kill -0 "$child" 2>/dev/null; then wait "$child"; exit 1; fi
        break
    fi
done
if ! kill -0 "$child" 2>/dev/null; then wait "$child"; exit 1; fi
stop_guest() {
    if kill -0 "$child" 2>/dev/null; then
        control quit >/dev/null || true
    fi
}
trap stop_guest EXIT
export WP81_VIEW_OWNS_GUEST=1
control view
stop_guest
trap - EXIT
wait "$child"
