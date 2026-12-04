#!/usr/bin/env bash
# Checks the render-snapshots PostToolUse hook: off without LUTECEPOWERS_SNAPSHOTS, silent when the rendering matches,
# an unaccepted difference handed back (exit 2), an accepted one silent, the cases of an including template and of a
# declared macro file rendered, a prepare.sh run, a missing prerequisite noted once without rendering, and the Cursor
# output shape.
set -u
. "$(dirname "$0")/../../tools/python.sh"
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT="$HERE/../.."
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
export TMPDIR="$T/tmp" LUTECE_CORE_TEMPLATES="$T/core/webapp/WEB-INF/templates"
unset LUTECE_CORE_CLASSES LUTECEPOWERS_SNAPSHOTS
mkdir -p "$TMPDIR"
fail=0
check() { if eval "$2"; then :; else echo "FAIL: $1"; fail=1; fi; }
run() { printf '{"session_id":"%s","tool_name":"Edit","tool_input":{"file_path":"%s"}}' "${3:-s1}" "$2" | env $1 CLAUDE_PLUGIN_ROOT="$ROOT" bash "$ROOT/hooks/render-snapshots" >"$T/out" 2>"$T/err"; echo $?; }

C="$T/core/webapp/WEB-INF"
A="$T/ws/plugin-demo"
W="$A/webapp/WEB-INF/templates/skin/plugins/demo"
S="$T/snap/plugin-demo"
mkdir -p "$C/templates" "$C/conf" "$W/macros" "$A/webapp/WEB-INF/plugins" "$S/models/skin/plugins/demo"
printf '<#macro cBox title><div title="${title}" class="box"><#nested></div></#macro>\n' > "$C/templates/commons_bs5_tabler.html"
printf '<plug-in><freemarker-macro-files></freemarker-macro-files></plug-in>\n' > "$C/conf/core.xml"
printf '<project><parent><artifactId>lutece-global-pom</artifactId></parent><artifactId>plugin-demo</artifactId></project>\n' > "$A/pom.xml"
printf '<plug-in><freemarker-macro-files><freemarker-macro-file>skin/plugins/demo/macros/demo.html</freemarker-macro-file></freemarker-macro-files></plug-in>\n' > "$A/webapp/WEB-INF/plugins/demo.xml"
printf '<#macro demoBadge><span class="badge">demo</span></#macro>\n' > "$W/macros/demo.html"
printf '<@cBox title=item.title><p>${item.text}</p><@demoBadge/></@cBox>\n' > "$W/view.html"
printf '<#include "/skin/plugins/demo/part.html"/>\n' > "$W/page.html"
printf '<b>${item.text}</b>\n' > "$W/part.html"
printf '<i>no case</i>\n' > "$W/alone.html"
printf '{"item": {"title": "Hello", "text": "<x>"}}\n' > "$S/models/skin/plugins/demo/view@hostile.html.json"
printf '{"item": {"text": "<y>"}}\n' > "$S/models/skin/plugins/demo/page.html.json"
bash "$ROOT/tools/snapshots/render-snapshots.sh" "$A" "$S" --update >"$T/update.log" 2>&1 || { cat "$T/update.log"; exit 1; }
ON="LUTECEPOWERS_SNAPSHOTS=$T/snap"

sed -i 's/${item.text}/${item.text?no_esc}/' "$W/view.html"
check "off without LUTECEPOWERS_SNAPSHOTS" '[ "$(run "" "$W/view.html")" = 0 ] && [ ! -s "$T/err" ] && [ ! -s "$T/out" ] && [ ! -d "$TMPDIR/lutecepowers-snapshots" ]'
check "an unaccepted difference is handed back (exit 2)" '[ "$(run "$ON" "$W/view.html")" = 2 ] && grep -q "DIFF *skin/plugins/demo/view@hostile.html" "$T/err" && grep -q "accepted-diffs.txt" "$T/err"'
check "the diff file it names exists" 'f=$(grep -o "diff: .*" "$T/err" | cut -c7-); [ -f "$f" ]'
check "only the cases of the edited template render" 'grep -q "cases=1 " "$TMPDIR/lutecepowers-snapshots/plugin-demo/run.log"'
printf 'skin/plugins/demo/view@hostile.html the text is markup on purpose\n' > "$S/accepted-diffs.txt"
check "an accepted difference is silent" '[ "$(run "$ON" "$W/view.html")" = 0 ] && [ ! -s "$T/err" ] && [ ! -s "$T/out" ]'
rm "$S/accepted-diffs.txt"; sed -i 's/${item.text?no_esc}/${item.text}/' "$W/view.html"
check "an unchanged rendering is silent" '[ "$(run "$ON" "$W/view.html")" = 0 ] && [ ! -s "$T/err" ] && [ ! -s "$T/out" ]'
check "a template without case is silent" '[ "$(run "$ON" "$W/alone.html")" = 0 ] && [ ! -s "$T/err" ] && [ ! -s "$T/out" ]'

