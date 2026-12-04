---
name: lutece-update-autoescape
description: "Use when migrating a Lutece plugin, module or library to the always-on FreeMarker auto-escaping (LUT-33153): templates that use ?html, noautoesc or a params string, HTML built in Java that now prints as text, values written in scripts, FreeMarker models stored in the database, and the guard test that keeps the artifact migrated; also when a migrated branch has to take in the new commits of develop. One artifact at a time; the escaping contract is rules/freemarker-escaping.md. Triggers on 'auto-escaping', 'autoescape', 'auto-échappement', '?no_esc', '?html', 'HTML displayed as text', 'HTML affiché en texte', 'migrate escaping', 'migrer l'échappement', 'rebase autoescape', 'LUT-33153'."
metadata:
  summary: "Migrate a plugin to auto-escaping."
---

# Migrating an artifact to auto-escaping

The supported core escapes every `${…}` of an HTML template and has no switch to turn it off: a template not migrated
either fails to parse or shows HTML as text. One artifact (plugin, module, library) per run, in its own branch.

What to write in each output context is `rules/freemarker-escaping.md`; the guard test and the render test are
`rules/testing.md`. Read both first: this skill orders the work and names the tools, it does not restate the contract.

Migrate a consumer before its producers: HTML a component returns as a `String` (a workflow task form, a captcha, a
dashboard, an extender) is marked by the code that puts it in the model, so the consumer's fix covers every producer.
A producer still escapes the user values it assembles into that HTML (`rules/freemarker-escaping.md`, HTML from Java).
An artifact without templates that only receives already rendered HTML as a `String` has nothing to migrate: say so in
the report.

`<templates>` below is the core templates directory the macros come from: the output of
`bash ${LUTECEPOWERS_ROOT}/tools/ensure-exploded.sh .` (the assembled webapp), else
`~/.lutece-references/lutece-core/webapp/WEB-INF/templates`.

## 1. Inventory

```bash
mkdir -p target/autoescape
bash ${LUTECEPOWERS_ROOT}/tools/lutece-check.sh .
python3 ${LUTECEPOWERS_ROOT}/tools/autoescape/params_codemod.py --dry-run --check-guards --macros <templates> \
    webapp/WEB-INF/templates > target/autoescape/params-dry-run.txt
grep -rnE '\?(html|xhtml|xml|rtf|web_safe)\b|<#(noautoesc|outputformat|escape|noescape)\b|auto_esc' webapp src/sql
grep -rnE 'getHtml\( *\)|getSiteLink|"[^"]*<(br|strong|a|ul|li|p|span|div)\b' src/java
grep -rnE '=.*(&[a-zA-Z]+;|&#[0-9]+;|<[a-zA-Z/])' src/java --include='*.properties'
```

- `lutece-check.sh`: TM09 lists the templates that no longer parse (`?html` and its siblings stop the parse), TD63 the
  values written in a JavaScript string. `--explain CODE` gives the fix of any code it prints.
- The codemod dry run lists every macro call whose attributes are not yet a `params` map, and the GUARD lines: event
  handlers and `javascript:` URLs the guard test refuses.
- The `src/java` `grep` is a starting list of model values carrying HTML built in Java; follow each to its `model.put`.
- The bundle `grep` lists messages holding an entity or a tag. Written by `#i18n{…}` in a template, they stay HTML; read
  from Java (`I18nService.getLocalizedString`: a `ReferenceList` label, a default title, a group description), they are
  escaped once more and show as text: rewrite them as plain text (`rules/freemarker-escaping.md`, HTML from Java).

Write the inventory down (file, line, what, planned fix) before changing anything.

## 2. Hand escaping

- `${x?html}`, `?xhtml`, `?xml`, `?rtf`, `?web_safe` → `${x}`; in a `<script>` string, step 5.
- `<#noautoesc>`, `<#outputformat>`, `<#escape>`, `<#noescape>`, `<#ftl … auto_esc=…>`: remove the directive. A value
  inside it that carries HTML becomes a `HtmlMarkup` (step 4) or `richText()`, never a `?no_esc`.
