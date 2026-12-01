#!/usr/bin/env python3
"""scan-template-design.py — design smells in Lutece 8 templates that are already written with macros.

Usage: scan-template-design.py [project_root] [--json] [--flat] [--warn-only] [--explode]
       LUTECE_EXPLODE=1 scan-template-design.py ...    same as --explode
       LUTECE_CORE_TEMPLATES=<dir>/WEB-INF/templates scan-template-design.py ...    core macros from that webapp

Reads webapp/WEB-INF/templates/{admin,skin} and src/sql, classifies every template (list, form, page,
fragment, email, fo) and reports the house rules a syntactically valid template can still break.
Macro names, macro signatures and Tabler icon names are read, in this order, from LUTECE_CORE_TEMPLATES, the
**assembled webapp** already under target/ (`ensure-exploded.sh` writes it: the core, every declared dependency and
the project, at the versions this project really resolves), the project itself when it ships both macro families
(the core), else the reference clone (~/.lutece-references/lutece-core), which can be another version of the core:
say so in the report.
The scan is read-only: it never runs Maven. `--explode` (or LUTECE_EXPLODE=1) assembles a project that has no
assembly first (`ensure-exploded.sh`, `mvn lutece:exploded-lite`, a heavy job that writes target/) and stops with
exit 2 when it cannot. A check whose source is missing is skipped and named on stderr ("INFO skipped ...").
`--no-exploded` is accepted and changes nothing (it was the opt-out when the scan assembled by default).
A project with neither webapp/ nor src/sql (a jar library) has nothing to scan: the scan says it is not applicable.
Report on stdout: human text by default, JSON with --json, one line per finding with --flat; only what was asked
for, so the output can be redirected to a file. Progress and diagnostics go to stderr. Exit code 0 when the scan
ran, 2 when it could not (--explode and the project would not assemble): a caller must tell "nothing found" from
"not checked".

WARN = fix it or justify it in the report.  INFO = judgment call, decide and say why.

Back-office (templates/admin)
  TD01 WARN  entity rows with edit/delete actions rendered in a @table          -> @manageFeature
  TD02 WARN  list rendering rows over a model variable, no @empty in the file   -> empty state (INFO in a fragment)
  TD04 WARN  @checkBox without orientation='switch'
  TD05 INFO  @box whose body is only a @tform / @table / @manageFeature         -> boxed=true, no box
  TD09 WARN  raw HTML tag where a macro exists
  TD10 INFO  e-mail body template (<html> root, @portal_url@, mail-client markup), out of scope
  TD40 INFO  e-mail body carrying the @cTpl theme-override hook (a mail body is not a site page)
  TD11 INFO  @box + @tform without @pageContainer: full page or fragment?
  TD12 WARN  jQuery call and no library-theme-jquery in pom.xml: no theme loads jQuery (INFO when declared).
             Also checked in the .js files under WEB-INF/templates: AppTemplateService renders those too
  TD13 INFO  icon-only button (hideTitle=['all']) without title
  TD14 WARN  btn-<color> in class: renders two colour classes (default color='primary') -> color='<color>'
  TD15 INFO  href='javascript:...' on a button                                  -> disabled button
Front-office (templates/skin)
  TD21 WARN  back-office macro in a skin template (resolves only because admin commons are auto-included)
  TD22 WARN  raw HTML tag where a c* macro exists
  TD23 INFO  skin page without <@cTpl> (a fragment needs neither cTpl nor cContainer)
  TD24 WARN  @cBtn class starting with 'btn'                                    -> class='primary' (the macro prefixes btn btn-)
  TD25 WARN  @cCol class whose first token is a number                         -> cols='12 col-md-6'
  TD27 INFO  @cAlert with a nested body and no title=                            -> title= is the main message
  TD28 INFO  raw <a>/<ul>/<li>/<div>/<span>/<img>/<hN>/<p> in a skin template     -> cLink/chList/chItem/cBlock/cInline/cImg/cTitle/cText
  TD29 INFO  @cTitle level=1 in a plugin page                                    -> level=2 (the h1 is the frameset's)
  TD31 INFO  hand-rolled password field (toggler, generator, cProgress)          -> @cInputPassword passwordMeter=true
  TD33 INFO  page template with @cTpl but no @cContainer                         -> cTpl > cContainer > cRow > cCol
  TD34 INFO  ?exists                                                              -> ?? or ?has_content
  TD37 INFO  @cBtn label='' self-closing (empty button)
Both sides
  TD06 INFO  raw & between URL parameters in href/action                         -> &amp;
  TD26 INFO  &gt; / &lt; inside a FreeMarker condition                          -> gt / lt
  TD16 WARN  argument a macro does not declare: the core macros collect it in `deprecated...` and print an HTML warning comment
  TD41 WARN  the same argument passed twice in one macro call: FreeMarker keeps the last value silently
  TD42 WARN  @checkBox orientation='switch' without value: the switch branch submits an empty string, not 'on'
  TD30 WARN  macro defined nowhere in the assembled webapp (INFO on the reference clone when a dependency is not cloned)
  TD32 WARN  icon name neither in tabler-icons.min.css nor an alias of the theme icon macro (BO icon.ftl aliases 40 FontAwesome names, FO cIcon none)
  TD35 WARN  stray text '" />' between tags (broken copy-paste)
  TD36 INFO  literal words in title=/label=/labelKey=/helpKey=/modalTitle=/home= or in a cTitle/cText/cInline body without #i18n{}
  TD43 WARN  a <script> looks up an element the template only emits under a condition: null, and the block dies
  TD44 WARN  link or form action to a jsp/ page the assembled webapp does not carry: a 404 on click
  TD48 WARN  offcanvas (@offcanvas, @cOffcanvas, class/data-bs-toggle offcanvas): content of the page -> @modal /
             @cModal, content loaded from another page (targetUrl, useIframe) -> a plain link to that page
  TD49 WARN  front-office form that is not a @cForm, or @cForm foValidation=false: no core form validation
  TD50 WARN  inline form (three fields or more side by side): type inline/flex, form-inline, d-flex, a row of 3+ field columns
  TD54 WARN  @select default_value=… with nested <@option>/<option>: the macro applies default_value to items= only, so
             the nested options ignore it and the first one is always selected -> mark the option selected
  TD55 INFO  @empty without subtitle on a page with no create action: it prints "Add a first element", wrong on a
             search, a selection list or a result page
  TD53 INFO  third-party bundle shipped under webapp/ (a .min.js, a *-bundle.js, or a .js over 100 KB), with the version
             its header gives: nothing updates it, compare it with the latest upstream release
  TD52 WARN  FreeMarker directive written inside a quoted macro argument (class='<#if …>…</#if>'): a string literal
             interpolates ${} but not <#…>, so the directive is printed verbatim -> compute it with <#assign> first
  TD58 WARN  a form spanning several @box whose submit button sits in the @boxFooter of one of them
  TD61 WARN  script or stylesheet (js/, css/, themes/, images/) the assembled webapp does not carry: a 404 on load
  TD63 WARN  text value (title, name, label, description, comment, message...) interpolated into a JS string literal
             without ?js_string: an apostrophe ends the string, the script dies, and the value is injected; on a
             project targeting lutece-core 8.1 (autoescape-target.py), also a ${x?js_string} of a script without
             ?no_esc: auto-escaping HTML-escapes it a second time -> ${x?js_string?no_esc}
  TD65 WARN  default value followed by an operator without parentheses (x!1 == 1, a && x!0 > 1): FreeMarker 2.3 gives
             the right side of ! a very low precedence, the expression reads x!(1 == 1) and fails at render time
  TD66 WARN  ?url or ?url_path without a charset: Lutece sets no url_escaping_charset, the page fails at render time
             -> ?url('UTF-8'), unless the template declares <#setting url_escaping_charset=...>
  TD68 WARN  a quoted argument to a core macro parameter the macro compares to a number (@input maxlength='${x}'):
             FreeMarker cannot compare a string with a number, the page fails -> x?number or a bare number
  TD69 WARN  a literal id (HTML attribute or macro id=) inside a <#list>: every item emits the same id
  TD70 WARN  a form (<form>, @tform, @cForm) opened inside another one: the browser drops the inner form and its fields
             post with the outer one
  TD71 WARN  back-office link to an @Action (href='…?action=…'): the plugin sends a mutation by GET, which carries no
             token; the core refuses it (403, 405 under lutece.mvc.action.getPolicy=refuse) -> a confirmation view
             (view=…) whose page posts the action
  TD72 WARN  a core macro called without an argument whose default is an i18n key the core bundles do not carry
             (cStepGroup, cStepContent labelAddIteration/labelDelIteration: #i18n{portal.portal.theme.*}): the
             control renders without a label -> pass the label
  TD73 WARN  the template's script looks up an id that only a back-office hidden @input without id carries, as its
             name: the macro emits no id for a hidden field (an FO @cInput does), the lookup returns null -> id='name'
  TD67 WARN  an id the template's script looks up is emitted twice (explicit, or defaulted to the name by @cInput,
             @cSelect, @input, @select; a back-office hidden @input gets none): getElementById returns the first one
  TD64 WARN  a date/time @input shares its id (explicit, or its name: @input and @select default the id to the name,
             a back-office hidden @input excepted) with another control of the template: the picker binds every match
  TD60 WARN  form control or button inside an HTML comment: FreeMarker renders it, the browser hides it
  TD59 WARN  @initEditor on a template with no rich textarea (richtext=true, class richtext, or a macro/include
             rendering one): TinyMCE loads for nothing and the core init fails on an empty selection
  TD57 WARN  a stylesheet the plugin descriptor loads on every page (admin-css-stylesheet, css-stylesheet) targets a bare
             element or a generic id (#id_form, #title, #scroll): it restyles the other plugins' screens
  TD56 WARN  cancel/back @aButton/@button (title labelCancel/labelBack, Annuler, Retour) without color='light': the macro
             defaults to primary, so it looks like the main action
  TD51 WARN  @button/@aButton color='default'/'secondary' (or @button cancel=true): the macro renders btn-default,
             which the assembled admin CSS does not define: an unstyled button -> color='light'
  TD47 WARN  Bootstrap 3/4, Font Awesome or Bootstrap Icons class (bi bi-*: the core dropped Bootstrap Icons, ti ti-*
             instead), or a data-toggle/-target/-dismiss attribute, that neither Bootstrap 5 nor the assembled theme CSS
             defines: the style, the glyph or the behaviour is silently lost
  TD46 WARN  a copy of jQuery or of a jQuery plugin shipped by the project (a page loading its own jquery*.js, a file
             under webapp/ named jquery*.js or defining $.fn.x)
  TD45 WARN  jQuery-era upload widget (jQuery File Upload, SWFUpload, plupload, Dropzone, uploadify), in a template or
             vendored under webapp/: the v8 upload component is plugin-asynchronousupload (Uppy, no jQuery)
  TD38 INFO  inline style= in params
  TD39 INFO  the same <#macro> defined in several templates                     -> one shared macro_<plugin>.html
SQL
  TD08 WARN  core_admin_right icon_url pointing to an image in an init/create script: adminHeader.ftl renders <i class="${iconUrl}">
             (upgrade scripts are skipped: an old one is superseded by a later one)
  TD62 WARN  genatt_entry_type icon_name neither a Tabler name nor an alias of the icon macro: an empty glyph
Not findings: ?c on ids (Lutece sets number_format 0.######), <@cTpl> before or after <#macro> (macros are hoisted).
"""
import glob
import json
import os
import re
import subprocess

import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from admin_rights import uncommented, updates  # noqa: E402
import template_rules  # noqa: E402

