---
description: "Lutece 8 FreeMarker escaping contract beyond the template rules tables: output contexts the tables do not list, escape hatches and the guard test, rich text, HTML from Java, params names, data-lutece actions, JavaScript sinks"
paths:
  - "**/templates/**"
  - "**/web/**/*.java"
---

# FreeMarker Output Escaping — Lutece 8

Applies to the Lutece 8 level lutecepowers supports (`tools/v8-floor.conf`): a lutece-core that ships always-on
auto-escaping (LUT-33153).

The goal-by-goal table of what to write (macro `params`, behaviours, URLs from data, HTML from Java, rich text,
captures, JavaScript, i18n in scripts, entities in literals) and the checks that enforce it (TM14 to TM21, AE01) are in
`rules/template-back-office.md` and `rules/template-front-office.md`, section Auto-escaping. This file holds the rest
of the contract.

## Configuration

- `url_escaping_charset` is UTF-8: `${x?url}` takes no argument.
- The FreeMarker jar is 2.3.35 (library-freemarker 2.2), and so is the incompatible-improvements level:
  `AbstractFreeMarkerTemplateService` always builds its `Configuration` with `VERSION_2_3_35` (LUT-34849); the flag of
  `init( path, boolean )` is ignored. `?c` on a non-integer number writes the shortest exact form
  (`0.30000000000000004`, `Infinity`, `1E20`), valid JavaScript and JSON: a number a script receives through `?c` never
  relies on rounding.

## What to write, per output context

| Context | Write | Never |
|---|---|---|
| Attribute value | `title="${x}"`, always quoted | `title=${x}`: a space or `=` in the data adds an attribute |
| URL parameter | `href="page.jsp?id=${x?url}"` | `${x}` alone in a query string |
| CSS `url()` | `style="background-image:url('${cssUrl(x)}')"` | a number in a style property (`${n?c}`); any other data in `style` or `<style>`: use a class |
| Number in a script or an attribute | `${n?c}`; `${n?number?c}` when the value may be a string (a request parameter, a `List<String>` from Java) | `${n}`: the decimal separator follows the locale; `${s?c}` on a string writes a quoted `"0"` |
| JSON for a script | a JSON endpoint, or `data-x="${json}"` read with `JSON.parse( el.dataset.x )` | a JSON string written in `<script>` with `?no_esc` |
| HTML comment, `<style>` body, tag or attribute name | no data | |

`safeUrl( url, fallback='#' )` keeps a relative URL and the `http`, `https`, `mailto` and `tel` schemes, ignoring white
space and control characters when it reads the scheme; anything else returns the fallback. `cssUrl( url )` returns
`''` for a URL holding a quote, a parenthesis, a backslash, a space or `< >`.

A list of day numbers held as strings, written as numbers in a script:
`const days = [<#list days as d>${d?number?c},</#list>];`.

A default before a built-in takes parentheses: in `${x!'true'?c}` the `?c` applies to the literal and writes a quoted
string (`&quot;true&quot;` in a script). Write `${(x!true)?c}`, or a function returning a JavaScript boolean when the
value may be a boolean or a string (core `paginationJsFlag`, `paginationAdmin.ftl`).

`#dskey{key}` is replaced after the rendering (`AppTemplateService`), unescaped, like `#i18n{key}`: in an attribute
write `${dskey('key')}`, in a script string `'${dskey('key')?js_string?no_esc}'`.

## Escape hatches

- Never write `<#noautoesc>`, `<#outputformat>`, `<#ftl output_format=… auto_esc=…>`, `<#escape>`, `<#noescape>`,
  `?html`, `?xhtml`, `?xml`, `?rtf` or `?web_safe`.
- `?no_esc` is written only as `?js_string?no_esc` or `?json_string?no_esc` inside a `<script>` element, or on a value
  listed with its reason in the guard test (`rules/testing.md`). Each listed value is a review item: prefer
  `HtmlMarkup` in Java to a new entry.
