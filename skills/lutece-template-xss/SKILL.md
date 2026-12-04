---
name: lutece-template-xss
description: "Use when checking Lutece templates for XSS: unescaped output, ?no_esc outside the whitelist, values in JS, URL, CSS or attribute contexts, params interpolation, innerHTML. Reads FreeMarker templates and the plugin's JavaScript files, reports each sink by output context and the fix the escaping contract gives. Triggers on 'XSS', 'faille XSS', 'injection de script', 'unescaped', 'non échappé', '?no_esc', 'innerHTML', 'safeUrl', 'output context'."
metadata:
  summary: "Find XSS sinks in templates by output context."
---

# Finding XSS sinks in Lutece templates

Auto-escaping makes `${x}` safe in HTML text and in a quoted attribute. Everywhere else the context decides: a URL,
a script, a style, an event handler, a DOM sink. This skill finds those places in an artifact whose templates parse
(migrated to auto-escaping), says which context each one is in, and gives the fix of `rules/freemarker-escaping.md`.
Read that rule first: it is the contract, this skill does not restate it.

## 1. Scan

```bash
mkdir -p target
bash ${LUTECEPOWERS_ROOT}/tools/autoescape/scan.sh webapp > target/xss-scan.txt
python3 ${LUTECEPOWERS_ROOT}/tools/autoescape/params_codemod.py --dry-run --check-guards --macros <templates> \
    webapp/WEB-INF/templates > target/xss-params.txt
```

- `scan.sh DIR...` runs the scanners of `tools/autoescape/` in report mode on the `.html`/`.ftl` templates and the
  `.js` files under DIR (not `*.min.js`). One line per finding, `FILE:LINE CODE message`, one `SCAN <scanner>` line
  each, then `SCAN total findings=N`; exit status 1 when N > 0. `--json` gives one array, `--exclude GLOB` leaves
  files out (a vendored library, a test fixture of the old syntax).
- `params_codemod.py --check-guards` reports the macro `params`: strings and captures still to convert, refused names
  (`on*`, URL attributes, `style`, dynamic names), and the GUARD lines (event handlers, `javascript:` URLs) the guard
  test refuses. `<templates>` is the core templates directory, as in the `lutece-update-autoescape` skill.
- The auto-escaping checks of the template rules (TM14 to TM21, AE01) run in `lutece-check.sh`, not here: an entity
  in a literal, an `#i18n{}` in a script, a capture read as a string, a URL from data printed raw.
- A template that does not parse is reported by `lutece-check.sh` (TM09), not here: fix the parse first.

## 2. Read each finding by context

Cheat sheets: XSS = `cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html`,
DOM = `…/DOM_based_XSS_Prevention_Cheat_Sheet.html`.

| Code | Context | Check | Fix (rule `freemarker-escaping.md`) | OWASP |
|---|---|---|---|---|
| `escape-hatch` | `<#noautoesc>`, `<#outputformat>`, `?html`… | always a defect | remove; HTML from Java as `HtmlMarkup`, rich text `richText()` | XSS#framework-security |
| `no-esc` | `?no_esc` in HTML, or raw in a script | listed with a reason in the guard test? | `${x}`, `HtmlMarkup`, `richText()`; in a script `?js_string?no_esc`; JSON: data attribute + `JSON.parse` | XSS#framework-security, DOM#guideline-10 |
| `unquoted` | attribute value without quotes | — | quote it | XSS#output-encoding-for-html-attribute-contexts |
| `handler` | `on*` attribute, `javascript:` URL | — | `data-lutece-action` or a listener in the plugin JS | XSS#output-encoding-for-javascript-contexts |
| `url-start` | URL attribute starting with a value | can the value come from data? | `safeUrl(x)`; `?url` only for a parameter | XSS#xss-prevention-rules-summary |
| `css` | `style`, `<style>` | — | a class; `cssUrl(x)` inside `url()` | XSS#output-encoding-for-css-contexts |
| `comment` | HTML comment | — | remove the value | XSS#dangerous-contexts |
| `dom-sink` | `innerHTML`, `.html()`, `insertAdjacentHTML`, `eval`… | does the argument carry data, a `data-*` value, a message? | `textContent`, `value`, `setAttribute`, `createElement` | XSS#safe-sinks, DOM#rule-6, DOM#rule-7 |
| `js-url` | script sends to a URL from a value or `data-*` | — | `safeUrl()` in the template, the same check in JS | DOM#rule-5 |
| `js-string` | value in a quoted JS string | — | `'${x?js_string?no_esc}'` | XSS#output-encoding-for-javascript-contexts |
| `js-backtick` | value in a template literal | — | a quoted string with `?js_string?no_esc` | idem |
| `js-code` | value outside any JS string | a number? | `${n?c}`, else a quoted string | idem |
| `i18n-script` | `#i18n{key}` in a script | — | `'${i18n('key')?js_string?no_esc}'` | — |
| `entity-literal` | entity in a FreeMarker literal | — | write the character (escaped twice otherwise) | — |
| `capture-string` | capture compared or given a string built-in | — | assign an expression, or `x?markup_string` | — |
| `text-capture`, `-review` | capture computing plain text | used as a string? | `<#assign x = … />` | — |

`safeUrl()`, `cssUrl()`, `richText()` and the variables a template assigns from them are trusted. The last five rows are
correctness (a value broken, a render error), not injection: report them apart.

## 3. Decide

For each finding, trace the value one step back (the model key in the JspBean/XPage, the macro argument, the loop
item) and classify it:

- **data**: anything a user, an import, a web service or another site can set, including back-office content and
  `data-*` values read again by JavaScript: fix it as the table says;
- **server-built**: a constant, a context path (`base_url`, theme paths), a URL the controller composes from ids,
  a number: no fix; note the reason in the report;
- **a reviewed hatch**: an entry of the guard test whitelist with its reason: leave it, check the reason still holds.

What the scanners do not see, read it by hand:

- a URL from data passed to a macro argument (`<@aButton href=item.url />`): the call writes `safeUrl( item.url )`;
- a macro whose body is a script fragment (called inside a `<script>`): its `?js_string?no_esc` shows as `no-esc`;
  confirm the caller wraps it in `<script>`;
- a sink fed through several JavaScript statements (a variable set from `dataset` lines earlier), jQuery
  `.append( $el )` of an element built with `.html( data )`;
- HTML built in Java and marked `HtmlMarkup.of` from user input: the `lutece-secure-review` skill.

## 4. Report

One line per finding kept: `FILE:LINE`, context, origin (data / server-built / whitelisted), fix, and the rule
section it applies. Then the counts per code before and after the fixes. Propose the fixes; apply them only when the
user asks, one context at a time, and re-run `scan.sh` until the remaining findings are all classified.

## Not in this skill

- Migrating an artifact to auto-escaping, the `--apply` modes of the scanners and the `params` codemod:
  `lutece-update-autoescape`.
- Java flows (controller → model → template): `lutece-secure-review`.
- Regression tests for a fix: `lutece-xss-regression-tests`; the guard and render tests of `rules/testing.md`.
- Accessibility and rendering performance: separate work, separate commits.