ADMIN = "webapp/WEB-INF/templates/admin"
SKIN = "webapp/WEB-INF/templates/skin"
SQL = "src/sql"
REFERENCES = os.path.expanduser("~/.lutece-references")
CORE = os.path.join(REFERENCES, "lutece-core")
BO_MACRO_DIR = os.path.join(CORE, "webapp/WEB-INF/templates/admin/themes/tabler")
FO_MACRO_DIR = os.path.join(CORE, "webapp/WEB-INF/templates/skin/themes/macros")
TABLER_CSS = template_rules.tabler_css(os.path.join(CORE, "webapp/themes"))

EMAIL_MARKERS = ("cellpadding=", "<!--[if mso", "x-apple-disable-message-reformatting", "email-container", "darkmode-bg", "@portal_url@")
INTERACTIVE = re.compile(r"<script\b|<form\b|<select\b|<input\b|<button\b", re.I)
SELF_JQUERY = re.compile(r"<script\b[^>]*\bsrc=['\"][^'\"]*jquery[-.]?(\d[\d.]*)?(\.min)?\.js", re.I)
RAW_BO_TAGS = ("option", "table", "form", "input", "select", "button", "textarea")
RAW_FO_TAGS = ("form", "input", "select", "option", "button", "table")
ROW_MARKERS = ("<@tr", "<tr", "<@manageFeatureItem", "<@li", "<li", "<@card", "<@row", "<@columns", "<@div")
ICON_ATTRS = ("buttonIcon", "btnIcon", "linkIcon", "tagIcon", "iconName", "actionIcon", "tabIcon", "iconTitle")
ACTION_ICONS = r"(buttonIcon|btnIcon)='(edit|pencil|trash)'"
CALL = re.compile(r"<@([A-Za-z_][A-Za-z0-9_.]*)((?:'[^']*'|\"[^\"]*\"|[^>'\"])*)/?>", re.S)
MACRO_DEF = re.compile(r"<#macro\s+([A-Za-z_][A-Za-z0-9_]*)((?:'[^']*'|\"[^\"]*\"|[^>'\"])*)>", re.S)


def read(path):
    """Return the file content, decoded leniently."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


def line_of(text, index):
    """Return the 1-based line number of a character offset."""
    return text.count("\n", 0, index) + 1


COMMENTED_CONTROL = re.compile(r"<@(?:cBtn|button|aButton|input|cInput|tform|cForm|select|cSelect|checkBox|cCheckbox|radio|cRadio)\b|<(?:button|input|select|form|textarea)\b")
"""A form control or button, macro or tag, as found inside an HTML comment by TD60."""


def strip_comments(text):
    """Blank FreeMarker and HTML comments while keeping offsets and line numbers."""
    def blank(match):
        return re.sub(r"[^\n]", " ", match.group(0))
    text = re.sub(r"<#--.*?-->", blank, text, flags=re.S)
    return re.sub(r"<!--.*?-->", blank, text, flags=re.S)


def block_depth(text, index):
    """How many <#if> or <#list> blocks are open at an offset: what conditions an element's presence in the output."""
    opened = len(re.findall(r"<#(?:if|list)\b", text[:index]))
    closed = len(re.findall(r"</#(?:if|list)>", text[:index]))
    return opened - closed


JS_TEXT_FIELD = re.compile(r"^(?!id[A-Z_])(?:(?:title|name|label|description|comment|message|text|address|subject|email|mail|login|cuid|guid|reference)|[a-z0-9]+(?:Title|Name|Label|Description|Comment|Message|Text|Address|Subject|Email|Mail|Login|Cuid|Guid|Reference))$")


DEFAULT_THEN_OPERATOR = re.compile(r"""[\w)\]]!(?!=)(?:\d+(?:\.\d+)?|'[^']*'|"[^"]*"|\[\]|\{\}|[A-Za-z_]\w*)\s*(?:==|!=|&&|\|\||<=|>=|[-+*/%<>]|\s(?:gt|gte|lt|lte)\b)""")
"""A default value followed by an operator without parentheses: FreeMarker 2.3 gives the right side of `!` a very low
precedence, so `x!1 == 1` reads `x!(1 == 1)` and `a && x!0 > 1` reads `a && x!(0 > 1)`."""


def default_precedence(text):
    """Line of each FreeMarker expression where a default value (x!d) is followed by an operator outside parentheses."""
    hits = []
    for region in re.finditer(r"\$\{[^}]*\}|<[#@][^>]*>", strip_scripts_js(text)):
        expr = re.sub(r"\s*/?>$", "", region.group(0)) if region.group(0).startswith("<") else region.group(0)
        for match in DEFAULT_THEN_OPERATOR.finditer(expr):
            hits.append(line_of(text, region.start() + match.start()))
    return hits


def strip_scripts_js(text):
    """Blank the JavaScript of inline scripts, keep the FreeMarker interpolations they carry, with offsets unchanged."""
    def blank(match):
        return re.sub(r"(\$\{[^}]*\})|[^\n]", lambda m: m.group(1) or " ", match.group(0))
    return re.sub(r"<script\b[^>]*>.*?</script>", blank, text, flags=re.S | re.I)


RAW_AMP = r"(href|action)='[^']*\?[^']*&(?!amp;|#)[a-z_]+="
PICKER_TYPES = re.compile(r"\btype='(date|time|datetime|daterange|datetimerange)'")
INLINE_SCRIPT = re.compile(r"<script\b(?![^>]*\bsrc\s*=)[^>]*>(.*?)</script>", re.S | re.I)


def bo_hidden(macro, attrs):
    """True for a back-office @input type='hidden' without id: the core emits no id for it, its name is not one."""
    return macro == "input" and re.search(r"\btype\s*=\s*'hidden'", attrs) and not re.search(r"\bid\s*=", attrs)


def picker_id_clashes(text):
    """(id, line) of each date/time @input whose id, explicit or defaulted from its name (a back-office hidden @input
    aside), another @input or @select of the template also carries: flatpickr('#id') binds every match."""
    seen = {}
    for m in re.finditer(r"<@(input|select)\b([^>]*)>", text):
        attrs = m.group(2)
        if re.search(r"\btype='(radio|checkbox)'", attrs) or re.search(r"\b(id|name)='[^']*[$#]", attrs):
            continue
        ident = re.search(r"\bid='([^']+)'", attrs) or (None if bo_hidden(m.group(1), attrs) else re.search(r"\bname='([^']+)'", attrs))
        if ident:
            seen.setdefault(ident.group(1), []).append((line_of(text, m.start()), bool(PICKER_TYPES.search(attrs))))
    return sorted(((ident, min(line for line, picker in hits if picker)) for ident, hits in seen.items()
                   if len(hits) > 1 and any(picker for _, picker in hits)), key=lambda kv: kv[1])


REFERENCE_ID_MACROS = {"noScriptMessage"}


def branch_path(text, offset):
    """The <#if> branches enclosing an offset, as (offset of the <#if>, index of the branch) from the outermost."""
    stack = []
    for tag in re.finditer(r"<#(if|elseif|else)\b|</#if>", text[:offset]):
        if tag.group(0) == "</#if>":
            if stack:
                stack.pop()
        elif tag.group(1) == "if":
            stack.append([tag.start(), 0])
        elif stack:
            stack[-1][1] += 1
    return [tuple(branch) for branch in stack]


def exclusive(path_a, path_b):
    """True when two branch paths sit in different branches of one <#if>: both never render together."""
    branches = dict(path_a)
    return any(start in branches and branches[start] != index for start, index in path_b)


def id_lookups(text):
    """(id, line of the lookup, emissions, names of the back-office hidden @input without id) for each id an inline
    script looks up by getElementById or querySelector('#id'); an emission is the branch path of an element carrying
    the id, explicitly or through the id @cInput, @cSelect, @input and @select default to their name (a back-office
    hidden @input has none). The id of a macro that only references an element (@noScriptMessage) is not one."""
    body = re.sub(r"<#--.*?-->", lambda c: re.sub(r"[^\n]", " ", c.group(0)), text, flags=re.S)
    emitted, hidden = {}, set()
    for m in re.finditer(r"""<(@?)([\w.]+)\b([^>]*?)\bid\s*=\s*(["'])([A-Za-z_][\w-]*)\4""", body):
        if m.group(1) and m.group(2) in REFERENCE_ID_MACROS:
            continue
        emitted.setdefault(m.group(5), []).append(branch_path(body, m.start()))
    for m in re.finditer(r"<@(cInput|cSelect|input|select)\b([^>]*)>", body):
        attrs = m.group(2)
        if re.search(r"\bid\s*=", attrs) or re.search(r"\btype='(radio|checkbox)'", attrs):
            continue
        name = re.search(r"\bname\s*=\s*'([A-Za-z_][\w-]*)'", attrs)
        if name and bo_hidden(m.group(1), attrs):
            hidden.add(name.group(1))
        elif name:
            emitted.setdefault(name.group(1), []).append(branch_path(body, m.start()))
    for script in INLINE_SCRIPT.finditer(body):
        for use in re.finditer(r"""(getElementById|querySelector)\s*\(\s*(["'])(#?)([A-Za-z_][\w-]*)\2""", script.group(1)):
            if use.group(1) == "querySelector" and not use.group(3):
                continue
            yield use.group(4), line_of(text, script.start(1) + use.start()), emitted.get(use.group(4), []), use.group(4) in hidden


def looked_up_id_clashes(lookups):
    """(id, line of the lookup) of each id an inline script looks up while the template emits it twice in branches
    that render together: the lookup gets the first element, which is not the one the script means."""
    hits = {}
    for ident, line, paths, _ in lookups:
        if any(not exclusive(paths[i], paths[j]) for i in range(len(paths)) for j in range(i + 1, len(paths))):
            hits.setdefault(ident, line)
    return sorted(hits.items(), key=lambda kv: kv[1])


def looked_up_hidden_names(text, lookups):
    """(name, line of the lookup) of each id an inline script looks up that only a back-office hidden @input without
    id carries, as its name: the core emits no id for it, the lookup returns null."""
    hits = {}
    for ident, line, paths, is_hidden in lookups:
        if is_hidden and not paths and not re.search(r"""\bid\s*=\s*["']%s["']""" % re.escape(ident), text):
            hits.setdefault(ident, line)
    return sorted(hits.items(), key=lambda kv: kv[1])


def unescaped_js_strings(text):
    """(expression, line) of each text value interpolated into a quoted string of an inline script without
    ?js_string (or ?json_string, ?c, ?html, which turns the apostrophe into an entity): an apostrophe in the data ends
    the JS string."""
    out = {}
    for block in INLINE_SCRIPT.finditer(text):
        code = block.group(1)
        for lit in re.finditer(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"", code):
            for expr in re.finditer(r"\$\{([^}]*)\}", lit.group(0)):
                body = expr.group(1)
                if re.search(r"\?(js_string|json_string|c|html)\b", body):
                    continue
                base = re.split(r"[!?(]", body.strip(), maxsplit=1)[0].strip()
                if JS_TEXT_FIELD.search(base.split(".")[-1]):
                    out.setdefault(body.strip(), line_of(text, block.start(1) + lit.start() + expr.start()))
    return sorted(out.items(), key=lambda kv: kv[1])