- An i18n label that holds an entity (`&laquo;` in the paginator labels) is written `?no_esc` and listed, with its
  reason, in the guard test's `UNESCAPED_ALLOWED`.

## Rich text

- Stored as HTML: an editor with another format converts it on save and keeps its source apart if it needs it for
  editing. Older contents in another format: a one-time conversion script, or a fallback parser chosen by the prefix
  of the content (`IRichTextContentParser`, such as `BbcodeRichTextContentParser`, inactive until
  `editors.parser.bbcode.richTextPrefix` is set). No escaping on input.
- Each consumer reads it through `RichTextContentService`:

| Consumer | Write |
|---|---|
| Page or HTML mail rendered by a template | `${richText( x! )}`, never `?no_esc` |
| HTML mail or notification whose model is built in Java | `RichTextContentService.getMarkup( x )` (`HtmlMarkup.of( getContent( x ) )`: sanitized HTML, prefix handled) |
| Text consumer: SMS, subject, plain text mail, notification status, marker of a text notification | `RichTextContentService.getText( x )`: plain text, one line per paragraph, entities decoded; a string, escaped again if it goes back into HTML |

- The sanitizer keeps an `id` of the content as `user-content-<id>` (a letter, then up to 63 letters, digits, `-`,
  `_`; any other value is removed), and an anchor link `href="#<id>"` follows it. An id written by an author could
  otherwise take the name of an element or a global the page and its scripts use (DOM clobbering). A script or a link
  of the page that targets an anchor of a rich content writes the prefixed id.

## HTML from Java

- `HtmlMarkup.of( strHtml )`: HTML the application renders (a processed template, a fragment built from escaped
  parts). `HtmlMarkup.ofAll( listHtml )`: a list of such fragments. `HtmlMarkup.ofSanitized( strHtml )`: HTML from a
  user, passed through `XSSSanitizerService` first.
- The consumer that puts the value in the model marks it, and a test asserts the rendered output (tags kept, data
  escaped).
- The producer of such a `String` escapes the user values it assembles into it: plugin-workflow writes the task
  information (`getDisplayTaskInformation`) as markup (`HtmlMarkup.ofAll` in `WorkflowProvider`), so a task component
  that concatenates a value entered by a user renders a template or escapes that value.
- Markup (`TemplateHTMLOutputModel`) is not `Serializable`: never keep it in a session object; mark it when the model
  is built.
- A block capture `<#assign x>…</#assign>` is markup: its interpolations are escaped, and `?trim`, `==` and
  `?js_string` fail on it. An interpolation inside a string literal (`'a="${x}"'`) is not escaped.
- A value that may be a string or markup (a capture, a macro parameter that accepts HTML) is tested with
  `?is_markup_output` before any string built-in (`?starts_with`, `==`, `?trim`), as the core `button.ftl` does for
  `buttonIcon`: `<#if p?is_markup_output>${p}<#elseif p?starts_with('<svg')>${p?no_esc}<#else>…</#if>`.
- An SVG image that comes from data (a site property, a logo set in the back office) is written with the core
  method `${safeSvg( svg )}` (`SafeSvgMethod`, `SvgSanitizer`), never with `?no_esc`: it parses the SVG as XML and
  keeps the drawing elements and presentation attributes only (no script, `on*`, `href`, `style`, `id`,
  `foreignObject`, `url( )`). The HTML sanitizers do not fit SVG: OWASP drops `viewBox` and lets a self-closing
  `<path/>` swallow its siblings.
- A message of a bundle read from Java (`I18nService.getLocalizedString`) and put in the model, a `ReferenceList`, a
  title or a default label is text: its value holds no entity and no tag, it is escaped where it is written. Write the
  character: `labelAll=<All>`, not `&lt;All&gt;`; a no-break space, not `&nbsp;`. A `#dskey{…}` or `#i18n{…}` in it is
  replaced after rendering: reword it without braces.
