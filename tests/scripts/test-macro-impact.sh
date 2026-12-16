#!/usr/bin/env bash
# Checks macro-impact.py on a small plugin and a stand-in coverage index: a service method reaches the action of the
# controller that calls it and the view whose form posts that action; a comment changes nothing; a template reaches its
# view, an i18n key the action citing it; a pom change or a class nothing reaches falls back to the whole plugin, never
# to zero; --head reads the tree of that commit; the selected tests are the ones through those screens.
set -u
. "$(dirname "$0")/../../tools/python.sh"
I="$(cd "$(dirname "$0")" && pwd)/../../skills/lutece-e2e/tools/macro-impact.py"
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
check() { if eval "$2"; then :; else echo "FAIL: $1"; fail=1; fi; }
P="$T/plugin"; R="$T/e2e"
J="$P/src/java/fr/paris/lutece/plugins/demo"
mkdir -p "$J/web" "$J/service" "$J/resources" "$P/webapp/WEB-INF/plugins" "$P/webapp/WEB-INF/templates/admin/plugins/demo" \
         "$R/lutece-e2e-tests/scripts"
printf '<project><parent><artifactId>lutece-global-pom</artifactId></parent><artifactId>plugin-demo</artifactId><version>1.0</version></project>\n' > "$P/pom.xml"
printf '<plug-in><name>demo</name></plug-in>\n' > "$P/webapp/WEB-INF/plugins/demo.xml"
cat > "$J/web/DemoJspBean.java" <<'EOF'
package fr.paris.lutece.plugins.demo.web;

import fr.paris.lutece.plugins.demo.service.ThingService;
import fr.paris.lutece.portal.util.mvc.admin.annotations.Controller;
import fr.paris.lutece.portal.util.mvc.commons.annotations.Action;
import fr.paris.lutece.portal.util.mvc.commons.annotations.View;

@Controller( controllerJsp = "ManageDemo.jsp", controllerPath = "jsp/admin/plugins/demo/", right = "DEMO_MANAGEMENT" )
public class DemoJspBean extends MVCAdminJspBean
{
    private static final String TEMPLATE_MANAGE = "/admin/plugins/demo/manage_things.html";
    private static final String TEMPLATE_CREATE = "/admin/plugins/demo/create_thing.html";
    private static final String MESSAGE_EMPTY = "demo.error.empty";
    private static final String VIEW_MANAGE = "manageThings";

    @View( value = VIEW_MANAGE, defaultView = true )
    public String getManage( HttpServletRequest request )
    {
        return getPage( "", TEMPLATE_MANAGE, null );
    }

    @View( "createThing" )
    public String getCreate( HttpServletRequest request )
    {
        return getPage( "", TEMPLATE_CREATE, null );
    }

    @Action( "createThing" )
    public String doCreate( HttpServletRequest request )
    {
        if ( request.getParameter( "name" ) == null )
        {
            addError( MESSAGE_EMPTY, getLocale( ) );
        }
        ThingService.save( request.getParameter( "name" ) );
        return redirectView( request, VIEW_MANAGE );
    }
}
EOF
cat > "$J/service/ThingService.java" <<'EOF'
package fr.paris.lutece.plugins.demo.service;

public class ThingService
{
    public static void save( String name )
    {
        normalize( name );
    }

    private static String normalize( String name )
    {
        return name.trim( );
    }
}
EOF
cat > "$J/service/Orphan.java" <<'EOF'
package fr.paris.lutece.plugins.demo.service;

public class Orphan
{
    public int value( )
    {
        return 1;
    }
}
EOF
printf '<@tform action="jsp/admin/plugins/demo/ManageDemo.jsp"><button name="action_createThing">OK</button></@tform>\n' \
    > "$P/webapp/WEB-INF/templates/admin/plugins/demo/create_thing.html"
printf '<table></table>\n' > "$P/webapp/WEB-INF/templates/admin/plugins/demo/manage_things.html"
printf 'error.empty=Empty\n' > "$J/resources/demo_messages.properties"
cat > "$R/lutece-e2e-tests/scripts/coverage-index.py" <<'EOF'
import json, sys
out = sys.argv[sys.argv.index("--out") + 1]
tests = {"CreateSuite#create": ["demo:action=createThing", "demo:view=createThing"],
         "ListSuite#list": ["demo:ManageDemo.jsp", "demo:view=manageThings"],
         "OtherSuite#other": ["other:page=other"]}
json.dump({"commit": "0" * 40, "tests": {t: {"kind": "suite", "fqcn": "x." + t.split("#")[0], "screens": s}
                                        for t, s in tests.items()},
           "screens": {k: {} for s in tests.values() for k in s}}, open(out, "w"))
EOF
git -C "$P" init -q && git -C "$P" add -A && git -C "$P" -c user.name=t -c user.email=t@t commit -qm base
run() { python3 "$I" "$P" --macro-repo "$R" --base HEAD --json "$@"; }
sel() { run "$@" | python3 -c 'import json,sys; r=json.load(sys.stdin); print(" ".join(sorted(r["tests"])), "|", " ".join(sorted(r["keys"])))'; }
edit() { git -C "$P" checkout -q -- .; python3 - "$@" <<'PY'
import sys, pathlib
p = pathlib.Path(sys.argv[1]); p.write_text(p.read_text().replace(sys.argv[2], sys.argv[3], 1))
PY
}

edit "$J/service/ThingService.java" "name.trim( )" "name.strip( )"
out=$(sel); check "a service method reaches the action calling it and the view of its form: $out" \
    '[ "$out" = "CreateSuite#create | demo:action=createThing demo:view=createThing" ]'
edit "$J/web/DemoJspBean.java" "public class DemoJspBean" "// a comment
public class DemoJspBean"
out=$(sel); check "a comment changes nothing: $out" '[ "$out" = " | " ]'
edit "$P/webapp/WEB-INF/templates/admin/plugins/demo/create_thing.html" "OK" "Save"
out=$(sel); check "a template reaches the view rendering it: $out" '[ "$out" = "CreateSuite#create | demo:view=createThing" ]'
edit "$J/resources/demo_messages.properties" "Empty" "Required"
out=$(sel); check "an i18n key reaches the action citing it: $out" \
    '[ "$out" = "CreateSuite#create | demo:action=createThing demo:view=createThing" ]'
edit "$P/pom.xml" "<version>1.0</version>" "<version>1.1</version>"
out=$(sel); check "a pom change falls back to the whole plugin: $out" '[ "$out" = "CreateSuite#create ListSuite#list | demo:*" ]'
edit "$J/service/Orphan.java" "return 1;" "return 2;"
out=$(sel); check "a class nothing reaches falls back to the whole plugin: $out" '[ "$out" = "CreateSuite#create ListSuite#list | demo:*" ]'
edit "$J/service/ThingService.java" "name.trim( )" "name.strip( )"
git -C "$P" -c user.name=t -c user.email=t@t commit -qam change; git -C "$P" checkout -q HEAD~1
out=$(sel --base HEAD --head "$(git -C "$P" rev-parse HEAD@{1})" 2>/dev/null || true)
check "--head reads the committed change, not the checkout: $out" \
    '[ "$out" = "CreateSuite#create | demo:action=createThing demo:view=createThing" ]'
if [ $fail = 0 ]; then echo "PASS: macro-impact traces services, templates and i18n to screens, ignores comments, falls back to the whole plugin, never to zero"; else exit 1; fi