def bare_js_strings(text):
    """(expression, line) of each ${x?js_string} of an inline script outside a noautoesc block and not followed by
    ?no_esc: under always-on auto-escaping (lutece-core 8.1) the JS-escaped value is HTML-escaped a second time."""
    out = {}
    blocks = [b.span() for b in re.finditer(r"<#noautoesc>.*?</#noautoesc>", text, flags=re.S)]
    for block in INLINE_SCRIPT.finditer(text):
        for expr in re.finditer(r"\$\{([^}]*)\}", block.group(1)):
            pos = block.start(1) + expr.start()
            if re.search(r"\?js_string\b(?!\s*\?\s*no_esc)", expr.group(1)) and not any(a <= pos < b for a, b in blocks):
                out.setdefault(expr.group(1).strip(), line_of(text, pos))
    return sorted(out.items(), key=lambda kv: kv[1])


def conditional_selectors(text):
    """Selectors a <script> looks up unconditionally while the template only emits their element under a condition.

    The lookup then returns null and the whole script block dies on the first property access, taking with it every
    behaviour it wired. Returns (selector, line of the lookup)."""
    hits = []
    for script in re.finditer(r"<script\b[^>]*>(.*?)</script>", text, flags=re.S):
        body = script.group(1)
        script_depth = block_depth(text, script.start())
        for use in re.finditer(r"""(?:(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*)?document\.(?:querySelector|getElementById)\s*\(\s*['"]#?([A-Za-z_][\w-]*)['"]""", body):
            variable, name = use.group(1), use.group(2)
            if variable and re.search(r"\b%s\s*(?:!==?\s*null|\?\.|&&)|if\s*\(\s*!?\s*%s\s*\)" % (re.escape(variable), re.escape(variable)), body):
                continue
            emitted = [m.start() for m in re.finditer(r"""\bid=['"]%s['"]""" % re.escape(name), text)]
            if not emitted:
                continue
            if all(block_depth(text, offset) > script_depth for offset in emitted):
                hits.append((name, line_of(text, script.start() + use.start())))
    return hits


def strip_scripts(text):
    """Blank <script> blocks while keeping offsets, so HTML inside JavaScript strings does not count."""
    return re.sub(r"<script\b.*?</script>", lambda m: re.sub(r"[^\n]", " ", m.group(0)), text, flags=re.S)


def strip_markup(text):
    """Blank the FreeMarker constructs, then the HTML tags they were hiding, keeping offsets: what is left is
    the text content, where a stray quote and slash would be visible to the reader."""
    blank = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    for pattern in (r"<[#@/][^<>]*>", r"<[^<>]*>"):
        while True:
            stripped = re.sub(pattern, blank, text)
            if stripped == text:
                break
            text = stripped
    return text


def strip_strings(text):
    """Replace quoted strings by empty quotes so that separators inside them do not count."""
    return re.sub(r"'[^']*'|\"[^\"]*\"", "''", text)


def signature_params(raw):
    """Parameter names of a <#macro> signature; None means the macro takes any argument (a catch-all
    other than the core's `deprecated...`, which only collects wrong arguments to print a warning comment)."""
    catch_all = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\.\.\.", raw)
    if catch_all and catch_all.group(1) != "deprecated":
        return None
    cleaned = strip_strings(raw.replace("...", ""))
    cleaned = re.sub(r"\[[^\]]*\]|\([^)]*\)|\{[^}]*\}", "''", cleaned)
    # FreeMarker accepts commas between parameters (<#macro m a, b>) and spaces around =
    cleaned = re.sub(r"\s*=\s*", "=", cleaned.replace(",", " "))
    names = set()
    for token in cleaned.split():
        name = token.split("=")[0].strip()
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", name) and name != "deprecated":
            names.add(name)
    return names


def call_args(raw):
    """Named arguments of a macro call, and whether positional arguments were seen."""
    cleaned = strip_strings(raw)
    names = set(re.findall(r"(?<![=!<>A-Za-z0-9_.(])([A-Za-z_][A-Za-z0-9_]*)=(?!=)", cleaned))
    positional = bool(re.search(r"^\s*(''|[0-9]|[A-Za-z_][A-Za-z0-9_.]*\s*(?:/?>|$|\s+[A-Za-z_]))", cleaned)) and not names and cleaned.strip() not in ("", "/")
    return names, positional


def repeated_args(raw):
    """Named arguments a macro call passes more than once. FreeMarker accepts the call and keeps the last value,
    so neither the parse nor the render reports it."""
    listed = re.findall(r"(?<![=!<>A-Za-z0-9_.(])([A-Za-z_][A-Za-z0-9_]*)=(?!=)", strip_strings(raw))
    return sorted({name for name in listed if listed.count(name) > 1})


def switch_always_writes_value(path):
    """Whether the checkBox macro writes a value attribute in its switch branch whatever the caller passed. The
    browser then submits an empty string where a checkbox normally submits 'on', and a server reading the
    parameter with isNotEmpty sees the box as unchecked. False when the theme has no such macro file."""
    if not os.path.isfile(path):
        return False
    text = read(path)
    if "orientation!='switch'" not in text:
        return False
    for tag in [line for line in text.rsplit("<#else>", 1)[-1].splitlines() if "<input" in line]:
        return 'value="' in tag and not re.search(r"<#if\s+value\s*!=\s*''>\s*value=", tag)
    return False


def core_bundle_keys():
    """Every portal.<bundle>.<key> of the core's bundles, any language: from the core jar of the assembled webapp,
    else from the reference clone."""
    keys = set()
    rx = re.compile(r"fr/paris/lutece/portal/resources/([a-z_]+?)_messages(?:_[a-zA-Z_]+)?\.properties$")
    jars = glob.glob(os.path.join(CORE, "WEB-INF/lib/lutece-core-*.jar"))
    if jars:
        import zipfile
        with zipfile.ZipFile(jars[0]) as z:
            entries = [(rx.search(n), z.read(n).decode("latin-1")) for n in z.namelist() if rx.search(n)]
    else:
        entries = [(rx.search(f.replace(os.sep, "/")), read(f)) for f in
                   glob.glob(os.path.join(CORE, "src/java/fr/paris/lutece/portal/resources/*.properties"))]
    for match, text in entries:
        if match:
            keys.update("portal.%s.%s" % (match.group(1), k.strip()) for k in re.findall(r"^\s*([^#!\s=:][^=:]*?)\s*[=:]", text, flags=re.M))
    return keys


def dead_label_defaults(directory, keys):
    """Map macro name -> {parameter: key} for every <#macro> under a directory whose parameter defaults to an
    #i18n{portal.…} key absent from the core bundles."""
    found = {}
    for path in glob.glob(os.path.join(directory, "**", "*.ftl"), recursive=True):
        for match in MACRO_DEF.finditer(read(path)):
            for param, key in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*'#i18n\{(portal\.[^}]+)\}'", match.group(2)):
                if key not in keys:
                    found.setdefault(match.group(1), {})[param] = key
    return found


def collect_macros(directory):
    """Map macro name -> parameter set (None = any) for every <#macro> under a directory; homonyms merge their parameters."""
    found = {}
    for path in glob.glob(os.path.join(directory, "**", "*.*"), recursive=True):
        if not path.endswith((".ftl", ".html")):
            continue
        for match in MACRO_DEF.finditer(read(path)):
            name, params = match.group(1), signature_params(match.group(2))
            if name not in found:
                found[name] = params
            elif found[name] is not None:
                found[name] = None if params is None else found[name] | params
    return found


def numeric_params(directory):
    """Map macro name -> parameters whose default is a number and which the body compares to a number, for every
    <#macro> under a directory. A quoted argument reaches such a comparison as a string and the page fails."""
    found = {}
    for path in glob.glob(os.path.join(directory, "**", "*.*"), recursive=True):
        if not path.endswith((".ftl", ".html")):
            continue
        for match in re.finditer(r"<#macro\s+([A-Za-z_][A-Za-z0-9_]*)((?:'[^']*'|\"[^\"]*\"|[^>'\"])*)>(.*?)</#macro>", read(path), flags=re.S):
            body = match.group(3)
            for param in re.findall(r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)=-?[0-9]", strip_strings(match.group(2))):
                if re.search(r"(?<![\w.])%s\s*(&gt;|&lt;|>=?|<=?|\bgte?\b|\blte?\b)\s*-?[0-9]" % param, body):
                    found.setdefault(match.group(1), set()).add(param)
    return found


def rich_templates(directory):
    """(names of the macros whose body renders a rich textarea, base names of the files holding one) under a directory."""
    macros, files = set(), set()
    for path in glob.glob(os.path.join(directory, "**", "*.*"), recursive=True):
        if not path.endswith((".ftl", ".html")):
            continue
        text = read(path)
        if "richtext" not in text:
            continue
        files.add(os.path.basename(path))
        for match in re.finditer(r"<#macro\s+([\w.]+)(.*?)</#macro>", text, flags=re.S):
            if "richtext" in match.group(2):
                macros.add(match.group(1))
    return macros, files


def icon_aliases(path):
    """Legacy icon names a theme's icon macro translates to Tabler (the <#case 'name'> branches of its switch)."""
    return set(re.findall(r"<#case\s+'([a-z0-9-]+)'", read(path))) if os.path.isfile(path) else set()


def jsp_to_template(jsp):
    """CreateFaq.jsp -> create_faq: the template name a JSP conventionally renders."""
    stem = os.path.basename(jsp).rsplit(".", 1)[0]
    return re.sub(r"(?<!^)(?=[A-Z])", "_", stem).lower()


def uncloned_dependencies(root):
    """Artifact ids of the plugin/module/library dependencies of pom.xml that have no clone under the
    references: a macro they provide cannot be found, so an "undefined macro" finding would be a guess."""
    pom = os.path.join(root, "pom.xml")
    if not os.path.isfile(pom):
        return []
    declared = set(re.findall(r"<artifactId>((?:plugin|module|library)-[A-Za-z0-9._-]+)</artifactId>", read(pom)))
    clones = {os.path.basename(d) for d in glob.glob(os.path.join(REFERENCES, "*"))}
    missing = []
    for artifact in sorted(declared):
        stem = re.sub(r"^(plugin|module|library)-", "", artifact)
        if not any(stem in name for name in clones):
            missing.append(artifact)
    return missing


