# params codemod and macro_defs — refusals and their fix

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
| `style`, suggestion `class … goes on another element than params` | `<@radioButton name='r' params='style="display:inline-block;"' />` with `--apply-style-classes`: the macro writes `class` on the input, `params` on the wrapper | the class parameter of the element the style was on: `labelClass='d-inline-block'` (the suggestion lists the macro's other class parameters) |
| `class-elsewhere`, suggestion `use labelClass …` | `<@radioButton name='r' params='class="x"' />`: the macro writes `class` on the input, `params` on the wrapper | the class parameter of the element meant: `labelClass='x'`; `class` never stays in `params`, `htmlAttributes` refuses it |
| `no-class-param` | `<@span params='class="x"' />`, or `params='style="display:none"'` with `--apply-style-classes`, on a macro without a class parameter | wrap the call in an element that takes the class, or add a class parameter to the macro |
| `not-allowed`, suggestion `did you mean …` | `<@span params='arai-hidden="true"' />` | `params={"aria-hidden": "true"}` |
| `not-allowed`, macro option | `<@cCol params='displayControl="x"' />` | the macro argument of that name, after reading the macro's signature (`addons` and `tab` are removed by the codemod, WARN) |
| `not-allowed`, refused data attribute | `<@span params='data-bs-sanitize="false"' />` | remove it: the Bootstrap sanitizer stays on |

## Value or shape the codemod cannot read

| Reason | Before | After |
|---|---|---|
| `concatenation` | `<@span params='data-a="' + x + '"' />`, `<@span params=x + y />` | `params={"data-a": x}`; text and data together in one value: `{"aria-label": "Edit ${item.name}"}` |
| `expression` (not in the fixtures) | `<@span params=x?trim />` | a map built in the call, or an `<#assign p = {…}>` map; an expression of maps only (`params + {…}`, `c?then({…}, {})`) is accepted |
| `no-esc` | `<@span params=x?no_esc />` | drop `?no_esc` and write a map: every value is escaped, markup included |
| `markup` | `<@span params='data-a="1" <b>' />` | `params={"data-a": "1"}`, the markup moved to the nested content of the call |
| `directive` | `<@span params='<#if a>hidden</#if>' />` | `params={"hidden": a}`: `true` writes the attribute, `false` writes nothing |
| `conditional` | `<#if x><#assign cond>data-c="1"</#assign></#if>` then `<@span params=cond />` | `<@span params={"data-c": x?then("1", false)} />`: `false` writes nothing, `""` writes `data-c=""` |
| `assigned-twice` (not in the fixtures) | `<#assign p1>data-a="1"</#assign>` … `<#assign p1>data-a="2"</#assign>` then `params=p1` | one assignment, or the map written in each call |
| `duplicate-param`, suggestion `use tooltip=…` | `<@button title='t' params='title="u"' />` | the macro writes `title` from its argument: `<@button title='t' tooltip='u' />`, or keep one |
| `dynamic-name` | `<@span params='${n}="x"' />` | one literal key per attribute: `params={"data-name": n}`; names are never data |
| `dynamic-key` (not in the fixtures) | `<@span params={k: "1"} />` | `params={"data-k": "1"}`, the key a literal |
| `duplicate-key` | `<@span params='data-a="1" data-a="2"' />` | keep the one the browser used (the first): `params={"data-a": "1"}` |
| `unclosed-quote` | `<@span params='data-a="1' />` | close the quote; the codemod converts it on the next run |
| `raw-string` (not in the fixtures) | `<@span params=r'data-a="1"' />` | a normal string literal, converted on the next run, or the map |

## Not refused, still to read

| Line | Means | Do |
|---|---|---|
| `INFO … params=params passed through` | a macro that forwards its own `params` | nothing |
| `INFO … is a map expression` / `is a map` | `params + {…}`, `c?then({…}, {})`, `(p!{}) + {…}`, or a variable assigned maps only | nothing |
| `INFO … params=<var> built elsewhere` | the variable comes from another file or a macro argument | rewrite it as a map where it is built |
| `WARN … macro option misplaced in params, … removed` | `addons` or `tab` in a params string: no HTML attribute | set the macro argument if the option was meant |
| `WARN … not a number for the numeric parameter <name>` | `params='min="00:00"'` on a macro whose `min` is a number | nothing: the key stays in `params` and is written as an attribute |
| `WARN … URL in a data attribute` | a `data-*` name ending in `url`, `href`, `src` or `action` | the script that reads it checks the scheme like `safeUrl()` |
| `WARN … dynamic value for a boolean parameter` | `params='disabled="${x}"'` kept in `params` | `disabled=x` when `x` is a boolean |
| `GUARD … EVENT_HANDLER` / `JAVASCRIPT_URL` | what the guard test refuses, inside or outside macro calls | the event-handler rows above |

## macro_defs.py

`tools/autoescape/macro_defs.py` prints `REFUSED <file>:<line> @<macro> <name>: <context> -> <suggestion>` and leaves
that parameter of the macro as it was (signature and body). Examples from `tests/fixtures/macro-defs/in/`.

| Line | Before | After |
|---|---|---|
| `REFUSED … params` (string use) | `<#local all = params + ' role="status"' />` then `${all?no_esc}` | `<#local all = params + {'role': 'status'} />` then `${htmlAttributes(all)}` |
| `REFUSED … badgeParams` (written in a value) | `data-x="${badgeParams}"` | a string parameter with its own name, or `${htmlAttributes(badgeParams)}` in the tag |
| `REFUSED … searchParams` (markup written as content) | `<#if searchParams?has_content>${searchParams?no_esc}</#if>` between two tags | not attributes: keep the string parameter and give it a `HtmlMarkup` from Java, or nested content |
| `REFUSED … attrs` (read by the body) | `<ul<#if attrs?has_content> data-n="${attrs?size}"</#if>>` | read `params` instead, then drop `attrs` from the signature |
| `WARN … params=<x> and attrs=attrs` | `<@box params=extraParams attrs=attrs />` | what callers put in `attrs` is now in the macro's `params`: pass `params=extraParams + params` if it belongs to this element |
| `WARN … attrs left in a call` | `<@box attrs={'role': 'note'} + extra />` | `<@box params={'role': 'note'} + extra />` |
