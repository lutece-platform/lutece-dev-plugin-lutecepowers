#!/usr/bin/env bash
# Checks the auto-escaping scanners (tools/autoescape/scan.sh and the scanners it runs) on
# tests/fixtures/autoescape-scanners: each scanner reports its codes on pos/ and nothing on neg/ (safeUrl, cssUrl,
# richText and textContent are safe), scan.sh exits 1 with findings and 0 without, --json parses, a report run writes
# nothing, and --apply rewrites then finds nothing on a second run.
set -u
. "$(dirname "$0")/../../tools/python.sh"
HERE=$(cd "$(dirname "$0")" && pwd)
A="$HERE/../../tools/autoescape"
F="$HERE/../fixtures/autoescape-scanners"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
export PYTHONDONTWRITEBYTECODE=1
fail=0
expect() {
    local what=$1 want=$2 got=$3
    if [ "$want" = "$got" ]; then echo "  ok   $what"; else echo "  FAIL $what (expected $want, got $got)"; fail=1; fi
}

cp -r "$F/pos" "$F/neg" "$T/"
cd "$T" || exit 1
bash "$A/scan.sh" --json pos > pos.json
expect "scan.sh exits 1 with findings" 1 "$?"
codes() { python3 -c "import json; print(' '.join(sorted({f['code'] for s in json.load(open('pos.json')) if s['scanner'] == '$1' for f in s['findings']})))"; }
expect "owasp-contexts on pos" "css dom-sink no-esc url-start" "$(codes owasp-contexts)"
expect "owasp-contexts reads a data-* value into innerHTML in a .js file" 1 \
    "$(python3 -c "import json; print(sum(1 for s in json.load(open('pos.json')) for f in s['findings'] if f['path'].endswith('.js')))")"
expect "js-strings on pos" "js-string" "$(codes js-strings)"
expect "i18n-in-scripts on pos" "i18n-script" "$(codes i18n-in-scripts)"
expect "entities-in-literals on pos" "entity-literal" "$(codes entities-in-literals)"
expect "captures-used-as-strings on pos" "capture-string" "$(codes captures-used-as-strings)"
expect "text-captures on pos" "text-capture" "$(codes text-captures)"
out=$(bash "$A/scan.sh" neg)
expect "scan.sh exits 0 without finding" 0 "$?"
expect "nothing on neg (safeUrl, cssUrl, richText, textContent)" "SCAN total findings=0" "$(echo "$out" | tail -1)"
expect "FILE:LINE CODE message" "pos/js_strings.html:1 js-string" \
    "$(bash "$A/scan.sh" pos | grep -o '^pos/js_strings.html:[0-9]* [a-z-]*')"
expect "a report run writes nothing" 0 "$(diff -r pos "$F/pos" >/dev/null; echo $?)"
for s in js_strings i18n_in_scripts entities_in_literals text_captures; do
    python3 "$A/$s.py" --apply pos >/dev/null
    expect "$s --apply then nothing left" "findings=0" "$(python3 "$A/$s.py" pos | grep -o 'findings=[0-9]*')"
done
expect "js_strings --apply writes ?js_string?no_esc" 1 "$(grep -c "item.label?js_string?no_esc" pos/js_strings.html)"
expect "--exclude leaves a file out" "files=1" \
    "$(python3 "$A/owasp_contexts.py" --exclude '*.js' neg/owasp_contexts.html neg/owasp_contexts.js | grep -o 'files=[0-9]*')"
bash "$A/scan.sh" >/dev/null 2>&1
expect "scan.sh without a directory exits 2" 2 "$?"

exit $fail
