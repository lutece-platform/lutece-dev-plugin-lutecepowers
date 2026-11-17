#!/usr/bin/env bash
# Checks render-snapshots.sh on a minimal core and artefact: references written by --update, a raw comparison that
# sees escaping, the normalisations, accepted and refused differences, $markup, dskey and i18n, one template,
# --no-escape, a macro file declared with a leading slash, JavaScript escapes kept unless --loose-js.
set -u
. "$(dirname "$0")/../../tools/python.sh"
HERE=$(cd "$(dirname "$0")" && pwd)
SNAP="$HERE/../../tools/snapshots/render-snapshots.sh"
. "$(dirname "$0")/../../tools/portable.sh"
# The jar render-snapshots.sh takes: FREEMARKER_JAR, else the newest 2.3.x of ~/.m2. It renders at the 2.3.35 level,
# which an older jar does not know.
JAR=${FREEMARKER_JAR:-$(ls "$HOME"/.m2/repository/org/freemarker/freemarker/2.3.*/freemarker-2.3.*.jar 2>/dev/null \
    | grep -v sources | lp_version_sort | tail -1)}
[ -n "$JAR" ] && command -v javac >/dev/null || { echo "SKIP: no javac or no freemarker jar under ~/.m2"; exit 0; }
[ "$(printf '2.3.35\n%s\n' "$(basename "$JAR")" | lp_version_sort | head -1)" = 2.3.35 ] \
    || { echo "SKIP: $(basename "$JAR") is older than FreeMarker 2.3.35, the level the snapshots render at"; exit 0; }
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
expect() {
    local what=$1 want=$2 got=$3
    if [ "$want" = "$got" ]; then echo "  ok   $what"; else echo "  FAIL $what (expected $want, got $got)"; fail=1; fi
}
has() { grep -qF -- "$2" "$1" && echo yes || echo no; }
run() { bash "$SNAP" "$T/art" "$T/snap" --core "$T/core/webapp/WEB-INF/templates" "$@" > "$T/log" 2>&1; echo $?; }

C="$T/core/webapp/WEB-INF"
mkdir -p "$C/templates" "$C/conf" "$T/art/webapp/WEB-INF/templates/skin/plugins/demo" "$T/art/webapp/WEB-INF/plugins" "$T/art/webapp/WEB-INF/templates/skin/plugins/demo/macros" "$T/snap/models/skin/plugins/demo"
printf '<#macro cBox title><div title="${title}" class="box"><#nested></div></#macro>\n' > "$C/templates/commons_bs5_tabler.html"
printf '<plug-in><freemarker-macro-files></freemarker-macro-files></plug-in>\n' > "$C/conf/core.xml"
printf '<plug-in><freemarker-macro-files><freemarker-macro-file>skin/plugins/demo/macros/demo.html</freemarker-macro-file></freemarker-macro-files></plug-in>\n' > "$T/art/webapp/WEB-INF/plugins/demo.xml"
printf '<#macro demoBadge><span class="badge">demo</span></#macro>\n' > "$T/art/webapp/WEB-INF/templates/skin/plugins/demo/macros/demo.html"
V="$T/art/webapp/WEB-INF/templates/skin/plugins/demo/view.html"
printf '<@cBox title=item.title><p>${item.text}</p>${item.html}<@demoBadge/><em>${dskey("demo.key")}|${dskey("demo.none")}|${i18n("demo.label")}</em><input type="hidden" name="token" value="${token}"></@cBox>\n' > "$V"
M="$T/snap/models/skin/plugins/demo"
printf '{"item": {"title": "Hello", "text": "plain", "html": {"$markup": "<b>bold</b>"}}, "token": "abc123"}\n' > "$M/view.html.json"
printf '{"item": {"title": "\\"><x>", "text": "<i>x</i> & q", "html": {"$markup": "<b>bold</b>"}}, "token": "abc123"}\n' > "$M/view@hostile.html.json"
printf '{"dskey": {"demo.key": "from table"}, "i18n": {"demo.label": "Libellé"}}\n' > "$T/snap/messages.json"
R="$T/snap/ref/skin/plugins/demo"

expect "update writes the references" 0 "$(run --update)"
expect "the core macro renders" yes "$(has "$R/view.html" '<div title="Hello" class="box">')"
expect "the descriptor macro file is auto-included" yes "$(has "$R/view.html" '<span class="badge">demo</span>')"
expect "\$markup prints unescaped" yes "$(has "$R/view.html" '<b>bold</b>')"
expect "dskey and i18n read the table, a missing datastore key is DS Value Missing" yes "$(has "$R/view.html" '<em>from table|DS Value Missing|Libellé</em>')"
expect "a hostile value is escaped" yes "$(has "$R/view@hostile.html" '<p>&lt;i&gt;x&lt;/i&gt; &amp; q</p>')"
expect "unchanged output: no difference" 0 "$(run)"
expect "summary counts the same cases" yes "$(has "$T/log" 'same=2')"

printf '{"item": {"title": "Hello", "text": "plain", "html": {"$markup": "<b>bold</b>"}}, "token": "f00d"}\n' > "$M/view.html.json"
printf '<@cBox title=item.title><p>${item.text}</p>\n  ${item.html}<@demoBadge/><em>${dskey("demo.key")}|${dskey("demo.none")}|${i18n("demo.label")}</em><input value="${token}" name="token" type="hidden"></@cBox>\n' > "$V"
expect "attribute order, white space and the CSRF token are normalised" 0 "$(run)"

