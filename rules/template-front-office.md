---
description: "Lutece 8 front-office (skin/site) templates: FO macros (c*), Bootstrap 5, vanilla JS, messages null-safety"
paths:
  - "**/templates/skin/**/*.html"
---

# Front-Office Templates — Lutece 8

## Reference Sources — MANDATORY

- Macro definitions: `~/.lutece-references/lutece-core/webapp/WEB-INF/templates/skin/themes/macros/{components,elements,forms,layout,utilities}/**/*.ftl` (one file per macro, e.g. `components/alert/cAlert.ftl`, `forms/inputs/cField.ftl`, `elements/footer/cFooter.ftl`).
- `@cTpl` is defined in `skin/themes/global_theme_commons.ftl`: it lets a site theme override the whole template; wrap every FO template in it.
- Template examples: `~/.lutece-references/lutece-form-plugin-forms/webapp/WEB-INF/templates/skin/plugins/forms/*.html`.

Read the `.ftl` signature before using a macro parameter. FreeMarker allows `<@m />` for any macro, so a macro without nested content may be self-closing.

## Already Loaded by the Core — No Import Needed

Bootstrap 5 (CSS + JS), Tabler Icons and core JS modules are globally loaded by the site frameset. Do NOT add `<link>`, `<script>` or `import` tags for these resources.

## CSS — Bootstrap 5 Only

Use exclusively Bootstrap 5 utility classes and components. No custom CSS unless strictly necessary. Refer to BS5 docs for class names (`container`, `row`, `col-*`, `card`, `btn`, `form-control`, `d-flex`, `gap-*`, etc.).

## JavaScript — Vanilla Only, No jQuery

- The site frameset does NOT load jQuery (`page_frameset.html`: "jQuery JS is no more included", loaded only when the optional `library-theme-jquery` provides `commons_theme_jquery.html`). Any `$`/`jQuery` call fails at runtime.
- **NEVER** use jQuery (`$`, `jQuery`, `$.ajax`, `.click()`, `.on()`, etc.)
- Use native DOM APIs: `document.querySelector`, `addEventListener`, `fetch`, `classList`, `dataset`
- Use ES6+: `const`/`let`, arrow functions, template literals, destructuring, `async`/`await`
- Code that depends on a jQuery plugin (DataTables, Select2, jQuery UI, Cropper, suggestPOI…) cannot be converted mechanically. Decide mechanically instead:
  1. Search the project's `pom.xml` for `library-theme-jquery`. **Declared**: the theme loads jQuery (`page_frameset.html` loads `commons_theme_jquery.html` when it exists), the calls run, keep them and name in the report the widget that justifies the dependency.
  2. **Not declared**: the calls fail silently at runtime. Port them with the conversion table (`skills/lutece-update-template-fo/reference/patterns.md` § jQuery → Vanilla JS) when they are plain DOM work, which is the usual case for show/hide/val/append.
  3. Not declared **and** the code drives a jQuery plugin that has no vanilla equivalent: the fix is a `pom.xml` dependency, not a template edit. Report it to the owner of the build; never leave the calls unflagged.
  The scanner does this cross-check (`TD12`): WARN when jQuery appears and the pom does not declare the library, INFO when it does.

## Third-Party Libraries — No CDN

- **NEVER** use CDN links. All third-party JS/CSS must be downloaded and placed locally.
- JS files go in `webapp/js/{pluginName}/`
- CSS files go in `webapp/css/{pluginName}/`

## Common Patterns

- Icons: `@cIcon` or Tabler icon classes (`ti ti-*`)
- Null safety in Freemarker: always `${value!}`
- A template reads only the keys its own model holds. A template rendered apart (a step, a fragment, each with its `Map`) does not see the model of the page around it: `<#if user??>` is then always false and the block never shows. Put the key in the model of the template that reads it.
- A datastore key read with `#dskey{key}` exists on every site: inserted by the `init_core_*` script and by an upgrade script (`rules/sql-liquibase.md`). A missing key prints `DS Value Missing` (WARN `Datastore Key missing` in the log), in a `class` attribute as well.
- i18n: `#i18n{prefix.key}` — reuse `portal.util.*` keys from `~/.lutece-references/lutece-core` when possible (see `rules/template-back-office.md` for the list of existing keys)
- Forms: no `_csrftoken` hidden field, the core injects it into every `<form>` when the XPage `@Controller` has `securityTokenEnabled = true` (see `rules/web-bean.md`)

## Forms and dialogs (blocking)

- **Every form is `<@cForm>`** (`verify-migration.sh` TM11, `scan-template-design.py` TD49): it loads the core `theme-form-validation` by default. Never `foValidation=false`, never a raw `<form>`.
- **No offcanvas** (TM10, TD48): content of the page goes in `<@cModal title id>`; the macro suffixes the id, so `id='search'` is opened by `data-bs-toggle="modal" data-bs-target="#searchModal"`. Another page is reached by a plain link (`@cLink`, `@cBtn href`).
- **A button that does not submit is `type='button'`**: `@cBtn` defaults to `type='submit'`, as a raw `<button>` does, so inside a form a button that closes a modal or toggles a block submits the form.
- **No inline form** (TM12, TD50): never three visible fields or more side by side (`form-inline`, `d-flex` on a form, a `@cRow` with three `@cCol` or more that each carry a text field). Two columns are fine.

## Model Messages — Null-Safety and Value Types (MANDATORY)

`errors`, `infos`, `warnings` are **NOT pre-initialized** in the model — they only exist after `addError()`/`addInfo()`/`addWarning()` is called (`MVCApplication.addMessage`). Value types differ:
- `errors`: objects (`MVCMessage`, or `ParamError` from `BindingResult`) → `${error.message}`
- `infos`, `warnings`: `Set<String>` → `${info}`, `${warning}`. `${info.message}` throws `NonHashException`.

```html
<#list (errors![]) as error><@cAlert type='danger' title=error.message! /></#list>
<#list (infos![]) as info><@cAlert type='info' title=info /></#list>
<#list (warnings![]) as warning><@cAlert type='warning' title=warning /></#list>
```

Never `<#if errors?size gt 0>` or `<#list errors as error>` without the `!` default.

## Auto-escaping

HTML auto-escaping is always on: write every value as `${x}`, never `?html`, `<#noautoesc>` or `<#outputformat>`.
What to write in a URL, a script, a style or a macro `params`, and when `?no_esc` is allowed:
`rules/freemarker-escaping.md`.

## i18n resolution order

**`#i18n{}`, the CSRF token and the datastore keys are resolved on the rendered output**, not during FreeMarker: `AppTemplateService` calls `I18nService.localize( template.getHtml( ), locale )`, then `SecurityTokenHandler.addSecurityToken( template.getHtml( ), model )`, then `DatastoreService.replaceKeys( template.getHtml( ) )`. Two consequences:
- **A dynamic key works**: `#i18n{myplugin.label.${item.code}}` resolves, so N near-identical fields become one `<#list>` over a `<#assign>` descriptor sequence instead of N copied blocks. The core does exactly this in `commons_site.html` (`#i18n{${column.titleKey}}`).
- **A template never writes `_csrftoken` itself**: the token is injected into the rendered `<form>`.