sed -i 's/${item.text}/${item.text?no_esc}/' "$W/part.html"
check "an included template renders the cases of its includer" '[ "$(run "$ON" "$W/part.html")" = 2 ] && grep -q "skin/plugins/demo/page.html" "$T/err" && ! grep -q "view@hostile" "$T/err"'
sed -i 's/${item.text?no_esc}/${item.text}/' "$W/part.html"
printf '<#macro demoBadge><span class="badge">changed</span></#macro>\n' > "$W/macros/demo.html"
check "a declared macro file renders every case" '[ "$(run "$ON" "$W/macros/demo.html")" = 2 ] && grep -q "view@hostile.html" "$T/err" && grep -q "cases=2 " "$TMPDIR/lutecepowers-snapshots/plugin-demo/run.log"'
printf '<#macro demoBadge><span class="badge">demo</span></#macro>\n' > "$W/macros/demo.html"

mkdir -p "$T/ws/plugin-other/webapp/WEB-INF/templates"
printf '<project><artifactId>plugin-other</artifactId></project>\n' > "$T/ws/plugin-other/pom.xml"
printf 'x\n' > "$T/ws/plugin-other/webapp/WEB-INF/templates/a.html"
check "a project without snapshots is silent" '[ "$(run "$ON" "$T/ws/plugin-other/webapp/WEB-INF/templates/a.html")" = 0 ] && [ ! -s "$T/err" ] && [ ! -s "$T/out" ]'
check "a file outside the templates is silent" '[ "$(run "$ON" "$A/pom.xml")" = 0 ] && [ ! -s "$T/err" ] && [ ! -s "$T/out" ]'

printf 'set -euo pipefail\nsrc=$1; out=$2\nrm -rf "$out"; mkdir -p "$out/webapp/WEB-INF"\ncp -r "$src/webapp/WEB-INF/templates" "$src/webapp/WEB-INF/plugins" "$out/webapp/WEB-INF/"\nsed -i "s/<p>/<p class=\\"prepared\\">/" "$out/webapp/WEB-INF/templates/skin/plugins/demo/view.html"\n' > "$S/prepare.sh"
check "a prepare.sh output is what renders" '[ "$(run "$ON" "$W/view.html")" = 2 ] && grep -q "prepared" "$TMPDIR"/lutecepowers-snapshots/plugin-demo/run/diffs/skin/plugins/demo/view@hostile.html.diff'
printf 'set -euo pipefail\nsrc=$1; other=$2; out=$3\n' > "$S/prepare.sh"
check "a prepare.sh needing more than the checkout is a note" '[ "$(run "$ON" "$W/view.html" s2)" = 0 ] && grep -q "additionalContext" "$T/out" && grep -q "prepare.sh" "$T/out" && [ ! -s "$T/err" ]'
check "the note comes once per session" '[ "$(run "$ON" "$W/view.html" s2)" = 0 ] && [ ! -s "$T/out" ]'
rm "$S/prepare.sh"
check "a core not compiled is a note, nothing renders" 'rm -rf "$TMPDIR/lutecepowers-snapshots"; [ "$(run "$ON LUTECE_CORE_CLASSES=$T/none" "$W/view.html" s3)" = 0 ] && grep -q "not compiled" "$T/out" && [ ! -e "$TMPDIR/lutecepowers-snapshots/plugin-demo/run.log" ]'
check "missing core templates are a note" '[ "$(run "$ON LUTECE_CORE_TEMPLATES=$T/none" "$W/view.html" s4)" = 0 ] && grep -q "no core templates" "$T/out"'
# Cursor (postToolUse): the edited file is read from tool_input, a difference and a note both come back as
# additional_context, exit 0.
cursor() { printf '{"conversation_id":"%s","tool_name":"%s","tool_input":{"%s":"%s"}}' "${4:-c1}" "$2" "$3" "$5" | env $1 bash "$ROOT/hooks/render-snapshots" cursor >"$T/out" 2>"$T/err"; echo $?; }
sed -i 's/${item.text}/${item.text?no_esc}/' "$W/view.html"
check "Cursor: a difference is additional_context, exit 0" '[ "$(cursor "$ON" Write file_path c1 "$W/view.html")" = 0 ] && python3 -c "import json,sys; d=json.load(open(sys.argv[1])); assert \"view@hostile\" in d[\"additional_context\"]" "$T/out" && [ ! -s "$T/err" ]'
check "Cursor: the file named by path is read too" '[ "$(cursor "$ON" Edit path c1 "$W/view.html")" = 0 ] && grep -q "additional_context" "$T/out"'
check "Cursor: a shell command is silent" '[ "$(printf "{\"tool_name\":\"Shell\",\"tool_input\":{\"command\":\"ls\"}}" | env $ON bash "$ROOT/hooks/render-snapshots" cursor >"$T/out" 2>"$T/err"; echo $?)" = 0 ] && [ ! -s "$T/out" ] && [ ! -s "$T/err" ]'
sed -i 's/${item.text?no_esc}/${item.text}/' "$W/view.html"
check "Cursor: a note is additional_context" '[ "$(cursor "$ON LUTECE_CORE_TEMPLATES=$T/none" Write file_path c2 "$W/view.html")" = 0 ] && grep -q "\"additional_context\"" "$T/out" && ! grep -q hookSpecificOutput "$T/out"'
check "Cursor declares the hook on postToolUse" 'python3 -c "import json,sys; h=json.load(open(sys.argv[1]))[\"hooks\"][\"postToolUse\"]; assert any(\"render-snapshots cursor\" in x[\"command\"] for x in h)" "$ROOT/hooks/hooks-cursor.json"'
if [ $fail = 0 ]; then echo "PASS: render-snapshots hook is opt-in, silent on a matching rendering, hands back unaccepted differences"; else exit 1; fi
