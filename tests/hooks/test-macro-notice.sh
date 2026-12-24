#!/usr/bin/env bash
# Checks the macro-notice Stop hook: silent outside a plugin, without a lutece-e2e clone, without a change or without a
# selected test; blocks once per change; silent again for the same change, and for a change lpe2e macro already judged.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
HOOK="$HERE/../../hooks/macro-notice"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
check() { if eval "$2"; then :; else echo "FAIL: $1"; fail=1; fi; }
I="$T/root/skills/lutece-e2e/tools"; mkdir -p "$I" "$T/repo/lutece-e2e-tests/scripts" "$T/p"
touch "$T/repo/lutece-e2e-tests/scripts/coverage-index.py"
cat > "$I/macro-impact.py" <<'PY'
import json, os, subprocess, sys
diff = subprocess.run(["git", "diff", "HEAD", "--", "src/java", "webapp", "pom.xml"], capture_output=True, text=True).stdout
if "--key" in sys.argv:
    print(str(abs(hash(diff)) % 10**12) if diff.strip() else "")
    sys.exit(0)
tests = {} if os.environ.get("NO_TEST") else {"CreateSuite#create": ["demo:action=createThing"]}
print(json.dumps({"plugin": "demo", "tests": tests, "classes": {t.split("#")[0]: {} for t in tests}, "uncovered": []}))
PY
P="$T/p"; mkdir -p "$P/src/java"
printf '<project><packaging>lutece-plugin</packaging></project>\n' > "$P/pom.xml"; echo 'class A {}' > "$P/src/java/A.java"
git -C "$P" init -q && git -C "$P" add -A && git -C "$P" -c user.name=t -c user.email=t@t commit -qm base
run() { (cd "$P" && PYTHONHASHSEED=0 CLAUDE_PLUGIN_ROOT="$T/root" E2E_MACRO_REPO="$T/repo" "$@" bash "$HOOK" </dev/null >/dev/null 2>&1); echo $?; }
check "no change: the turn ends" '[ "$(run)" = 0 ]'
echo 'class A { int x; }' > "$P/src/java/A.java"
check "no lutece-e2e clone: the turn ends" '[ "$(run env E2E_MACRO_REPO="$T/none")" = 0 ]'
check "a change no test covers: the turn ends" '[ "$(run env NO_TEST=1)" = 0 ]'
rm -f "$P/.git/lutecepowers-macro-notice"
check "a change the tests cover: the stop is blocked" '[ "$(run)" = 2 ]'
check "the same change again: the turn ends" '[ "$(run)" = 0 ]'
echo 'class A { int y; }' > "$P/src/java/A.java"
check "another change: blocked again" '[ "$(run)" = 2 ]'
echo 'class A { int z; }' > "$P/src/java/A.java"
K=$(cd "$P" && PYTHONHASHSEED=0 python3 "$I/macro-impact.py" . --key)
mkdir -p "$P/e2e/artifacts/macro"; printf '{"diff_key": "%s"}\n' "$K" > "$P/e2e/artifacts/macro/result.json"
check "a change lpe2e macro already judged: the turn ends" '[ "$(run)" = 0 ]'
printf '<project><packaging>lutece-site</packaging></project>\n' > "$P/pom.xml"; echo 'class A { int w; }' > "$P/src/java/A.java"
check "not a plugin: the turn ends" '[ "$(run)" = 0 ]'
if [ $fail = 0 ]; then echo "PASS: macro-notice blocks once per change the macro tests cover, silent otherwise"; else exit 1; fi