class Knowledge:
    """What the core and the reference plugins define: macros, signatures, icon names. When the scanned
    project is the core itself, its own theme is the truth, not the reference clone."""

    def __init__(self, root):
        global BO_MACRO_DIR, FO_MACRO_DIR, TABLER_CSS, CORE
        self.source = "reference clone"
        self.webapps = []
        templates_root = os.path.join(CORE, "webapp/WEB-INF/templates")
        candidates = []
        override = os.environ.get("LUTECE_CORE_TEMPLATES", "")
        if override:
            # a WEB-INF/templates directory: its webapp is two levels up
            candidates.append((os.path.dirname(os.path.dirname(os.path.abspath(override))), "LUTECE_CORE_TEMPLATES (%s)" % override))
        # lutece:exploded writes target/lutece, lutece:exploded-lite writes target/<artifactId>-<version>
        candidates += [(d, "assembled webapp (%s)" % os.path.relpath(d, root)) for d in
                       [os.path.join(root, "target/lutece")] + sorted(glob.glob(os.path.join(root, "target", "*")))]
        candidates.append((os.path.join(root, "webapp"), "the project itself"))
        for base, label in candidates:
            bo = os.path.join(base, "WEB-INF/templates/admin/themes/tabler")
            fo = os.path.join(base, "WEB-INF/templates/skin/themes/macros")
            if os.path.isdir(bo) and os.path.isdir(fo):
                CORE, BO_MACRO_DIR, FO_MACRO_DIR, self.source = base, bo, fo, label
                self.webapps = [base, os.path.join(root, "webapp")]
                templates_root = os.path.join(base, "WEB-INF/templates")
                css = template_rules.tabler_css(os.path.join(base, "themes"))
                if css:
                    TABLER_CSS = css
                break
        self.available = os.path.isdir(BO_MACRO_DIR) and os.path.isdir(FO_MACRO_DIR)
        self.bo = collect_macros(BO_MACRO_DIR) if self.available else {}
        self.fo = collect_macros(FO_MACRO_DIR) if self.available else {}
        self.numeric = {**numeric_params(FO_MACRO_DIR), **numeric_params(BO_MACRO_DIR)} if self.available else {}
        self.core_other = collect_macros(templates_root) if self.available else {}
        self.plugins = {}
        if self.available:
            for repo in glob.glob(os.path.join(REFERENCES, "*", "webapp/WEB-INF/templates")):
                if "/lutece-core/" in repo:
                    continue
                self.plugins.update(collect_macros(repo))
        self.local = collect_macros(os.path.join(root, "webapp/WEB-INF/templates"))
        self.rich_macros, self.rich_files = rich_templates(os.path.join(root, "webapp/WEB-INF/templates"))
        core_macros = set(collect_macros(os.path.join(REFERENCES, "lutece-core", "webapp/WEB-INF/templates"))) | set(self.bo) | set(self.fo)
        for base in [os.path.join(w, "WEB-INF/templates") for w in self.webapps] + glob.glob(os.path.join(REFERENCES, "*", "webapp/WEB-INF/templates")):
            if os.path.isdir(base) and os.path.realpath(base) != os.path.realpath(os.path.join(root, "webapp/WEB-INF/templates")):
                macros, _ = rich_templates(base)
                self.rich_macros |= macros - core_macros
        self.uncloned = uncloned_dependencies(root)
        self.icons = set(re.findall(r"\.ti-([a-z0-9-]+):before", read(TABLER_CSS))) if os.path.isfile(TABLER_CSS) else set()
        self.bo_icons = self.icons | icon_aliases(os.path.join(BO_MACRO_DIR, "components/icon/icon.ftl"))
        self.fo_icons = self.icons | icon_aliases(os.path.join(FO_MACRO_DIR, "components/icons/cIcon.ftl"))
        self.bo_only = set(self.bo) - set(self.fo) - set(self.local)
        assembled = self.source.startswith("assembled")
        self.css_admin = theme_classes(CORE, ("/themes/skin/", "/css/skin/")) if assembled else set()
        self.css_skin = theme_classes(CORE, ("/themes/admin/", "/css/admin/")) if assembled else set()
        self.css_classes = self.css_admin | self.css_skin
        keys = core_bundle_keys() if self.available else set()
        self.dead_labels = {**dead_label_defaults(BO_MACRO_DIR, keys), **dead_label_defaults(FO_MACRO_DIR, keys)} if keys else {}
        self.switch_writes_empty_value = switch_always_writes_value(os.path.join(BO_MACRO_DIR, "forms/checkbox/checkBox.ftl")) if self.available else False
        target = os.path.join(os.path.dirname(os.path.abspath(__file__)), "autoescape-target.py")
        self.autoescape = subprocess.run([sys.executable, target, root], capture_output=True).returncode == 0

    def known(self, name):
        """Whether a macro name is defined somewhere reachable."""
        return name in self.local or name in self.bo or name in self.fo or name in self.core_other or name in self.plugins

    def params(self, name):
        """Declared parameters of a macro: the local definition first, then the core, then reference plugins."""
        for table in (self.local, self.bo, self.fo, self.core_other, self.plugins):
            if name in table:
                return table[name]
        return None


def macro_calls(text, name):
    """Yield (offset, call_text) for every opening call of a macro, multi-line included."""
    for match in CALL.finditer(text):
        if match.group(1) == name:
            yield match.start(), match.group(0)


def blocks(text, name):
    """Yield (offset, body) for every <@name ...>...</@name> block."""
    for match in re.finditer(r"<@%s\b[^>]*>(.*?)</@%s>" % (re.escape(name), re.escape(name)), text, flags=re.S):
        yield match.start(), match.group(1)


def list_blocks(text):
    """Yield (offset, variable, body) for every <#list variable as x> block, nesting aware."""
    opener = re.compile(r"<#list\s+\(?([A-Za-z_][A-Za-z0-9_.]*)(!\[\])?\)?\s+as\s", re.S)
    tag = re.compile(r"<#list\b|</#list>")
    for match in opener.finditer(text):
        depth = 0
        end = None
        for inner in tag.finditer(text, match.start()):
            depth += 1 if inner.group(0).startswith("<#list") else -1
            if depth == 0:
                end = inner.start()
                break
        yield match.start(), match.group(1), text[match.end():end] if end else text[match.end():]


def looks_like_a_page(text):
    """A skin template that carries its own level 1 or 2 title is a page; anything else is a fragment another
    template includes (an entry type, a portlet body, a component), and a fragment needs neither the theme
    override hook nor the page container."""
    return bool(re.search(r"<@cTitle\b[^>]*level=[12]\b", text))


def is_email(text):
    """Tell an e-mail body template from a screen: a mail marker, or an <html> root with nothing interactive in it."""
    if any(marker in text for marker in EMAIL_MARKERS):
        return True
    return "<html" in text and not INTERACTIVE.search(text)


def classify(text, scope):
    """Guess the kind of template the reviewer will deal with."""
    if scope == "js":
        return "js"
    if scope == "sql":
        return "sql"
    if is_email(text):
        return "email"
    if re.search(r"<html\b", text, re.I):
        return "standalone"
    if scope == "skin":
        return "fo"
    if "<@pageContainer" not in text:
        return "fragment"
    if "<@manageFeature" in text or ("<@table" in text and "<#list" in text):
        return "list"
    if "<@tform" in text:
        return "form"
    return "page"


def defined_names(text):
    """Collect the names a template defines itself, so they are not mistaken for model variables."""
    names = set()
    for match in re.finditer(r"<#(?:assign|local|global)\s+([A-Za-z_][A-Za-z0-9_]*)", text):
        names.add(match.group(1))
    for match in MACRO_DEF.finditer(text):
        params = signature_params(match.group(2))
        names.update(params or set())
    for match in re.finditer(r"<#list\s+[^>]*\bas\s+([A-Za-z_][A-Za-z0-9_]*)", text):
        names.add(match.group(1))
    return names


def add(findings, code, severity, line, message):
    """Append one finding."""
    findings.append({"code": code, "severity": severity, "line": line, "message": message})


def add_grouped(findings, code, severity, hits, message):
    """Append one finding for a group of hits, with the count and the first line."""
    if hits:
        hits = sorted(hits)
        add(findings, code, severity, hits[0], "%s (%d occurrence%s)" % (message, len(hits), "s" if len(hits) > 1 else ""))


def check_jquery(text, findings, jquery_declared):
    """jQuery is not loaded by either theme unless the project declares library-theme-jquery."""
    hits = {}
    for match in re.finditer(r"(?<![A-Za-z0-9_$.])(\$\(|jQuery\(|\.ready\(|\$\.(ajax|get|post|each|extend))", text):
        hits.setdefault(line_of(text, match.start()), match.group(1))
    if not hits:
        return
    lines = sorted(hits)
    own = SELF_JQUERY.search(text)
    if own:
        add(findings, "TD46", "WARN", line_of(text, own.start()), "the page loads its own copy of jQuery%s for %d call(s): a vendored library the platform does not update (jQuery before 3.5 carries known XSS flaws); port the calls to vanilla JS and delete the copy" % (" " + own.group(1) if own.group(1) else "", len(lines)))
        return
    if UPLOAD_WIDGET.search(re.sub(r"#i18n\{[^}]*\}", "", text)):
        add(findings, "TD12", "WARN", lines[0], "jQuery call(s) in %d place(s) driving an upload widget: %s" % (len(lines), UPLOAD_ADVICE))
    elif jquery_declared:
        add(findings, "TD12", "INFO", lines[0], "jQuery call(s) in %d place(s); the project declares library-theme-jquery, so the theme loads it (adminHeader.ftl, page_frameset.html): keep it only for a widget that has no vanilla equivalent, and say so" % len(lines))
    else:
        add(findings, "TD12", "WARN", lines[0], "jQuery call(s) in %d place(s) and no library-theme-jquery dependency in pom.xml: neither theme loads jQuery, the code fails at runtime" % len(lines))


UPLOAD_WIDGET = re.compile(r"\.fileupload\(|jquery\.fileupload|jQuery-File-Upload|blueimp|SWFUpload|swfupload|plupload|new Dropzone\(|Dropzone\.options|\.uploadify\(|qq\.FineUploader")
UPLOAD_ADVICE = "the v8 upload component is plugin-asynchronousupload (Uppy, no jQuery): @addFileBOInputAndfilesBox in the back office, @addFileInputAndfilesBox in the front office, the generic AsynchronousUploadHandler injected in the bean (fileupload-patterns.md). Adding library-theme-jquery only keeps the old widget alive"


def check_upload_widget(text, findings):
    """A jQuery-era upload widget: it needs jQuery, and v8 has a component made for the job."""
    match = UPLOAD_WIDGET.search(re.sub(r"#i18n\{[^}]*\}", lambda m: " " * len(m.group(0)), text))
    if match:
        add(findings, "TD45", "WARN", line_of(text, match.start()), "upload widget '%s': %s" % (match.group(0), UPLOAD_ADVICE))


JQUERY_PLUGIN = re.compile(r"(?:\$|jQuery)\.fn\.[A-Za-z_$][\w$]*\s*=|(?:\$|jQuery)\.fn\.extend\(")


LEGACY_CLASS = re.compile(r"^(panel(-[a-z]+)?|well(-(sm|lg))?|glyphicon(-[a-z-]+)?|fa|fa-[a-z0-9-]+|bi-[a-z0-9-]+|btn-xs|btn-default|btn-block|col-xs-\d+|col-(xs|sm|md|lg)-(offset|push|pull)-\d+|"
                          r"label|label-(default|primary|success|info|warning|danger)|pull-(left|right)|hidden(-(xs|sm|md|lg))?|visible-(xs|sm|md|lg)(-[a-z]+)?|img-responsive|"
                          r"input-group-(addon|btn|append|prepend)|table-condensed|form-group|form-row|form-inline|custom-(select|control|checkbox|radio|switch|file|range)(-[a-z]+)?|"
                          r"sr-only(-focusable)?|badge-(primary|secondary|success|danger|warning|info|light|dark|pill)|[mp][lr]-(\d|auto|sm-\d|md-\d|lg-\d)|"
                          r"float-(left|right)|text-(left|right)|no-gutters|media(-body)?|jumbotron|card-deck|card-columns|dropdown-menu-(left|right)|"
                          r"font-weight-[a-z]+|font-italic|embed-responsive(-[a-z0-9]+)?|close)$")
LEGACY_DATA = re.compile(r"\sdata-(toggle|target|dismiss|ride|slide|slide-to|parent|spy|placement|content|original-title|backdrop|keyboard|interval|offset)\s*=")
CLASS_ATTR = re.compile(r"""\bclass\s*=\s*(["'])(.*?)\1""", re.S)


def theme_classes(base, skip):
    """Class names the CSS files of the assembled webapp define, outside the directories named in skip: a legacy name
    the theme still styles is not lost. The back office reads the admin and shared CSS, the front office the skin and
    shared CSS."""
    names = set()
    for dirpath, _, files in os.walk(base):
        if "/WEB-INF/" in dirpath + "/" or any(part in dirpath + "/" for part in skip):
            continue
        for name in files:
            if name.endswith(".css"):
                names.update(re.findall(r"\.([A-Za-z_][\w-]*)", read(os.path.join(dirpath, name))))
    return names


