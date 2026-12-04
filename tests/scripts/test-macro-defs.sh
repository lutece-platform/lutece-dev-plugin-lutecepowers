#!/usr/bin/env bash
# Checks the macro definitions pass (tools/autoescape/macro_defs.py) on tests/fixtures/macro-defs: signatures,
# attribute writes, attrs in calls and documentation become the params map, string uses are refused and left as they
# were, the dry run writes nothing, a second run changes nothing, and CRLF line endings survive.
set -u
. "$(dirname "$0")/../../tools/python.sh"
HERE=$(cd "$(dirname "$0")" && pwd)
C="$HERE/../../tools/autoescape/macro_defs.py"
F="$HERE/../fixtures/macro-defs"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
expect() {
    local what=$1 want=$2 got=$3
    if [ "$want" = "$got" ]; then echo "  ok   $what"; else echo "  FAIL $what (expected $want, got $got)"; fail=1; fi
}

cp -r "$F/in" "$T/"
cd "$T" || exit 1
python3 "$C" in >/dev/null
expect "dry run writes nothing" 0 "$(diff -r in "$F/in" >/dev/null; echo $?)"
J=$(python3 "$C" --json in)
count() { echo "$J" | python3 -c "import json,sys; print(sum(1 for r in json.load(sys.stdin)['records'] if $1))"; }
expect "string concatenation of params refused" 1 "$(count "r['macro'] == 'badge' and r['name'] == 'params'")"
expect "sub-parameter written in a value refused" 1 "$(count "r['macro'] == 'badge' and r['name'] == 'badgeParams'")"
expect "attrs read by the body refused" 1 "$(count "r['macro'] == 'list' and r['status'] == 'refused'")"
expect "attrs=attrs beside another params warned" 1 "$(count "r['status'] == 'warn' and 'attrs=attrs' in r['context']")"
expect "an attrs expression left in a call warned" 1 "$(count "r['status'] == 'warn' and 'attrs left' in r['context']")"
python3 "$C" --apply in >/dev/null
expect "apply: macros.ftl" 0 "$(diff in/macros.ftl "$F/expected/macros.ftl" >/dev/null; echo $?)"
expect "second run writes nothing" "files-written=0" "$(python3 "$C" --apply in | grep -o 'files-written=[0-9]*')"
expect "--exclude leaves a file out" "files=0" "$(python3 "$C" --exclude '*/macros.ftl' in | grep -o 'files=[0-9]*')"

mkdir -p crlf
printf '<#macro m params=%s>\r\n<p ${params?no_esc}></p>\r\n</#macro>\r\n' "''" > crlf/a.ftl
python3 "$C" --apply crlf >/dev/null
expect "CRLF kept" "$(printf '<#macro m params={}>\r\n<p${htmlAttributes(params)}></p>\r\n</#macro>\r\n' | od -c)" "$(od -c < crlf/a.ftl)"

exit $fail
