#!/usr/bin/env bash
# Checks the Semgrep rules of tools/semgrep: each rule has one test file in tools/semgrep/tests and each test file one
# rule, the rules validate, every ruleid/ok annotation holds (semgrep --test), and a scan of the test files reports
# every rule without error. Skips when semgrep is not installed.
set -u
. "$(dirname "$0")/../../tools/python.sh"
HERE=$(cd "$(dirname "$0")" && pwd)
S="$HERE/../../tools/semgrep"
if ! command -v semgrep >/dev/null 2>&1; then
    echo "SKIP: semgrep is not installed (uv tool install semgrep), the rules are not tested"
    exit 0
fi
fail=0
check() { if eval "$2"; then echo "PASS: $1"; else echo "FAIL: $1"; fail=1; fi; }
rules=$(cd "$S" && ls -- *.yaml | sed 's/\.yaml$//' | sort)
tests=$(cd "$S/tests" && ls | sed 's/\.[a-z]*$//' | sort)
check "one test file per rule, one rule per test file" '[ "$rules" = "$tests" ] && [ -n "$rules" ]'
for r in $rules; do
    check "$r.yaml holds the rule $r only" "[ \$(grep -c '^  - id: ' '$S/$r.yaml') -eq 1 ] && grep -q '^  - id: $r\$' '$S/$r.yaml'"
done
OUT=$(semgrep --validate --metrics=off --config "$S" 2>&1)
check "the rules validate" "echo \"\$OUT\" | grep -q 'found 0 configuration error'"
n=$(echo "$rules" | wc -l)
OUT=$(cd "$S/.." && semgrep --test --metrics=off --config semgrep semgrep/tests 2>&1)
check "semgrep --test passes for the $n rules" "echo \"\$OUT\" | grep -q '^$n/$n: .*All tests passed'"
OUT=$(semgrep --metrics=off --json --config "$S" "$S"/tests/*.* 2>/dev/null)
found=$(echo "$OUT" | python3 -c "import json, sys; d = json.load(sys.stdin); print(len(d['errors']), ' '.join(sorted({r['check_id'].rsplit('.', 1)[-1] for r in d['results']})))")
want="0 $(echo $rules)"
check "a scan of the test files reports every rule, no error" '[ "$found" = "$want" ]'
[ $fail -eq 0 ] || exit 1