def check_house_forms(text, findings, kind):
    """No offcanvas, front-office forms on @cForm with the core validation, no inline form (template_rules.py)."""
    for line, remote in template_rules.offcanvas(text, kind == "fo"):
        add(findings, "TD48", "WARN", line, "offcanvas: " + ("it loads another page, link to that page instead (@aButton href, the page keeps its own back link)" if remote else "put this content in a @modal (@cModal in the front office) opened by a button with data-bs-toggle=\"modal\""))
    add_grouped(findings, "TD49", "WARN", template_rules.fo_forms(text, kind == "fo"), "front-office form without the core form validation: write it as <@cForm> (theme-form-validation loads by default), never foValidation=false")
    add_grouped(findings, "TD50", "WARN", template_rules.inline_forms(text, kind == "fo"), "inline form: three visible fields or more side by side on one line; one field per row (two columns are fine)")


def check_legacy_markup(text, findings, know, kind):
    """Bootstrap 3/4 and Font Awesome markup that Bootstrap 5 and the theme ignore."""
    hits = {}
    for match in CLASS_ATTR.finditer(text):
        for token in re.split(r"\s+", re.sub(r"\$\{[^}]*\}|<#[^>]*>|</#[^>]*>", " ", match.group(2))):
            if token and LEGACY_CLASS.match(token) and token not in (know.css_skin if kind == "fo" else know.css_admin):
                hits.setdefault(token, line_of(text, match.start()))
    for match in LEGACY_DATA.finditer(text):
        hits.setdefault("data-" + match.group(1), line_of(text, match.start()))
    for token, line in sorted(hits.items(), key=lambda kv: kv[1]):
        if token.startswith("bi-"):
            add(findings, "TD47", "WARN", line, "'bi %s' is a Bootstrap Icons class: the core no longer ships Bootstrap Icons, the glyph renders empty -> the Tabler icon (ti ti-<name>, or the @icon / @cIcon macro)" % token)
        else:
            add(findings, "TD47", "WARN", line, "'%s' is Bootstrap 3/4 or Font Awesome markup that Bootstrap 5 and the theme CSS do not define: use the v8 macro or its Bootstrap 5 / Tabler equivalent" % token)


def jquery_plugin(text):
    """Whether a script registers a jQuery plugin it needs jQuery for; an integration offered only when jQuery is there
    (jQuery && jQuery.fn.x = ..., the flatpickr bundle of the core) does not count."""
    return any(not re.search(r"jQuery\s*&&[^;]{0,120}$", text[max(0, m.start() - 120):m.start()]) for m in JQUERY_PLUGIN.finditer(text))


def vendored_libraries(root):
    """(code, path) of each upload widget library or jQuery copy shipped under webapp/, outside the templates."""
    base = os.path.join(root, "webapp")
    out = []
    for dirpath, dirs, files in os.walk(base):
        if "/WEB-INF/" in dirpath + "/":
            continue
        for name in list(dirs) + files:
            if re.search(r"(?i)jquery[-.]?file[-.]?upload|swfupload|plupload|dropzone|uploadify|fine-?uploader", name):
                out.append(("TD45", os.path.relpath(os.path.join(dirpath, name), root)))
            elif re.search(r"(?i)^jquery([-.]\d[\d.]*)?(\.min)?\.js$", name):
                out.append(("TD46", os.path.relpath(os.path.join(dirpath, name), root)))
            elif name in files and name.endswith(".js") and jquery_plugin(read(os.path.join(dirpath, name))):
                out.append(("TD46", os.path.relpath(os.path.join(dirpath, name), root)))
            else:
                continue
            if name in dirs:
                dirs.remove(name)
    return sorted(out)


def vendored_bundles(root):
    """(path, version) of the third-party script bundles shipped under webapp/, outside the templates."""
    out = []
    for dirpath, _, files in os.walk(os.path.join(root, "webapp")):
        if "/WEB-INF/" in dirpath + "/":
            continue
        for name in files:
            path = os.path.join(dirpath, name)
            if name.endswith(".js") and (name.endswith(".min.js") or "-bundle" in name or os.path.getsize(path) > 100000):
                head = open(path, encoding="utf-8", errors="replace").read(800)
                version = re.search(r"\bv?(\d+\.\d+\.\d+(?:[-.][A-Za-z0-9]+)?)\b", head)
                out.append((os.path.relpath(path, root), version.group(1) if version else "unknown"))
    return sorted(out)


def global_css_leaks(root):
    """(path, line, selector) of rules in a stylesheet the plugin descriptor loads on every page (admin-css-stylesheet,
    css-stylesheet) that target a bare element or a generic id (#id_form, #title, #scroll): they restyle other screens."""
    out = []
    for xml in glob.glob(os.path.join(root, "webapp/WEB-INF/plugins/*.xml")):
        for css in re.findall(r"<(?:admin-)?css-stylesheet>\s*([^<\s]+)\s*</", read(xml)):
            path = os.path.join(root, "webapp", css)
            if not os.path.isfile(path):
                continue
            text = re.sub(r"/\*.*?\*/", lambda m: re.sub(r"[^\n]", " ", m.group(0)), read(path), flags=re.S)
            for m in re.finditer(r"([^{}@;]+)\{", text):
                for sel in m.group(1).split(","):
                    first = sel.strip().split()[0] if sel.strip() else ""
                    bare = re.fullmatch(r"(html|body|input|select|textarea|button|table|thead|tbody|tr|td|th|form|label|a|img|ul|ol|li|h[1-6]|p)([:\[].*)?", first)
                    loose_id = re.fullmatch(r"#(id_[\w-]+|id|title|name|description|code|label|value|content|search|page|scroll|main|form|table|list|header|footer|menu|sidebar)([:\[.].*)?", first)
                    if bare or loose_id:
                        out.append((os.path.relpath(path, root), text.count("\n", 0, m.start()) + 1, sel.strip()))
    return out


def check_admin(text, findings, kind, opened_in_iframe, know):
    """Back-office rules on a screen template (not an e-mail body)."""
    modals = [(m.start(), m.end()) for m in re.finditer(r"<@modal(Body)?\b.*?</@modal(Body)?>", text, flags=re.S)]
    for offset, body in blocks(text, "table"):
        if any(a <= offset < b for a, b in modals):
            continue
        rows = [m.group(0) for m in re.finditer(r"<#list\b.*?</#list>", body, flags=re.S)]
        per_row = any(len(re.findall(r"<@(aButton|button)\b", row)) >= 2 or re.search(r"<@aButton\b[^>]*href=['\"]\$\{", row) for row in rows)
        if re.search(ACTION_ICONS, body) or per_row:
            add(findings, "TD01", "WARN", line_of(text, offset), "entity rows with edit/delete actions rendered in a @table: @manageFeature is the list layout")
    if "<@empty" not in text:
        local = defined_names(text)
        hits = {}
        for offset, name, body in list_blocks(text):
            if "." in name or name in local:
                continue
            if any(marker in body for marker in ROW_MARKERS):
                hits.setdefault(name, line_of(text, offset))
        if hits:
            severity = "WARN" if kind in ("list", "page") else "INFO"
            add(findings, "TD02", severity, min(hits.values()), "rows listed from %s without an @empty state in the file%s" % (", ".join(sorted(hits)), "" if severity == "WARN" else " (fragment: decide whether an empty state belongs here)"))
    boxes = list(macro_calls(text, "checkBox"))
    switches = [(offset, call) for offset, call in boxes if "orientation='switch'" in call or 'orientation="switch"' in call]
    computed = [call for _, call in boxes if re.search(r"\borientation=(?!['\"])", call)]
    hits = [line_of(text, offset) for offset, call in boxes
            if call not in computed and "orientation='switch'" not in call and 'orientation="switch"' not in call]
    add_grouped(findings, "TD04", "WARN", hits, "@checkBox without orientation='switch'")
    if know.switch_writes_empty_value:
        hits = [line_of(text, offset) for offset, call in switches if not re.search(r"\bvalue=", call)]
        add_grouped(findings, "TD42", "WARN", hits, "@checkBox orientation='switch' without value: the switch branch writes value=\"\" whatever the caller passed, so the box submits an empty string where a checkbox submits 'on' -- give it value='1' or read the parameter with != null, never isNotEmpty")
    for match in re.finditer(r"<@boxBody\b[^>]*>\s*<@(tform|table|manageFeature)\b", text, flags=re.S):
        add(findings, "TD05", "INFO", line_of(text, match.start()), "@box holding only a @%s: drop the box (tform boxed=true; manageFeature items are cards) unless the box carries a title: boxed=true renders no header, keep @box + @boxHeader then" % match.group(1))
    if know.css_admin and "btn-default" not in know.css_admin:
        hits = [line_of(text, offset) for name in ("button", "aButton") for offset, call in macro_calls(text, name)
                if re.search(r"""\bcolor\s*=\s*['"](btn-)?(default|secondary)['"]""", call) or (name == "button" and re.search(r"\bcancel\s*=\s*true", call) and not re.search(r"\bcolor\s*=", call))]
        add_grouped(findings, "TD51", "WARN", sorted(hits), "button colour 'default'/'secondary' (or cancel=true): the macro renders btn-default, which the admin CSS does not define, so the button has no style; use color='light' (tools/fix-button-colours.py sets it in every back-office template)")
    hits = []
    for form in re.finditer(r"<@tform\b.*?</@tform>", text, flags=re.S):
        body = form.group(0)
        if len(re.findall(r"<@box\b", body)) >= 2:
            for foot in re.finditer(r"<@boxFooter\b.*?</@boxFooter>", body, flags=re.S):
                if re.search(r"""<@button\b[^>]*\btype\s*=\s*['"]submit""", foot.group(0)):
                    hits.append(line_of(text, form.start() + foot.start()))
    add_grouped(findings, "TD58", "WARN", hits, "submit button in the footer of one box while the form spans several boxes: it reads as validating that box only; put the actions in a row below the boxes")
    hits = [line_of(text, offset) for name in ("button", "aButton") for offset, call in macro_calls(text, name)
            if re.search(r"""\btitle\s*=\s*['"][^'"]*(labelCancel|labelBack|[Cc]ancel\}|[Bb]ack\}|Annuler|Retour)""", call)
            and not re.search(r"""\btype\s*=\s*['"]submit""", call)
            and not re.search(r"""\bcolor\s*=\s*['"](light|link|outline-[a-z]+|btn-light|ghost-[a-z]+)['"]""", call)]
    add_grouped(findings, "TD56", "WARN", sorted(hits), "cancel/back button without a neutral colour: the macro defaults to color='primary' (or it is danger), so it looks like the main action; use color='light' (tools/fix-button-colours.py sets it in every back-office template)")
    for sel in re.finditer(r"""<@select\b((?:'[^']*'|"[^"]*"|[^>'"])*?)(?<!/)>(.*?)</@select>""", text, flags=re.S):
        offset, opening, body = sel.start(), sel.group(1), sel.group(2)
        if (re.search(r"""\bdefault_value\s*=\s*(?!['"]\s*['"])""", opening) and not re.search(r"\bitems\s*=", opening)
                and re.search(r"<@option\b|<option\b", body) and not re.search(r"\bselected\b", body)):
            add(findings, "TD54", "WARN", line_of(text, offset), "@select default_value with nested options: the macro only applies it to items=, the first option stays selected; mark the chosen option selected")
    offers_create = re.search(r"[?&](amp;)?(view|action)=(get|do)?[Cc]reate|buttonIcon\s*=\s*'plus'", text)
    hits = [] if offers_create else [line_of(text, offset) for offset, call in macro_calls(text, "empty") if not re.search(r"\bsubtitle\s*=", call)]
    add_grouped(findings, "TD55", "INFO", hits, "@empty without subtitle: it prints the generic \"add a first element\"; give a contextual subtitle, or subtitle=' ' on a search or selection list")
    no_script = strip_scripts(text)
    for tag in RAW_BO_TAGS:
        hits = [line_of(text, m.start()) for m in re.finditer(r"<%s\b" % tag, no_script)]
        add_grouped(findings, "TD09", "WARN", hits, "raw <%s> where a macro exists" % tag)
    if "<@box" in text and "<@pageContainer" not in text and "<@tform" in text:
        add(findings, "TD11", "INFO", 1, "@box + @tform without @pageContainer: a full page needs pageContainer > pageColumn > pageHeader, a fragment does not")
    hits = [line_of(text, offset) for offset, call in macro_calls(text, "aButton") if "hideTitle=['all']" in call and not re.search(r"\btitle=", call)]
    add_grouped(findings, "TD13", "INFO", hits, "icon-only @aButton without title: no label for screen readers or tooltip")
    hits = [line_of(text, m.start()) for m in re.finditer(r"<@(aButton|button)\b[^>]*class='[^']*\bbtn-(danger|primary|secondary|success|warning|info|light)\b", text, flags=re.S)]
    add_grouped(findings, "TD14", "WARN", hits, "btn-<color> in class next to the macro's default color='primary': two colour classes, CSS order decides; use color='<color>'")
    hits = [line_of(text, m.start()) for m in re.finditer(r"<@aButton\b[^>]*href='javascript:", text, flags=re.S)]
    add_grouped(findings, "TD15", "INFO", hits, "href='javascript:...' on a button: render a disabled button (href='#' color='light' class='disabled' params='aria-disabled=\"true\"')")


