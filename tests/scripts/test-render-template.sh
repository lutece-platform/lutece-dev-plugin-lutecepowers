#!/usr/bin/env bash
# Checks that render-template.sh renders with HTML auto-escaping against core templates that rely on it (lutece-core
# 8.1), a {"$markup": …} value unescaped, and without auto-escaping against core templates that do not (8.0).
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
ls "$HOME"/.m2*/repository/org/freemarker/freemarker/2.3.3[5-9]/freemarker-*.jar >/dev/null 2>&1 && command -v javac >/dev/null \
    || { echo "SKIP: no freemarker 2.3.35 jar or javac"; exit 0; }
mkdir -p "$T/p/webapp/WEB-INF/templates/admin/plugins/x" "$T/p/.migration/render"
echo '<p>${v}</p>${m}' > "$T/p/webapp/WEB-INF/templates/admin/plugins/x/a.html"
echo '{"v": "<b>x</b>", "m": {"$markup": "<i>y</i>"}}' > "$T/p/.migration/render/admin_plugins_x_a.html.json"
OUT="$T/p/.migration/render/admin_plugins_x_a.html"
for v in 80 81; do mkdir -p "$T/core$v/admin/themes/tabler" "$T/core$v/skin/themes/macros"; done
echo '<#macro m x>${x?no_esc}</#macro>' > "$T/core81/admin/themes/tabler/m.ftl"
LUTECE_CORE_TEMPLATES="$T/core81" bash "$HERE/../../tools/render-template.sh" "$T/p" admin/plugins/x/a.html >/dev/null 2>&1
if ! grep -qF '<p>&lt;b&gt;x&lt;/b&gt;</p><i>y</i>' "$OUT"; then echo "FAIL: not rendered with auto-escaping against 8.1 core templates"; cat "$OUT"; exit 1; fi
LUTECE_CORE_TEMPLATES="$T/core80" bash "$HERE/../../tools/render-template.sh" "$T/p" admin/plugins/x/a.html >/dev/null 2>&1
if ! grep -qF '<p><b>x</b></p>' "$OUT"; then echo "FAIL: rendered with auto-escaping against 8.0 core templates"; cat "$OUT"; exit 1; fi
echo "PASS: render-template follows the escaping of the core templates it reads, markup values kept"