- An HTML entity (`&name;`, `&#n;`, `&#xh;`) inside a FreeMarker string literal (macro argument, `<#assign>`,
  `<#if>`, `<#list>`, `${'…'}`) is escaped once more when printed: write the character.
  `href='Page.jsp?a=1&amp;b=2'` → `href='Page.jsp?a=1&b=2'`, `label='&#8722;'` → `label='−'`, `&nbsp;` → U+00A0,
  `&#39;` → `\'`. The HTML text of the template itself is not escaped and keeps its entities.
- A block capture `<#assign x>…</#assign>` is markup: `x?trim`, `x == 'a'`, `x?js_string` fail at render time. Assign an
  expression (`<#assign x = "…">`) or compare `x?markup_string`. A macro parameter that accepts a string or markup
  is tested with `?is_markup_output` before any string built-in (`rules/freemarker-escaping.md`, HTML from Java).

## 3. `params` codemod

```bash
python3 ${LUTECEPOWERS_ROOT}/tools/autoescape/params_codemod.py --apply --macros <templates> webapp/WEB-INF/templates
python3 ${LUTECEPOWERS_ROOT}/tools/autoescape/macro_defs.py --apply webapp/WEB-INF/templates
```

- `params_codemod.py` turns `params='…'` strings, `attrs={…}` maps and `params=var` captures of the same file into one
  `params={…}` map, and moves a key the macro declares (`target`, `tabIndex`, `disabled`, `class`…) to that argument,
  unless the argument is a number or a boolean the value does not fit (WARN, the key stays in the map). A sub-parameter
  the macro declares as a map (`titleParams={}`) gets the same conversion. An expression that only combines maps
  (`params + {…}`, `c?then({…}, {})`, `(p!{}) + {…}`) is valid: INFO. `addons` and `tab`, macro options and no HTML
  attribute, are removed with a WARN. Line endings are kept; a second run changes nothing. `--apply-style-classes`
  also turns the `style` declarations it knows into Bootstrap classes. A `class` key never stays in `params`
  (`htmlAttributes` refuses it): it joins the `class` argument when the macro writes it on the element that receives
  `params`, or `classExtra` when the call already sets `class`; otherwise it is refused.
- `macro_defs.py` then converts the macros the artifact defines: `params=''`, `attrs={}` and the sub-parameters
  (`xxxParams=''`, `additionalParameters=''`) become maps, their attribute writes (`${xxxParams?no_esc}` in a tag)
  become `${htmlAttributes(xxxParams)}`, `attrs=attrs` and `attrs={…}` in the calls of a body merge into `params`, and
  the documentation headers describe a map. A string use (concatenation, capture, builtin, markup written as content)
  is REFUSED and the parameter left as it was.
- `--exclude <glob>` (both scripts, repeatable, matched on the path) leaves files out. The test resources
  (`'*/src/test/*'`) are left out when they are fixtures that must keep the old syntax (a test of the refusal), and
  converted when they are templates the tests render as the application does.
- Each `REFUSED` line leaves the call or the macro as it was: fix it by hand, reason by reason, with
  [reference/codemod-refusals.md](reference/codemod-refusals.md). `INFO … built elsewhere` names a variable to rewrite
  as a map where it is built. `WARN` lines are to read, not to ignore.
- The GUARD lines and the event handlers written outside macro calls: `data-lutece-action`, `data-lutece-confirm`,
  `data-lutece-fallback-src` or a listener in the plugin's JS file (`rules/freemarker-escaping.md`, behaviour without
  JavaScript in the template).