def check_skin(text, findings, know):
    """Front-office rules."""
    for name in sorted(know.bo_only):
        hits = [line_of(text, offset) for offset, _ in macro_calls(text, name)]
        add_grouped(findings, "TD21", "WARN", hits, "back-office macro @%s in a skin template: FO macros are the c* family (it resolves only because admin commons are auto-included)" % name)
    no_script = strip_scripts(text)
    for tag in RAW_FO_TAGS:
        hits = [line_of(text, m.start()) for m in re.finditer(r"<%s\b" % tag, no_script)]
        add_grouped(findings, "TD22", "WARN", hits, "raw <%s> where a c* macro exists" % tag)
    for tag, macro in (("a", "cLink"), ("ul", "chList"), ("li", "chItem"), ("div", "cBlock"), ("span", "cInline"), ("img", "cImg"), ("h[1-6]", "cTitle"), ("p", "cText"), ("blockquote", "cBlock type='blockquote'")):
        hits = [line_of(text, m.start()) for m in re.finditer(r"<%s\b" % tag, text)]
        add_grouped(findings, "TD28", "INFO", hits, "raw <%s> in a skin template: @%s" % (tag.replace("[1-6]", "N"), macro))
    if "<@cTpl" not in text and looks_like_a_page(text):
        add(findings, "TD23", "INFO", 1, "skin page (it carries its own level 1 or 2 title) without the <@cTpl> wrapper: a page is wrapped, a fragment included by another template is not")
    hits = [line_of(text, offset) for offset, call in macro_calls(text, "cBtn") if re.search(r"class='btn\b", call)]
    add_grouped(findings, "TD24", "WARN", hits, "@cBtn class='btn ...': the macro already writes btn btn-<class>, this renders 'btn btn-btn btn-...'; use class='primary'")
    hits = [line_of(text, offset) for offset, call in macro_calls(text, "cCol") if re.search(r"class='[0-9]", call)]
    add_grouped(findings, "TD25", "WARN", hits, "@cCol class='12 ...': the size goes in cols='12 col-md-6', class renders 'col 12 ...'")
    hits = [line_of(text, offset) for offset, call in macro_calls(text, "cTitle") if re.search(r"\blevel=1\b", call)]
    add_grouped(findings, "TD29", "INFO", hits, "@cTitle level=1 in a plugin page: the h1 belongs to the frameset, page titles start at level=2 (core and forms skin templates: 0 level=1)")
    hits = [line_of(text, m.start()) for m in re.finditer(r"password-toggler|generate_password|LutecePassword|progress_bar_first_password", text)]
    add_grouped(findings, "TD31", "INFO", hits, "hand-rolled password field (toggler, generator, cProgress, LutecePassword module): @cInputPassword passwordMeter=true pmConfirmFieldId= covers it")
    if "<@cTpl" in text and "<@cContainer" not in text and looks_like_a_page(text):
        add(findings, "TD33", "INFO", 1, "page template (it carries its own level 1 or 2 title) without @cContainer: the FO skeleton is cTpl > cContainer > cRow > cCol. A fragment is exempt, and a fragment legitimately carries @cTpl too, as its own override hook")
    hits = [line_of(text, m.start()) for m in re.finditer(r"\?exists\b", text)]
    add_grouped(findings, "TD34", "INFO", hits, "?exists is obsolete: ?? tests presence, ?has_content tests content")
    hits = [line_of(text, offset) for offset, call in macro_calls(text, "cBtn") if re.search(r"\blabel=''", call) and call.rstrip().endswith("/>")]
    add_grouped(findings, "TD37", "INFO", hits, "@cBtn label='' self-closing: an empty button, give it a label or nested content")
    hits = [line_of(text, m.start()) for m in re.finditer(r"<svg\b", text)]
    add_grouped(findings, "TD28", "INFO", hits, "raw inline <svg> in a skin template: @cIcon when a Tabler glyph fits, else cImg/img= of a macro")
    hits = [line_of(text, m.start()) for m in re.finditer(r"<@c(Title|Text|Inline)\b[^>]*>([^<{#]*[A-Za-zÀ-ÿ]{3,}[^<{#]*)</@c(Title|Text|Inline)>", text) if "#i18n" not in m.group(2) and "${" not in m.group(2)]
    add_grouped(findings, "TD36", "INFO", hits, "literal text in a @cTitle/@cText/@cInline body without #i18n{}")
    hits = [line_of(text, offset) for offset, call in macro_calls(text, "cIcon") if re.search(r"name='#i18n", call)]
    add_grouped(findings, "TD32", "WARN", hits, "@cIcon name='#i18n{...}': name is the glyph, not a label")
    hits = [line_of(text, offset) for offset, body in blocks(text, "cAlert") if body.strip() and not re.search(r"\btitle=", text[offset:offset + 400].split(">")[0])]
    add_grouped(findings, "TD27", "INFO", hits, "@cAlert with a nested body and no title=: title is the main message, the body is secondary content")