- A model key is never named like a core macro (`code`, `messages`, `icon`, `link`, `button`…): the macro libraries
  are included in the main namespace, where a macro hides the model value of the same name. `${code}` then fails
  ("evaluated to a macro"), `code??` is always true and `messages?has_content` always false. Prefix the key
  (`state_code`, `import_messages`).
- Admin and site messages (`AdminMessageService`, `SiteMessageService`): the arguments are escaped before the i18n
  message is formatted. An argument that is HTML the application built is a `MessageHtml.of( strHtml )`
  (`fr.paris.lutece.portal.service.message.MessageHtml`, `Serializable`); `AdminMessageService.getFormattedList` returns
  one. Any other argument is shown as text.

## Macro attributes: `params`

The macros write their attributes with the core function `htmlAttributes( macroAttributes, params )`
(`fr.paris.lutece.portal.service.template.HtmlAttributesMethod`).

- Names are literals of the template, never data. Accepted: `aria-*`, `data-*` except `data-bs-sanitize` and
  `data-bs-allow-list`, and the HTML names of `NAMES_ALLOWED` in `HtmlAttributesMethod`. `attrs` is not used:
  everything goes in `params`.
- A name the macro writes itself is refused: use the macro parameter (`title`, `name`, `href`, `action`…), with
  `safeUrl()` for a URL from data; a class for the look, `cssUrl()` in a dedicated parameter for a dynamic image.
- Every value is escaped, markup included. `true` writes the attribute alone, `false` writes nothing.
- A markup value (a capture, `richText()`, `HtmlMarkup`) gives its text to the attribute, not its HTML. Rich content
  goes in the body of an element, never in an attribute read as HTML (`data-bs-content` or `data-bs-title` with
  `data-bs-html`).
- An argument the macro does not declare (`labelKey` on `@input`, `params` on `@code`) is taken by its
  `deprecated...` parameter: nothing is written but an HTML comment `wrong or deprecated argument(s)`. Check the
  `<#macro>` header.
- Never build attributes by concatenation: `'title="' + x + '"'`, `<#assign p = 'title="${x}"'>`.

## Behaviour without JavaScript in the template

No template writes an `on*` attribute or a `javascript:` URL, in HTML or in `params`. The core script
`lutece-actions.js`, loaded by the back-office and front-office page layouts, runs these attributes:

| Attribute | On | Does |
|---|---|---|
| `data-lutece-action="back"` | a link | goes back in the history when the previous page is on the site, else follows its `href` |
| `data-lutece-action="close"` | a link or a button | closes the window (a popup) |
| `data-lutece-action="hide-parent"` | a button | hides its parent element (a dismissible badge) |
| `data-lutece-action="skip"` | a link whose `href` is `#id` | moves the focus to that element of the page |
| `data-lutece-action="submit"` | a form field | submits its form when the value changes |
| `data-lutece-confirm="message"` | a link or a button | asks the message, cancels the click when refused |
| `data-lutece-fallback-src="url"` | an image | shows this relative URL when the image cannot load |

Any other behaviour is a listener (`addEventListener`) in the plugin's JS file.

## JavaScript

- Write data into the DOM through `textContent`, `value`, `setAttribute` (non-URL attribute) or
  `document.createElement`; never `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write` or jQuery
  `.html( )` / `.append( string )` with data.
- Text a script inserts into an editor (`insert_into_element` mode 2) is a JavaScript string:
  `'${text?js_string?no_esc}'`, never a hidden `<div>` the script reads back. Who escapes the text of mode 1, the core
  or the plugin that provides it, is an open point.
- A `data-*` value read back by JavaScript (`dataset`, `getAttribute`) is data again: the same sinks apply, and a URL
  read from it is checked like `safeUrl()` before it reaches `location` or `href`.

## Input: never escape at the entry

Escaping happens once, at output; request parameters arrive raw and are stored as typed (`rules/web-bean.md`,
Request parameters arrive raw). Validate each field instead (length, pattern, allowed values) and refuse what does
not fit.
