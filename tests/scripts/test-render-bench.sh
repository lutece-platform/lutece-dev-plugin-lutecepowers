#!/usr/bin/env bash
# Checks the exact counters of render-bench.sh counts on a small templates set: two auto-includes, an #include in each
# of an auto-include and the template, two .get_optional_template (one missing), dskey; then the CSV line and a
# variant. No timing is measured.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
BENCH="$HERE/../../tools/render-bench.sh"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
expect() {
    local what=$1 want=$2 got=$3
    if [ "$want" = "$got" ]; then echo "  ok   $what"; else echo "  FAIL $what (expected $want, got $got)"; fail=1; fi
}
field() { grep "phase=$1 " "$T/out" | grep "variant=${3:-base} " | grep -o " $2=[^ ]*" | cut -d= -f2; }

mkdir -p "$T/tpl/inc"
printf '<#macro hello>Hello</#macro><#include "inc/part.ftl">' > "$T/tpl/a.html"
printf '<#assign missing = .get_optional_template( "inc/missing.ftl" )><#assign o = .get_optional_template( "inc/opt.ftl" )><#if o.exists><@o.include /></#if>' > "$T/tpl/b.html"
printf '<#assign part = 1>' > "$T/tpl/inc/part.ftl"
printf '<#assign opt = dskey( "k" )>' > "$T/tpl/inc/opt.ftl"
printf '<#include "inc/part.ftl"><@hello/> ${opt} ${name}' > "$T/tpl/main.html"
printf 'k=v\n' > "$T/ds.properties"
printf '{"name": "mini", "steps": [ { "template": "main.html", "model": { "name": "x" }, "repeat": 2 } ]}\n' > "$T/mini.json"

bash "$BENCH" counts --templates "$T/tpl" --plugin-includes a.html --commons-includes b.html --datastore "$T/ds.properties" \
    --csv "$T/out.csv" --dump "$T/dump" "$T/mini.json" > "$T/out" 2>&1
if grep -q "RENDER-BENCH skipped" "$T/out"; then
    echo "SKIP: $(grep 'RENDER-BENCH skipped' "$T/out")"
    exit 0
fi
expect "cold: 7 consultations per process" 14 "$(field cold getTemplate)"
expect "cold: 6 distinct templates looked up once" 6 "$(field cold loaderFind)"
expect "cold: the missing one not found" 1 "$(field cold loaderMissed)"
expect "cold: 5 templates parsed" 5 "$(field cold parsed)"
expect "warm: 2 auto-includes per process" 4 "$(field warm autoInclude)"
expect "warm: 2 #include per process" 4 "$(field warm include)"
expect "warm: 2 .get_optional_template per process" 4 "$(field warm optional)"
expect "warm: the missing optional served from the cache" 2 "$(field warm negative)"
expect "warm: no loader lookup" 0 "$(field warm loaderFind)"
expect "stale: every consultation looks up" 14 "$(field stale loaderFind)"
expect "stale: freshness checks of the found ones" 12 "$(field stale lastModified)"
expect "stale: nothing parsed again" 0 "$(field stale parsed)"
expect "dskey: one call per process" 2 "$(field warm dskey)"
expect "output of a process" "Hello v x" "$(cat "$T/dump/mini-01.html")"
expect "CSV: header and one counts line" 2 "$(wc -l < "$T/out.csv" | tr -d ' ')"
expect "CSV: consultations and includes per process" "counts,,,,,7,4" "$(tail -1 "$T/out.csv" | cut -d, -f9-15)"

bash "$BENCH" counts --templates "$T/tpl" --plugin-includes a.html --commons-includes b.html --datastore "$T/ds.properties" \
    --variant A: --variant B:ici=2.3.34 "$T/mini.json" > "$T/out" 2>&1
expect "variant B: incompatible_improvements applied" 2.3.34 "$(field warm ici B)"
expect "variant B: same output as A" "$(field warm sha256 A)" "$(field warm sha256 B)"

[ $fail -eq 0 ] && echo "PASS: render-bench counters" || { echo "FAIL: render-bench counters"; cat "$T/out"; exit 1; }