def check_common(text, findings, kind, know):
    """Rules shared by back-office and front-office templates."""
    if "<@initEditor" in text and "richtext" not in text \
            and not any(re.search(r"<@%s\b" % re.escape(m), text) for m in know.rich_macros) \
            and not any(re.search(r"<#include\s+['\"][^'\"]*%s['\"]" % re.escape(f), text) for f in know.rich_files):
        add(findings, "TD59", "WARN", line_of(text, text.index("<@initEditor")), "@initEditor on a template with no rich textarea (no richtext=true / class richtext, no macro or include rendering one): TinyMCE loads for nothing and the core init fails on an empty selection -> drop the editor include and @initEditor, or mark the textarea richtext=true")
    unknown_macro = {}
    unknown_args = {}
    for match in CALL.finditer(text):
        name, raw = match.group(1), match.group(2)
        if "." in name:
            continue
        line = line_of(text, match.start())
        if know.available and not know.known(name):
            guarded = re.search(r"<#if\s+[A-Za-z_][A-Za-z0-9_.]*(\.exists|\?\?)\s*>\s*(<@[^>]*>\s*)*$", text[max(0, match.start() - 300):match.start()])
            if not guarded:
                unknown_macro.setdefault(name, line)
            continue
        params = know.params(name)
        if params is None:
            continue
        names, positional = call_args(raw)
        for arg in repeated_args(raw):
            add(findings, "TD41", "WARN", line, "@%s is passed '%s' twice: FreeMarker keeps the last value and reports nothing, neither the parse nor the render catches it" % (name, arg))
        if positional:
            continue
        for arg in sorted(names - params):
            unknown_args.setdefault((name, arg), line)
        for arg, key in sorted(know.dead_labels.get(name, {}).items()):
            if arg not in names:
                add(findings, "TD72", "WARN", line, "@%s without %s: its default #i18n{%s} is no key of the core, the control renders without a label -> pass %s" % (name, arg, key, arg))
    hits = [line_of(text, m.start()) for m in CALL.finditer(text) if re.search(r"""(['"])[^'"]*<#[a-z]""", m.group(2) or "")]
    add_grouped(findings, "TD52", "WARN", hits, "FreeMarker directive inside a quoted macro argument: the string literal prints it verbatim; build the value with <#assign> before the call")
    for name, line in sorted(unknown_macro.items(), key=lambda kv: kv[1]):
        if know.source.startswith("assembled"):
            add(findings, "TD30", "WARN", line, "@%s is defined nowhere in the assembled webapp, which carries the core, every declared dependency and this project: FreeMarker fails at render" % name)
        elif know.uncloned:
            add(findings, "TD30", "INFO", line, "@%s is in no reachable source, but %s %s declared in pom.xml and not cloned under the references: assemble the project (ensure-exploded.sh) to settle it" % (name, ", ".join(know.uncloned), "is" if len(know.uncloned) == 1 else "are"))
        else:
            add(findings, "TD30", "WARN", line, "@%s is defined nowhere (core, reference plugins, this plugin) and every declared dependency is cloned: FreeMarker fails at render" % name)
    for (name, arg), line in sorted(unknown_args.items(), key=lambda kv: kv[1]):
        add(findings, "TD16", "WARN", line, "@%s does not declare '%s': the argument is dropped (deprecatedWarning comment at best)" % (name, arg))
    if know.icons:
        icons = know.fo_icons if kind == "fo" else know.bo_icons
        hits = {}
        for attr in ICON_ATTRS:
            for match in re.finditer(r"\b%s='([^'$#<{ ]+)'" % attr, text):
                if match.group(1) not in icons:
                    hits.setdefault(match.group(1), line_of(text, match.start()))
        for match in re.finditer(r"<@icon\b[^>]*\bstyle='([^'$#<{ ]+)'", text):
            if match.group(1) not in know.bo_icons:
                hits.setdefault(match.group(1), line_of(text, match.start()))
        for match in re.finditer(r"<@cIcon\b[^>]*\bname='([^'$#<{ ]+)'", text):
            if match.group(1) not in know.fo_icons:
                hits.setdefault(match.group(1), line_of(text, match.start()))
        for icon, line in sorted(hits.items(), key=lambda kv: kv[1]):
            add(findings, "TD32", "WARN", line, "icon '%s' is neither a Tabler name nor an alias of the theme's icon macro: renders an empty glyph" % icon)
    no_script = strip_scripts(text)
    hits = [line_of(text, m.start()) for m in re.finditer(r"\"\s*/>", strip_markup(no_script))]
    add_grouped(findings, "TD35", "WARN", hits, "stray '\" />' after visible text between tags: broken copy-paste, the quote and slash show in the page")
    hits = [line_of(text, m.start()) for m in re.finditer(r"\b(title|label|labelKey|helpKey|modalTitle|btnTitle|subtitle|legend|placeHolder)='([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ']+(?:\s+[A-Za-zÀ-ÿ'?!.]+)+)'", text) if "#i18n" not in m.group(2) and "${" not in m.group(2)]
    hits += [line_of(text, m.start()) for m in re.finditer(r"\bhome='([A-Za-zÀ-ÿ][^'$#]*)'", text)]
    add_grouped(findings, "TD36", "INFO", hits, "literal words in a label attribute without #i18n{}")
    hits = [line_of(text, m.start()) for m in re.finditer(r"params='[^']*style=", text)]
    add_grouped(findings, "TD38", "INFO", hits, "inline style= in params: the theme owns the CSS")
    check_house_forms(text, findings, kind)
    if know.css_classes:
        check_legacy_markup(text, findings, know, kind)
    for ident, line in picker_id_clashes(text):
        add(findings, "TD64", "WARN", line, "date/time field '%s' shares its id with another control of the template (@input and @select default the id to the name, a hidden @input excepted): the picker binds both and a ghost input appears -> give each control its own id" % ident)
    add_grouped(findings, "TD65", "WARN", default_precedence(text), "default value followed by an operator without parentheses (x!1 == 1, a && x!0 > 1): FreeMarker 2.3 reads x!(1 == 1), the condition gets a number and the page fails with NonBooleanException -> (x!1) == 1, or <#assign> the value first")
    hits = [] if re.search(r"<#setting\s+url_escaping_charset", text) else [line_of(text, m.start()) for m in re.finditer(r"\?url(?:_path)?\b(?!\s*\()", re.sub(r"<#--.*?-->", lambda c: re.sub(r"[^\n]", " ", c.group(0)), text, flags=re.S))]
    add_grouped(findings, "TD66", "WARN", hits, "?url without a charset: Lutece's FreeMarker configuration sets no url_escaping_charset, so the built-in throws and the page fails -> ?url('UTF-8')")
    pickers = {ident for ident, _ in picker_id_clashes(text)}
    lookups = list(id_lookups(text))
    for ident, line in looked_up_id_clashes(lookups):
        if ident not in pickers:
            add(findings, "TD67", "WARN", line, "the script looks up '%s', which the template emits twice (an explicit id, or the id @cInput/@cSelect/@input/@select default to the name; a back-office hidden @input gets none): the lookup gets the first one -> give each control its own id" % ident)
    for ident, line in looked_up_hidden_names(text, lookups):
        add(findings, "TD73", "WARN", line, "the script looks up '%s', the name of a back-office hidden @input without id: the macro emits no id for a hidden field, the lookup returns null -> give the field id='%s'" % (ident, ident))
    for line in nested_forms(text):
        add(findings, "TD70", "WARN", line, "form opened inside another form: the browser drops the inner <form> and its fields post with the outer one (another action, another token) -> close the outer form first, or post both through one action")
    for ident, line in fixed_ids_in_loops(text):
        add(findings, "TD69", "WARN", line, "id '%s' is written inside a <#list>: every item emits it, the page carries it twice as soon as the list has two items (lookups, labels and CSS #%s reach only the first) -> derive it from the item (id='%s-${item?index}') or make it a class" % (ident, ident, ident))
    for name, params in know.numeric.items():
        if name in know.local:
            continue
        for offset, call in macro_calls(text, name):
            for param in sorted(params):
                if re.search(r"(?<![\w.])%s\s*=\s*['\"]" % param, call):
                    add(findings, "TD68", "WARN", line_of(text, offset), "@%s %s= passed as a quoted string: the macro compares %s to a number, FreeMarker cannot compare a string with a number and the page fails -> %s=value?number, or a bare number" % (name, param, param, param))
    for expr, line in unescaped_js_strings(text):
        add(findings, "TD63", "WARN", line, "${%s} inside a JS string without ?js_string: an apostrophe in the data ends the string, the script dies there and the value is injected -> ${%s?js_string%s}" % (expr, expr, "?no_esc" if know.autoescape else ""))
    if know.autoescape:
        for expr, line in bare_js_strings(text):
            add(findings, "TD63", "WARN", line, "${%s} in a script without ?no_esc: lutece-core 8.1 auto-escaping HTML-escapes the JS-escaped value a second time (an apostrophe shows as &#39;) -> ${%s?no_esc}" % (expr, expr))
    for name, line in conditional_selectors(text):
        add(findings, "TD43", "WARN", line, "the script looks up '%s' unconditionally while the template only emits it inside a condition: the lookup returns null and the whole script block dies there" % name)
    if know.source.startswith("assembled"):
        for jsp, line in dead_links(text, know.webapps):
            add(findings, "TD44", "WARN", line, "link to %s, which the assembled webapp does not carry: the click answers 404" % jsp)
        for asset, line in dead_assets(text, know.webapps):
            add(findings, "TD61", "WARN", line, "script or stylesheet %s, which the assembled webapp does not carry: 404, and what it defines is missing from the page (an asset moved to themes/shared/plugins/<plugin>/ in v8)" % asset)
    hits = [line_of(text, m.start()) for m in re.finditer(r"<#(if|elseif)\b[^>]*&(gt|lt);", text)]
    add_grouped(findings, "TD26", "INFO", hits, "&gt;/&lt; inside a FreeMarker condition: write gt / lt")
    ftl = [m.span() for m in re.finditer(r"<[#@](?:'[^']*'|\"[^\"]*\"|[^>'\"])*>", text)]
    hits = [line_of(text, m.start()) for m in re.finditer(RAW_AMP, text) if not any(a <= m.start() < b for a, b in ftl)]
    add_grouped(findings, "TD06", "INFO", hits, "raw & between URL parameters in an HTML href/action attribute: &amp; (a FreeMarker literal keeps the & itself, TM18)")


def nested_forms(text):
    """Line of each form (<form>, @tform, @cForm) opened while another form of the template is still open."""
    code = re.sub(r"<#--.*?-->", lambda c: re.sub(r"[^\n]", " ", c.group(0)), text, flags=re.S)
    depth, out = 0, []
    for m in re.finditer(r"<(/?)(form|@tform|@cForm)\b([^>]*)>", code):
        if m.group(1):
            depth = max(depth - 1, 0)
        elif not m.group(3).rstrip().endswith("/"):
            if depth:
                out.append(line_of(text, m.start()))
            depth += 1
    return out


def fixed_ids_in_loops(text):
    """(id, line) of each literal id, as an HTML attribute or a macro id parameter, written inside a <#list> body."""
    code = re.sub(r"<#--.*?-->", lambda c: re.sub(r"[^\n]", " ", c.group(0)), text, flags=re.S)
    spans, stack = [], []
    for m in re.finditer(r"<#(?:list|if)\b[^>]*>|<#else>|</#(?:list|if)>", code):
        tag = m.group(0)
        if tag.startswith("<#list"):
            stack.append(["list", m.end()])
        elif tag.startswith("<#if"):
            stack.append(["if", None])
        elif tag == "<#else>":
            if stack and stack[-1][0] == "list" and stack[-1][1] is not None:
                spans.append((stack[-1][1], m.start()))
                stack[-1][1] = None
        else:
            kind = tag[3:-1]
            while stack and stack[-1][0] != kind:
                stack.pop()
            if stack:
                start = stack.pop()[1]
                if start is not None:
                    spans.append((start, m.start()))
    out = {}
    for m in re.finditer(r"""(?<![\w-])id\s*=\s*(['"])([A-Za-z_][\w:.-]*)\1""", code):
        if any(a <= m.start() < b for a, b in spans):
            out.setdefault(m.group(2), line_of(text, m.start()))
    return sorted(out.items(), key=lambda kv: kv[1])


def dead_links(text, webapps):
    """(jsp path, line) of each literal jsp/ link or form action that no webapp directory carries as a file or a servlet mapping."""
    mapped = set()
    for w in webapps:
        for xml in [os.path.join(w, "WEB-INF/web.xml")] + glob.glob(os.path.join(w, "WEB-INF/plugins/*.xml")):
            if os.path.isfile(xml):
                mapped.update(p.strip().lstrip("/") for p in re.findall(r"<(?:servlet-)?url-pattern>([^<]+\.jsp)</", read(xml)))
    out = {}
    for match in re.finditer(r"""\b(?:href|action|targetUrl|url)\s*=\s*['"](?:\$\{[^}]*\}/?)?(jsp/(?:admin|site)/[A-Za-z0-9_/]+\.jsp)""", text):
        jsp = match.group(1)
        if jsp not in mapped and not any(os.path.isfile(os.path.join(w, jsp)) for w in webapps):
            out.setdefault(jsp, line_of(text, match.start()))
    return sorted(out.items(), key=lambda kv: kv[1])


def dead_assets(text, webapps):
    """(asset path, line) of each literal script or stylesheet of the webapp (js/, css/, themes/, images/) that no
    webapp directory carries: the browser gets a 404 and whatever the file defined is missing from the page. An asset
    of a plugin the webapp does not assemble belongs to an optional plugin and is skipped."""
    out = {}
    assembled = {os.path.splitext(os.path.basename(x))[0] for w in webapps for x in glob.glob(os.path.join(w, "WEB-INF/plugins/*.xml"))}
    for match in re.finditer(r"""<(?:script\b[^>]*\bsrc|link\b[^>]*\bhref)\s*=\s*['"]((?:js|css|themes|images)/[^'"?#$<{}]+)['"]""", text):
        asset = match.group(1)
        owner = re.search(r"(?:^|/)plugins/([^/]+)/", asset)
        if owner and owner.group(1) not in assembled:
            continue
        if not any(os.path.isfile(os.path.join(w, asset)) for w in webapps):
            out.setdefault(asset, line_of(text, match.start()))
    return sorted(out.items(), key=lambda kv: kv[1])


def sql_values(row):
    """The values of one SQL row tuple, quotes removed, commas inside quoted strings kept."""
    return [v.strip().strip("'") for v in re.findall(r"\s*('(?:[^']|'')*'|[^,]+)\s*(?:,|$)", row)]


def iconed_later(text, after):
    """The admin rights an update past `after` gives a CSS class icon (an appended changeset fixing the shipped INSERT),
    under the id the INSERT gave them."""
    out, alias = set(), {}
    for offset, fid, sets in updates(text):
        if offset < after:
            continue
        origin = alias.pop(fid, fid)
        if "id_right" in sets:
            alias[sets["id_right"]] = origin
        icon = sets.get("icon_url")
        if icon is not None and icon.upper() != "NULL" and icon and not icon.startswith("images/"):
            out.add(origin)
    return out


def right_of(insert, at):
    """The id_right of the INSERT row holding offset `at`: the column list names it, else it is the first value."""
    cols = re.search(r"\(([^)]*)\)\s*VALUES", insert, flags=re.I)
    names = [c.strip().lower() for c in cols.group(1).split(",")] if cols else []
    index = names.index("id_right") if "id_right" in names else 0
    for row in re.finditer(r"\(((?:'(?:[^']|'')*'|[^()'])*)\)", insert):
        if row.start() <= at < row.end() and (not cols or row.start() > cols.end()):
            values = sql_values(row.group(1))
            return values[index] if index < len(values) else None
    return None


