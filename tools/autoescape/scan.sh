#!/usr/bin/env bash
# scan.sh — runs the auto-escaping scanners of this folder on a directory, report only (no --apply), and sums them.
# Usage: scan.sh [--json] [--exclude GLOB]... DIR...
# Output: each scanner's `FILE:LINE CODE message` lines and `SCAN <scanner> …` line, then `SCAN total findings=N`.
# --json prints one JSON array of the scanners' objects. Exit status: 0 without finding, 1 with findings, 2 on usage.
set -uo pipefail
. "$(dirname "$0")/../python.sh"

HERE="$(cd "$(dirname "$0")" && pwd)"
SCANNERS=(owasp_contexts js_strings i18n_in_scripts entities_in_literals captures_used_as_strings text_captures)

# Prints the usage on stderr and exits 2.
usage() {
  sed -n '3,5s/^# //p' "$0" >&2
  exit 2
}

# Runs every scanner with the arguments given, as text or as one JSON array, and exits on the total.
main() {
  local json=0 arg out total=0 n sep="" s
  for arg in "$@"; do
    [ "$arg" = "--json" ] && json=1
    [ "$arg" = "-h" ] || [ "$arg" = "--help" ] && usage
  done
  [ $# -gt $json ] || usage
  [ $json -eq 1 ] && printf '['
  for s in "${SCANNERS[@]}"; do
    out=$(python3 "$HERE/$s.py" "$@") || { echo "scan.sh: $s.py failed" >&2; exit 2; }
    if [ $json -eq 1 ]; then
      printf '%s%s' "$sep" "$out"
      sep=","
      n=$(printf '%s' "$out" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["findings"]))')
    else
      printf '%s\n' "$out"
      n=$(printf '%s\n' "$out" | sed -n 's/^SCAN .* findings=\([0-9]*\).*/\1/p')
    fi
    total=$((total + n))
  done
  if [ $json -eq 1 ]; then printf ']\n'; else echo "SCAN total findings=$total"; fi
  [ $total -eq 0 ]
}

main "$@" || exit $?
