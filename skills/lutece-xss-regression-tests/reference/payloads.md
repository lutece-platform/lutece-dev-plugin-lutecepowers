# Payloads per output context

Outputs rendered with FreeMarker 2.3.35 and its `incompatible_improvements` level, the HTML output format,
`ENABLE_IF_DEFAULT_AUTO_ESCAPING_POLICY`, `url_escaping_charset` UTF-8 and the core `safeUrl.ftl`, `cssUrl.ftl` and
`HtmlAttributesMethod( true )`. What each context must be written as: `rules/freemarker-escaping.md`. Put the payload
in the model value the fix protects; give the other values benign content.

## Escaping and functions (FreeMarker only)

| Context, written as | Payload | Raw output | Assert |
|---|---|---|---|
| HTML text, `${x}` | `"><svg onload=alert(1)>` | `&quot;&gt;&lt;svg onload=alert(1)&gt;` | raw contains the escaped form; Jsoup `svg, [onload]` empty |
| Quoted attribute, `title="${x}"` or `title='${x}'` | `"><svg onload=alert(1)>`, `'><svg onload=alert(1)>` | `title="&quot;&gt;&lt;svg …"`, `&#39;&gt;…` | same; an unquoted `title=${x}` lets `onload` through as an attribute |
| URL parameter, `?id=${x?url}` | `1&action=delete"` | `?id=1%26action%3Ddelete%22` | raw contains the encoded form |
| Whole URL, `href="${safeUrl(x)}"` | `javascript:alert(1)`, `JaVa\tScript:alert(1)`, ` javascript:alert(1)`, `data:text/html,x`, `vbscript:x` | `href="#"` (the fallback) | Jsoup `a[href=#]` present; no decoded `href` whose scheme, once `[\x00-\x20]` removed and lower-cased, is `javascript`, `data` or `vbscript` |
| Whole URL kept (control) | `https://example.org/a?b=1&c=2`, `page.jsp?id=1`, `mailto:a@b.fr` | `href="https://example.org/a?b=1&amp;c=2"` | Jsoup `attr( "href" )` equals the input |
| JavaScript string in `<script>`, `'${x?js_string?no_esc}'` | `</script><script>alert(1)</script>'` | `'<\/script><script>alert(1)<\/script>\''` | number of `<script>` elements equals a benign rendering; raw contains `<\/script>` and `\'` |
| same | `<!--` | `'\x3C!--'` | raw contains `\x3C!--` |
| same | `a` U+2028 `b` | `'a\u2028b'` (ASCII) | raw contains `\u2028` as six characters, not the separator |
| JSON string in `<script>`, `"${x?json_string?no_esc}"` | `</script>`, `<!--` | `<\/script>`, `\u003C!--` | as the JavaScript string |
| JSON for a script, `data-x="${json}"` | `{"a":"</script><script>alert(1)</script>"}` | `data-x="{&quot;a&quot;:&quot;&lt;/script&gt;…"` | Jsoup `attr( "data-x" )` equals the JSON; script count unchanged |
| CSS, `url('${cssUrl(x)}')` | `x') ; background:url(javascript:alert(1)`, `expression(alert(1))`, `images/a b.png`, `vbscript:x` | `url('')` | raw contains `url('')` |
| CSS kept (control) | `images/a.png`, `https://example.org/a.png` | `url('images/a.png')` | raw contains it |
| Markup from Java, `${x}` | `HtmlMarkup.of( "<p>Intro</p>" )`; the same HTML as a `String` | `<p>Intro</p>`; `&lt;p&gt;Intro&lt;/p&gt;` | both: the markup keeps its tags, the string is text |
| `params` value, `params={ "aria-label": x }` | `"><svg onload=alert(1)>` | `aria-label="&quot;&gt;&lt;svg …"` | raw contains the escaped form |
| `params` name refused | `{ "onclick": x }`, `{ "href": x }`, `{ "style": x }`, `'title="' + x + '"'` | strict mode: `TemplateModelException` "is not an allowed attribute of params", "params must be a map" | `assertThrows( TemplateException.class, … )` |

`cssUrl()` refuses a quote, a parenthesis, a backslash, a space or `< >`, and any scheme other than `http` and
`https` (`data:image/` kept): `vbscript:x` and `mailto:a@b.fr` come back as `''`. A test of a CSS fix asserts both.

## Rich text (LuteceTestCase)

`richText()` and `RichTextContentService.getMarkup( )` sanitize with the core policy (`OwaspXSSSanitizer`), which
needs the CDI container.

| Payload | Sanitized output | Assert |
|---|---|---|
| `<p><strong>B</strong> &amp; <em>i</em></p><script>alert(1)</script>` | `<p><strong>B</strong> &amp; <em>i</em></p>` | Jsoup `strong`, `em` present; `script` count equals a benign rendering |
| `<a href="javascript:alert(1)">x</a>`, `<a href="JaVa&#09;Script:alert(1)">x</a>` | `x` (link dropped, text kept) | no decoded `href` with a refused scheme |
| `<a href="https://example.org/f?id=1&amp;k=2">f</a>` | `<a href="https://example.org/f?id&#61;1&amp;k&#61;2" rel="nofollow noopener noreferrer">f</a>` | Jsoup `attr( "href" )` equals `https://example.org/f?id=1&k=2`; never the raw string |
| `<img src=x onerror=alert(1)>`, `<p onclick="alert(2)">c</p>`, `<svg onload=alert(1)>` | `<img src="x" />`, `<p>c</p>`, empty | Jsoup `[onerror], [onclick], [onload], svg` empty |
| `<p style="background:expression(alert(1))">s</p>`, `<style>…</style>` | `<p>s</p>` | raw does not contain `expression(` |

The exact sanitized string (`rel`, `&#61;`, `/>`, the allowed classes, roles and iframe hosts of
`portal.sanitizer.iframe.allowedHosts`) follows the policy: assert tags and decoded attributes, not the string.