def check_sql(text, findings, know):
    """SQL rules: the admin feature icon is a CSS class, adminHeader.ftl renders <i class="${iconUrl}">; an entry
    type icon (genatt_entry_type.icon_name) is a name of the theme's icon macro. A commented-out statement is never
    run, so it is never judged."""
    text = uncommented(text)
    for match in re.finditer(r"INSERT INTO genatt_entry_type\s*\(([^)]*)\)\s*VALUES(.*?);", text, flags=re.S | re.I):
        cols = [c.strip().lower() for c in match.group(1).split(",")]
        if "icon_name" not in cols or not know.icons:
            continue
        for row in re.finditer(r"\(((?:[^()']|'(?:[^']|'')*')*)\)", match.group(2)):
            values = sql_values(row.group(1))
            if len(values) == len(cols) and values[cols.index("icon_name")] not in know.bo_icons:
                add(findings, "TD62", "WARN", line_of(text, match.start(2) + row.start()), "entry type icon '%s' is neither a Tabler name nor an alias of the theme's icon macro: its button shows an empty glyph (fix existing sites with an upgrade script too)" % values[cols.index("icon_name")])
    for match in re.finditer(r"INSERT INTO core_admin_right.*?;", text, flags=re.S | re.I):
        later = iconed_later(text, match.end())
        for icon in re.finditer(r"'(images/[^']*)'", match.group(0)):
            if right_of(match.group(0), icon.start()) in later:
                continue
            add(findings, "TD08", "WARN", line_of(text, match.start() + icon.start()), "core_admin_right icon_url '%s' is an image path: core 8.0.2-beta-04 renders it as a CSS class (empty glyph), later cores as an <img> that the v8 webapp no longer carries for v7 'images/' paths; use 'ti ti-<name>'" % icon.group(1))
        for row in re.finditer(r"\(([^()]*)\)", match.group(0)):
            cols = [c.strip() for c in row.group(1).split(",")]
            if len(cols) >= 9 and cols[8].upper() in ("NULL", "''") and cols[0].strip("'") not in later:
                add(findings, "TD08", "INFO", line_of(text, match.start() + row.start()), "core_admin_right row without icon_url: the feature shows no icon in the admin menu, give it 'ti ti-<name>'")


GET_ACTION = re.compile(r"""\bhref\s*=\s*['"][^'"]*[?&](?:amp;)?action=([A-Za-z_][\w]*)""")


def scan_file(root, rel, scope, iframe_targets, know, jquery_declared=False):
    """Scan one file and return its report entry."""
    raw = read(os.path.join(root, rel))
    text = strip_comments(raw)
    kind = classify(text, scope)
    findings = []
    if kind not in ("js", "sql", "email", "standalone"):
        for comment in re.finditer(r"<!--(.*?)-->", raw, flags=re.S):
            if COMMENTED_CONTROL.search(comment.group(1)):
                add(findings, "TD60", "WARN", line_of(raw, comment.start()), "form control or button inside an HTML comment: FreeMarker still renders it and the browser hides it (a submit button commented out leaves the form without a way to send it) -> restore it, or drop it; dead template code goes in <#-- -->")
    if kind == "js":
        check_jquery(text, findings, jquery_declared)
        check_upload_widget(text, findings)
    elif kind == "sql":
        check_sql(text, findings, know)
    elif kind == "standalone":
        check_jquery(text, findings, jquery_declared)
        check_upload_widget(text, findings)
    elif kind == "email":
        add(findings, "TD10", "INFO", 1, "e-mail body template: out of scope, never convert to macros")
        for offset, _ in macro_calls(text, "cTpl"):
            add(findings, "TD40", "INFO", line_of(text, offset), "e-mail body carrying the @cTpl theme-override hook: decide whether a theme override of a mail body is intended, and check the file still parses")
            break
    elif kind == "fo":
        check_skin(text, findings, know)
        check_common(text, findings, kind, know)
        check_jquery(text, findings, jquery_declared)
        check_upload_widget(text, findings)
    else:
        check_admin(text, findings, kind, os.path.basename(rel).rsplit(".", 1)[0] in iframe_targets, know)
        check_common(text, findings, kind, know)
        for m in GET_ACTION.finditer(text):
            add(findings, "TD71", "WARN", line_of(text, m.start()), "link to the action '%s': the plugin sends a mutation by GET, with no token: the core refuses it (403, or 405 under lutece.mvc.action.getPolicy=refuse) -> link a confirmation view (view=…) whose page posts the action" % m.group(1))
        check_jquery(text, findings, jquery_declared)
        check_upload_widget(text, findings)
    findings.sort(key=lambda item: (item["line"], item["code"]))
    return {"path": rel, "kind": kind, "findings": findings}


def duplicate_macros(root, files):
    """Findings for macros defined in more than one template of the plugin."""
    seen = {}
    for rel in files:
        for match in MACRO_DEF.finditer(strip_comments(read(os.path.join(root, rel)))):
            seen.setdefault(match.group(1), []).append(rel)
    out = {}
    for name, paths in seen.items():
        if len(set(paths)) > 1:
            for rel in set(paths):
                out.setdefault(rel, []).append(name)
    return out


def walk(root, sub, ext):
    """List the files of one extension under a subdirectory, theme folders excluded."""
    base = os.path.join(root, sub)
    if not os.path.isdir(base):
        return []
    out = []
    for dirpath, _, files in os.walk(base):
        if "/themes/" in dirpath + "/":
            continue
        for name in files:
            if name.endswith(ext):
                out.append(os.path.relpath(os.path.join(dirpath, name), root))
    return sorted(out)


def source_notes(know):
    """INFO lines naming the macro source when it is not the project's own assembly, and the checks skipped for
    lack of a source: a skipped check must never read as a clean one."""
    hint = "run with --explode or set LUTECE_CORE_TEMPLATES"
    notes = []
    if know.source == "reference clone" and know.available:
        notes.append("INFO macro source: reference clone %s, possibly another core version than the project resolves; %s" % (CORE, hint))
    if not know.available:
        notes.append("INFO skipped TD16, TD21, TD30, TD42, TD68, TD72: core macros not found; %s" % hint)
    if not know.icons:
        notes.append("INFO skipped TD32, TD62: Tabler icon font not found; %s" % hint)
    if not know.source.startswith("assembled"):
        notes.append("INFO skipped TD44, TD47, TD51, TD61: they read the assembled webapp (links, assets, theme CSS); run with --explode")
    return notes


def main():
    """Entry point."""
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    root = os.path.abspath(args[0] if args else ".")
    as_json = "--json" in sys.argv
    flat = "--flat" in sys.argv
    warn_only = "--warn-only" in sys.argv
    if not os.path.isdir(os.path.join(root, "webapp")) and not walk(root, SQL, ".sql"):
        print("SCAN not applicable: no webapp/ and no src/sql in this project, nothing to scan nor to assemble")
        return 0
    know = Knowledge(root)
    explode = ("--explode" in sys.argv or os.environ.get("LUTECE_EXPLODE") == "1") and "--no-exploded" not in sys.argv
    if os.environ.get("LUTECE_CORE_TEMPLATES") and not know.source.startswith("LUTECE_CORE_TEMPLATES"):
        print("INFO LUTECE_CORE_TEMPLATES ignored: %s holds no admin/themes/tabler and skin/themes/macros" % os.environ["LUTECE_CORE_TEMPLATES"], file=sys.stderr)
    if know.source == "reference clone" and explode:
        print("no assembled webapp yet: running ensure-exploded.sh (mvn lutece:exploded-lite, it writes target/)", file=sys.stderr)
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ensure-exploded.sh")
        result = subprocess.run(["bash", script, root], capture_output=True, encoding="utf-8", errors="replace")
        for line in result.stderr.splitlines():
            print("  " + line, file=sys.stderr)
        know = Knowledge(root)
        if know.source == "reference clone":
            print("scan not performed: the project could not be assembled, and the macro signatures, the icon font", file=sys.stderr)
            print("  and the templates it includes from its dependencies would come from a reference clone of", file=sys.stderr)
            print("  another version. Fix the build, or run without --explode to accept the clone and say so in the report.", file=sys.stderr)
            return 2
    for line in source_notes(know):
        print(line, file=sys.stderr)
    pom = os.path.join(root, "pom.xml")
    jquery_declared = "library-theme-jquery" in read(pom) if os.path.isfile(pom) else False
    admin_files = walk(root, ADMIN, ".html") + walk(root, ADMIN, ".ftl")
    skin_files = walk(root, SKIN, ".html") + walk(root, SKIN, ".ftl")
    iframe_targets = set()
    for rel in admin_files:
        for match in CALL.finditer(strip_comments(read(os.path.join(root, rel)))):
            if match.group(1) == "offcanvas" and "useIframe=true" in match.group(2):
                target = re.search(r"targetUrl='([^'?]+\.jsp)", match.group(2))
                if target:
                    iframe_targets.add(jsp_to_template(target.group(1)))
    entries = []
    sql_files = [f for f in walk(root, SQL, ".sql") if not re.search(r"/upgrades?/", f)]
    js_files = walk(root, ADMIN, ".js") + walk(root, SKIN, ".js")
    for files, scope in ((admin_files, "admin"), (skin_files, "skin"), (js_files, "js"), (sql_files, "sql")):
        for rel in files:
            entries.append(scan_file(root, rel, scope, iframe_targets, know, jquery_declared))
    for rel, version in vendored_bundles(root):
        entries.append({"path": rel, "kind": "vendored", "findings": [{"code": "TD53", "severity": "INFO", "line": 1, "message": "third-party bundle shipped by the project, version %s: nothing updates it, compare with the latest upstream release and say which you checked" % version}]})
    for code, rel in vendored_libraries(root):
        message = "upload widget library shipped by the project: " + UPLOAD_ADVICE + "; delete it once the screen uses the component" if code == "TD45" else "jQuery, or a jQuery plugin, shipped by the project: nothing updates this copy (jQuery before 3.5 carries known XSS flaws); port its callers to vanilla JS and delete it"
        entries.append({"path": rel, "kind": "vendored", "findings": [{"code": code, "severity": "WARN", "line": 1, "message": message}]})
    for rel, line, sel in global_css_leaks(root):
        entries.append({"path": rel, "kind": "css", "findings": [{"code": "TD57", "severity": "WARN", "line": line, "message": "selector %s in a stylesheet the plugin descriptor loads on every page: it restyles the other plugins' screens; scope it under a class of the plugin" % sel}]})
    dupes = duplicate_macros(root, admin_files + skin_files)
    for entry in entries:
        if entry["path"] in dupes:
            add(entry["findings"], "TD39", "INFO", 1, "macro(s) %s also defined in another template: one shared macro_<plugin>.html included where needed" % ", ".join(sorted(dupes[entry["path"]])))
    if warn_only:
        for entry in entries:
            entry["findings"] = [f for f in entry["findings"] if f["severity"] == "WARN"]
    by_code = {}
    by_severity = {"WARN": 0, "INFO": 0}
    kinds = {}
    for entry in entries:
        kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
        for finding in entry["findings"]:
            by_code[finding["code"]] = by_code.get(finding["code"], 0) + 1
            by_severity[finding["severity"]] += 1
    report = {"root": root, "macroSource": know.source, "referencesAvailable": know.available, "files": entries, "summary": {"files": len(entries), "kinds": kinds, "bySeverity": by_severity, "byCode": dict(sorted(by_code.items()))}}
    if flat:
        for entry in entries:
            for finding in entry["findings"]:
                print("%s:%d %s %s %s" % (entry["path"], finding["line"], finding["code"], finding["severity"], finding["message"]))
        return 0
    if as_json:
        print(json.dumps(report, indent=2))
        return 0
    print("=== Template design scan: %s ===" % root)
    print("macros, signatures and icons read from: %s" % know.source)
    if not know.available:
        print("core reference clone missing: macro, signature and icon checks skipped")
    print("files: %d  %s" % (len(entries), " ".join("%s=%d" % kv for kv in sorted(kinds.items()))))
    for entry in entries:
        if entry["findings"]:
            print("\n%s  [%s]" % (entry["path"], entry["kind"]))
            for finding in entry["findings"]:
                print("  %s %-4s L%-4d %s" % (finding["code"], finding["severity"], finding["line"], finding["message"]))
    print("\n=== %d WARN, %d INFO  %s ===" % (by_severity["WARN"], by_severity["INFO"], " ".join("%s=%d" % kv for kv in sorted(by_code.items()))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