sed -i 's/${item.text}/${item.text?no_esc}/' "$V"
expect "an escaping bypass is a refused difference" 1 "$(run)"
expect "the clean model does not see it" yes "$(has "$T/log" 'SAME     skin/plugins/demo/view.html')"
D="$T/snap/out/diffs/skin/plugins/demo/view@hostile.html.diff"
expect "the diff compares raw HTML" yes "$(has "$D" '+<i>x</i>& q</p>')"

printf '# case [changed text] reason\nskin/plugins/demo/view@hostile.html [<p>] the text is markup on purpose\nskin/plugins/demo/view@hostile.html [q</p>] same change, its closing line\n' > "$T/snap/accepted-diffs.txt"
expect "a difference whose changed lines hold the accepted text is accepted" 0 "$(run)"
expect "summary counts the accepted case" yes "$(has "$T/log" 'accepted=1')"
printf 'skin/plugins/demo/view@hostile.html [<span>] another change\n' > "$T/snap/accepted-diffs.txt"
expect "an accepted text the changed lines lack does not cover them" 1 "$(run)"
printf 'skin/plugins/demo/view@hostile.html\n' > "$T/snap/accepted-diffs.txt"
expect "an accepted line without a reason is refused" 2 "$(run)"
expect "and says why" yes "$(has "$T/log" 'accepted-diffs.txt:1')"
printf 'skin/plugins/demo/view@hostile.html the whole case changes on purpose\n' > "$T/snap/accepted-diffs.txt"
expect "a whole case can be accepted" 0 "$(run)"

expect "a template given as a file renders its cases only" 0 "$(run "$V")"
expect "both of its cases" yes "$(has "$T/log" 'cases=2')"

sed -i 's/${item.text?no_esc}/${item.text}/' "$V"
rm "$T/snap/accepted-diffs.txt"
expect "--no-escape renders values as written" 1 "$(run --no-escape)"
expect "\$markup is a plain string without escaping" yes "$(has "$T/snap/out/render/skin/plugins/demo/view.html" '<b>bold</b>')"
expect "the hostile value is not escaped" yes "$(has "$T/snap/out/render/skin/plugins/demo/view@hostile.html" '<p><i>x</i> & q</p>')"

printf '<plug-in><freemarker-macro-files><freemarker-auto-include>/skin/plugins/demo/macros/slash.html</freemarker-auto-include></freemarker-macro-files></plug-in>\n' > "$T/art/webapp/WEB-INF/plugins/slash.xml"
printf '<#macro slashBadge><span class="slash">slash</span></#macro>\n' > "$T/art/webapp/WEB-INF/templates/skin/plugins/demo/macros/slash.html"
J="$T/art/webapp/WEB-INF/templates/skin/plugins/demo/js.html"
printf '<@slashBadge/><script>var t = '"'"'${text?no_esc}'"'"';</script>\n' > "$J"
printf '{"text": "it'"'"'s \\"q\\""}\n' > "$M/js.html.json"
expect "update writes the case of a template using a slash-declared macro" 0 "$(run --update "$J")"
expect "a macro file declared with a leading slash is auto-included" yes "$(has "$R/js.html" '<span class="slash">slash</span>')"
sed -i 's/${text?no_esc}/${text?js_string?no_esc}/' "$J"
expect "a ?js_string change is a difference" 1 "$(run "$J")"
expect "the diff keeps the JavaScript escapes" yes "$(has "$T/snap/out/diffs/skin/plugins/demo/js.html.diff" "+<script>var t = 'it\\'s \\\"q\\\"';</script>")"
expect "--loose-js drops them" 0 "$(run --loose-js "$J")"

printf '{"token": "x"}\n' > "$M/view.html.json"
run > /dev/null
expect "a missing name is a rendering error, recorded without positions" yes "$(has "$T/snap/out/render/skin/plugins/demo/view.html" '!! InvalidReferenceException: The following has evaluated to null or missing')"
expect "the error positions are normalised" no "$(has "$T/snap/out/render/skin/plugins/demo/view.html" 'column')"

printf '{"item": {"title": "Hello", "text": "plain", "html": {"$markup": "<b>bold</b>"}}, "token": "abc123"}\n' > "$M/view.html.json"
sed -i 's|<@demoBadge/>|<@demoBadge/><img src="x.png">|' "$V"
run --update --vnu > /dev/null
if grep -q "VNU skipped" "$T/log"; then
    echo "  skip vnu: $(grep "VNU skipped" "$T/log")"
else
    expect "the vnu baseline holds the existing errors" yes "$(has "$T/snap/vnu-baseline.txt" 'skin/plugins/demo/view.html	An “img” element must have an “alt” attribute')"
    expect "an existing vnu error passes" 0 "$(run --vnu)"
    sed -i 's|<@demoBadge/>|<@demoBadge/><span id="d"></span><span id="d"></span>|' "$V"
    run --update > /dev/null
    expect "a new vnu error fails" 1 "$(run --vnu)"
    expect "and is named" yes "$(has "$T/log" 'VNU-NEW  skin/plugins/demo/view.html  Duplicate ID “d”.')"
    # a variant written after the extension (view.html@late) is validated too
    printf '{"item": {"title": "Late", "text": "plain", "html": {"$markup": "<b>bold</b>"}}, "token": "abc123"}\n' > "$M/view.html@late.json"
    run --update > /dev/null
    run --vnu > /dev/null
    expect "a variant after the extension is validated by vnu" yes "$(has "$T/log" 'VNU-NEW  skin/plugins/demo/view.html@late  Duplicate ID “d”.')"
fi

[ $fail -eq 0 ] && echo "PASS: render-snapshots.sh" || echo "FAIL: render-snapshots.sh"
exit $fail
