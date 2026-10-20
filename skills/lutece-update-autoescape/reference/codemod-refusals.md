# params codemod — refusals and their fix

`tools/autoescape/params_codemod.py` prints `REFUSED <file>:<line> @<macro> <name>: <reason> -> <suggestion>` and leaves
the call as it was. One row per reason, with the fix to write by hand. The examples come from
`tests/fixtures/params-codemod/in/admin/` unless marked otherwise. The contract behind each fix:
`rules/freemarker-escaping.md`, macro attributes and behaviour without JavaScript in the template.

## Attribute refused by the allow list

| Reason | Before | After |
|---|---|---|
| `event-handler`, suggestion `data-lutece-action="back"` | `<@button params='onclick="javascript:history.back();"' />` | `<@aButton href='jsp/admin/plugins/myplugin/ManageX.jsp' params={"data-lutece-action": "back"} />`: `back` acts on a link, its `href` is the fallback |
| `event-handler`, suggestion `data-lutece-confirm` | `<@span params="onclick=\"return confirm('Sure?')\"" />` | `params={"data-lutece-confirm": i18n('myplugin.message.confirmDelete')}` on the link or button |
| `event-handler`, suggestion `data-lutece-action="close"` | `<@span params='onclick="window.close()"' />` | `params={"data-lutece-action": "close"}` |
| `event-handler`, suggestion `data-lutece-fallback-src` | `<@span params="onerror=\"this.src='x.png'\"" />` | on the image: `params={"data-lutece-fallback-src": "images/x.png"}` (a relative URL) |
| `event-handler`, suggestion `plugin JS with addEventListener` | `<@span params='onchange="go()"' />` | `<@span id='zone' />`, and in the plugin's JS file `document.getElementById( 'zone' ).addEventListener( 'change', go )` |
| `url` | `<@span params='href="x.jsp"' />` | the macro's own argument: `<@aButton href='x.jsp' />`; from data `href=safeUrl(item.url)` |
| `style`, suggestion `class … (--apply-style-classes)` | `<@span params='style="margin-top:1rem"' />` | `<@span class='mt-3' />`, or rerun with `--apply-style-classes` |
| `style`, suggestion `theme or plugin CSS class for …` | `<@span params='style="width:12px"' />` | a class in the plugin's CSS file, written in `class=` |
| `style-dynamic` | `<@span params='style="color:${c}"' />` | a class chosen from a fixed list (`class='text-${level}'` where `level` is validated in Java), or a macro argument that takes `cssUrl()` for an image |
| `no-class-param` | `<@span params='style="display:none"' />` on a macro without `class` (`--apply-style-classes`) | wrap it in an element that takes the class |
| `not-allowed`, suggestion `did you mean …` | `<@span params='arai-hidden="true"' />` | `params={"aria-hidden": "true"}` |
| `not-allowed`, macro option | `<@span params='addons' />` | the macro argument of that name (`addons=…`), after reading the macro's signature |
| `not-allowed`, refused data attribute | `<@span params='data-bs-sanitize="false"' />` | remove it: the Bootstrap sanitizer stays on |

## Value or shape the codemod cannot read

| Reason | Before | After |
|---|---|---|
| `concatenation` | `<@span params='data-a="' + x + '"' />`, `<@span params=x + y />` | `params={"data-a": x}`; text and data together in one value: `{"aria-label": "Edit ${item.name}"}` |
| `expression` (not in the fixtures) | `<@span params=x?trim />` | a map built in the call, or an `<#assign p = {…}>` map |
| `no-esc` | `<@span params=x?no_esc />` | drop `?no_esc` and write a map: every value is escaped, markup included |
| `markup` | `<@span params='data-a="1" <b>' />` | `params={"data-a": "1"}`, the markup moved to the nested content of the call |
| `directive` | `<@span params='<#if a>hidden</#if>' />` | `params={"hidden": a}`: `true` writes the attribute, `false` writes nothing |
| `conditional` | `<#if x><#assign cond>data-c="1"</#assign></#if>` then `<@span params=cond />` | `<@span params={"data-c": x?then("1", false)} />`: `false` writes nothing, `""` writes `data-c=""` |
| `assigned-twice` (not in the fixtures) | `<#assign p1>data-a="1"</#assign>` … `<#assign p1>data-a="2"</#assign>` then `params=p1` | one assignment, or the map written in each call |
| `dynamic-name` | `<@span params='${n}="x"' />` | one literal key per attribute: `params={"data-name": n}`; names are never data |
| `dynamic-key` (not in the fixtures) | `<@span params={k: "1"} />` | `params={"data-k": "1"}`, the key a literal |
| `duplicate-key` | `<@span params='data-a="1" data-a="2"' />` | keep the one the browser used (the first): `params={"data-a": "1"}` |
| `unclosed-quote` | `<@span params='data-a="1' />` | close the quote; the codemod converts it on the next run |
| `raw-string` (not in the fixtures) | `<@span params=r'data-a="1"' />` | a normal string literal, converted on the next run, or the map |

## Not refused, still to read

| Line | Means | Do |
|---|---|---|
| `INFO … params=params passed through` | a macro that forwards its own `params` | nothing |
| `INFO … params=<var> built elsewhere` | the variable comes from another file or a macro argument | rewrite it as a map where it is built |
| `WARN … duplicate <name>: the macro sets it too` | the call sets the argument and the same `params` key | keep one: `htmlAttributes` refuses a `params` key the macro writes |
| `WARN … URL in a data attribute` | a `data-*` name ending in `url`, `href`, `src` or `action` | the script that reads it checks the scheme like `safeUrl()` |
| `WARN … dynamic value for a boolean parameter` | `params='disabled="${x}"'` kept in `params` | `disabled=x` when `x` is a boolean |
| `GUARD … EVENT_HANDLER` / `JAVASCRIPT_URL` | what the guard test refuses, inside or outside macro calls | the event-handler rows above |