- The template findings that have one safe form are rewritten by
  `python3 ${LUTECEPOWERS_ROOT}/tools/fix-template-escaping.py [--dry-run] .`: an entity in a string literal (TM18), an
  `#i18n{…}` in a script (TM20), a capture read as a string that only computes text (TM16). It parses each file before
  and after and keeps a file that would no longer parse; what it leaves is listed with its reason.
- `tools/autoescape/js_strings.py --apply` gives `?js_string?no_esc` to the values written in a JavaScript string
  (TD63); `js_contexts.py` and `owasp_contexts.py` list the URL, style and event handler contexts escaping alone does
  not cover (`scan.sh DIR` runs `owasp_contexts.py` and `js_strings.py` as a report and sums the findings).
- `bash ${LUTECEPOWERS_ROOT}/tools/lutece-check.sh` then reports what is left: TM14 to TM21, AE01, TD63
  (`lutece-check.sh --explain CODE`).
- Review `git diff`: the scripts read FreeMarker, not the intent of the call.

## 4. HTML built in Java

For each value of the inventory that holds HTML, fix the code that puts it in the model, never the template:

| The value | In Java | In the template |
|---|---|---|
| HTML the application renders (`template.getHtml( )`, a component's `getDisplay…` / `get…Html`, `MailService.getSiteLink`, a message with `<br>`) | `HtmlMarkup.of( strHtml )`, `HtmlMarkup.ofAll( list )` | `${x}` |
| HTML entered by a user, shown as HTML | `HtmlMarkup.ofSanitized( strHtml )`, or nothing | `${x}`, or `${richText(x)}` |
| A whole URL from data | nothing | `safeUrl(x)` |
| A value escaped in Java or on input (`escapeHtml4`, `replace( "<", "&lt;" )`, WB11) | drop the escaping, validate the field | `${x}` |
| An HTML argument of an admin or site message (`getMessageUrl`, `setMessage`), such as a list built with `<br>` or `getFormattedList` | `MessageHtml.of( strHtml )`; `MessageHtml cause = AdminMessageService.getFormattedList( … )` | — |

`HtmlMarkup` is `fr.paris.lutece.portal.service.template.HtmlMarkup`; markup is not `Serializable`, so it is created
when the model is built, never kept in a session object. Each marked value gets a render test (`rules/testing.md`).

## 5. Scripts

- A value in a JavaScript string of a `<script>` element: `'${x?js_string?no_esc}'`; a number `${n?c}`. TD63 lists them.
  `?c` on a string writes a quoted `"0"`: a number that may be held as a string (a request parameter, a
  `List<String>`) is `${n?number?c}`. A default before `?c` takes parentheses: `${(x!true)?c}`, never
  `${x!'true'?c}` (`rules/freemarker-escaping.md`).
- Text inserted into an editor by a script (`insert_into_element` mode 2): `'${text?js_string?no_esc}'`, never a
  hidden `<div>` read back by the script. Mode 1 (who escapes, the core or the plugin) is an open point: leave it as it
  is and say so in the report.
- `#i18n{key}` in a `<script>` is replaced after rendering, unescaped, and a French apostrophe ends the string: write
  `'${i18n('key')?js_string?no_esc}'`.
- A value inside a backtick template literal: `?js_string` escapes neither `` ` `` nor `${`; rewrite it as a quoted
  string.
- The plugin's JS files and inline scripts: data goes in through `textContent`, `value`, `setAttribute`
  (`rules/freemarker-escaping.md`, JavaScript), never `innerHTML` or jQuery `.html( )`.
- A `.js`, `.json` or `.css` template has its own output format: no HTML escaping there, no `?no_esc`.

## 6. Models stored in the database

A FreeMarker model kept in a table (notification messages, mail bodies, PDF models) and rendered with
`AppTemplateService.getTemplateFromStringFtl` is parsed with the same configuration: a `?html` in it fails at run time,
on the sites that already hold it.

- Fix the default data of the `create_*`/`init_*` scripts.
- Add an upgrade changeset (`rules/sql-liquibase.md`) that removes the hand escaping from the stored values, e.g.
  `UPDATE <table> SET <column> = REPLACE( <column>, '?html', '' ) WHERE <column> LIKE '%?html%';`. A stored value whose
  `?html` sits in a script needs `?js_string?no_esc` instead: list those, do not replace them blindly.
- Say in the ticket that the script rewrites site data, and which tables.

## 7. Guard test

Copy the core guard test `FreeMarkerAutoEscapeTest` (lutece-core, `src/test/java/fr/paris/lutece/portal/service/template/`)
as `<Plugin>TemplatesAutoEscapeTest` under the plugin's `src/test/java/…/web/`, every test method kept. Replace its
`UNESCAPED_ALLOWED` with this artifact's own `?no_esc` values, one entry per reason, the reason written above it. An
entry is a review item: prefer a `HtmlMarkup` in Java to a new one. An i18n label holding an entity (`&laquo;` in
the paginator labels) is written `?no_esc` and gets an entry. `SCRIPT_SNIPPETS` lists this artifact's templates written
inside a script by their caller. Add the plugin-side extensions and methods of `rules/testing.md` (escaping guard
test): the `.xml` and `.txt` templates, the XML declaration, `testNoEntityInMacroArguments` (as in
`MyLuteceDatabaseTemplatesAutoEscapeTest` of module-mylutece-database), `testNoMarkupInMacroArguments`,
`testWholeUrlsGoThroughSafeUrl`, `testQueryValuesAreUrlEncoded`, `testIdentifiersAreWrittenAsNumbers`,
`testScriptSnippetValuesAreJavaScriptEscaped`.

The guard test is red before the fix: run it on a scratch copy of the base branch
(`git archive origin/develop | tar -x -C <scratch>`, the test copied in), never by stashing the worktree. When the
templates are already compliant it passes there too: say so in the report.

## 8. Proof

```bash
bash ${LUTECEPOWERS_ROOT}/tools/check-template-parse.sh .         # FMPARSE … errors=0
bash ${LUTECEPOWERS_ROOT}/tools/render-template.sh .              # every template renders offline
bash ${LUTECEPOWERS_ROOT}/tools/lutece-check.sh .                 # no TM09, no TD63
python3 ${LUTECEPOWERS_ROOT}/tools/autoescape/params_codemod.py --check-guards --macros <templates> \
    webapp/WEB-INF/templates | grep -E '^(PARAMS|GUARDS) '        # converted=0 refused=0, GUARDS 0
```

- Build and tests (`rules/testing.md`): the guard test and every render test pass, with
  `portal.template.params.strict=true`.
- In the rendered output (`.migration/render/`, or the pages), no `&lt;` where markup is expected and no tag where text
  is expected.
- When the project has an e2e bench, crawl the plugin's screens with the `lutece-e2e` skill.

Report: the inventory, what each step changed, the whitelist entries with their reasons, the upgrade script, and what
is left with its reason. A defect found on the way that is not an escaping one is a separate change: one cumulative
patch per defect, each on top of the previous one, each for its own ticket.

## 9. Keeping the branch on top of develop

Until it is merged, a migrated branch takes in develop by a rebase the user asks for: develop's code wins each
conflict and the commit's intent is applied to it again, then what develop added is migrated in a follow-up commit.
The resolution per kind of commit, the checks after the rebase and the SQL and commit pitfalls are
[reference/rebase-on-develop.md](reference/rebase-on-develop.md).

## Not in this skill

- Detecting XSS by output context in a template already migrated: the `lutece-template-xss` skill when installed,
  otherwise the context table of `rules/freemarker-escaping.md`.
- XSS regression tests beyond the guard test and one render test per marked value: `lutece-xss-regression-tests`.
- Converting raw HTML to the v8 macros: `lutece-update-template-bo`, `lutece-update-template-fo`.
- Accessibility and rendering performance: separate work, separate commits.
