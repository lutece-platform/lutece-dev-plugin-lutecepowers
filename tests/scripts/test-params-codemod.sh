#!/usr/bin/env bash
# Checks the params codemod (tools/autoescape/params_codemod.py) on the fixtures of tests/fixtures/params-codemod:
# each converted form matches its expected file, each refused call is left as it is with its reason, the dry run
# writes nothing, a second run changes nothing, and CRLF line endings survive.
set -u
. "$(dirname "$0")/../../tools/python.sh"
HERE=$(cd "$(dirname "$0")" && pwd)
C="$HERE/../../tools/autoescape/params_codemod.py"
F="$HERE/../fixtures/params-codemod"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
expect() {
    local what=$1 want=$2 got=$3
    if [ "$want" = "$got" ]; then echo "  ok   $what"; else echo "  FAIL $what (expected $want, got $got)"; fail=1; fi
}
# Prints how many refusals of a reason the JSON report on stdin holds.
reason() { python3 -c "import json,sys; print(json.load(sys.stdin)['summary']['reasons'].get('$1', 0))"; }

cp -r "$F/in" "$F/macros" "$T/"
cd "$T" || exit 1
python3 "$C" --macros macros in >/dev/null
expect "dry run writes nothing" 0 "$(diff -r in "$F/in" >/dev/null; echo $?)"
J=$(python3 "$C" --json --macros macros in)
for r in event-handler:7 url:1 style:9 style-dynamic:1 not-allowed:2 dynamic-name:1 directive:1 markup:1 \
         unclosed-quote:1 concatenation:3 no-esc:1 duplicate-key:1 conditional:1 duplicate-param:1 class-elsewhere:1 no-class-param:1 expression:0 \
         assigned-twice:0; do
    expect "refusal ${r%%:*}" "${r##*:}" "$(echo "$J" | reason "${r%%:*}")"
done
expect "history.back suggests data-lutece-action back" 1 "$(echo "$J" | grep -c 'data-lutece-action=\\"back\\"')"
for a in 'data-lutece-confirm=\\"<message>\\"' 'data-lutece-action=\\"close\\"' 'data-lutece-fallback-src'; do
    expect "event handler suggests $a" 1 "$(echo "$J" | grep -c "$a")"
done
expect "a typo gets a close name" 1 "$(echo "$J" | grep -c 'did you mean aria-hidden')"
expect "pass-through, outside variables and map expressions are info" 7 "$(echo "$J" | python3 -c "import json,sys; print(json.load(sys.stdin)['summary']['info'])")"
expect "a class on another element suggests labelClass" 1 "$(echo "$J" | grep -c 'use labelClass if it styles that element')"
expect "a duplicate title suggests tooltip" 1 "$(echo "$J" | grep -c 'use tooltip=')"
expect "addons is removed with a warning" 1 "$(echo "$J" | grep -c 'addons: macro option misplaced')"
expect "params on a macro without params is a warning" 1 "$(echo "$J" | grep -c 'declares no params: data-x written nowhere')"
expect "a time is not moved to a numeric parameter" 1 "$(echo "$J" | grep -c 'not a number for the numeric parameter min')"
expect "--exclude leaves a file out" 3 "$(python3 "$C" --json --exclude '*/refuse.html' --macros macros in | python3 -c "import json,sys; print(len({r['file'] for r in json.load(sys.stdin)['records']}))")"

expect "check-guards: core EVENT_HANDLER and JAVASCRIPT_URL" "EVENT_HANDLER=7 JAVASCRIPT_URL=1" "$(python3 "$C" --json --check-guards --macros macros in/admin/refuse.html | python3 -c "import json,sys,collections; c=collections.Counter(g['guard'] for g in json.load(sys.stdin)['guards']); print(' '.join('%s=%d' % kv for kv in sorted(c.items())))")"

H=$(find "${LUTECE_CORE_SRC:-$HOME/.lutece-references/lutece-core}" -name HtmlAttributesMethod.java -path '*src/java*' 2>/dev/null | head -1)
if [ -n "$H" ]; then
    expect "allow list equals HtmlAttributesMethod.NAMES_ALLOWED, class refused" "" "$(python3 - "$C" "$H" <<'PY'
import importlib.util, re, sys
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("codemod", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
java = open(sys.argv[2], encoding="utf-8").read()
names = set(re.findall(r'"([^"]+)"', re.search(r"NAMES_ALLOWED\s*=\s*Set\.of\((.*?)\);", java, re.S).group(1)))
refused = set(re.findall(r'"([^"]+)"', re.search(r"DATA_REFUSED\s*=\s*Set\.of\((.*?)\);", java, re.S).group(1)))
allows_class = bool(re.search(r"return\s+ATTRIBUTE_CLASS\.equals", java))
print(" ".join(sorted(names ^ mod.ALLOWED) + sorted(refused ^ mod.DATA_DENIED) + (["class"] if allows_class else [])))
PY
)"
else
    echo "  skip allow list comparison: no HtmlAttributesMethod.java (set LUTECE_CORE_SRC)"
fi

python3 "$C" --apply --macros macros in >/dev/null
for f in convert capture refuse style; do
    expect "apply: $f.html" 0 "$(diff "in/admin/$f.html" "$F/expected/admin/$f.html" >/dev/null; echo $?)"
done
expect "second run writes nothing" "files-written=0" "$(python3 "$C" --apply --macros macros in | grep -o 'files-written=[0-9]*')"
expect "second run leaves the files equal" 0 "$(diff -r in/admin "$F/expected/admin" >/dev/null; echo $?)"

cp "$F/in/admin/style.html" in/admin/style.html
expect "a class written on another element than params is refused" 1 "$(python3 "$C" --apply-style-classes --macros macros in/admin/style.html | grep -c "@radioButton style: style -> class d-inline-block goes on another element than params: use labelClass='d-inline-block'")"
python3 "$C" --apply --apply-style-classes --macros macros in/admin/style.html >/dev/null
expect "apply-style-classes: mapped styles become classes" 0 "$(diff in/admin/style.html "$F/expected/style-classes.html" >/dev/null; echo $?)"

mkdir -p crlf/admin
printf '<div>\r\n<@span params='"'"'data-a="1"'"'"' />\r\n</div>\r\n' > crlf/admin/a.html
python3 "$C" --apply --macros macros crlf >/dev/null
expect "CRLF kept" "$(printf '<div>\r\n<@span params={"data-a": "1"} />\r\n</div>\r\n' | od -c)" "$(od -c < crlf/admin/a.html)"

exit $fail
