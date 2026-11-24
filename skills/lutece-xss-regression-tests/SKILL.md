---
name: lutece-xss-regression-tests
description: "Use when an XSS fix in a Lutece plugin needs a regression test: render the template with special-character payloads and assert the escaped HTML output. Picks the test level (FreeMarker only or LuteceTestCase), the payloads of each output context, assertions that survive a sanitizer policy change, and checks the test fails without the fix. Triggers on 'XSS regression test', 'test de non-régression XSS', 'render test', 'test de rendu', 'escaping test', 'test d'échappement', 'payload', 'charge hostile'."
metadata:
  summary: "Write render tests that lock an XSS fix."
---

# Regression tests for an XSS fix

A fix (a `safeUrl()`, a `?js_string?no_esc`, a `HtmlMarkup`, a `richText()`, a quoted attribute) gets a render test:
the template rendered as the controller fills it, a hostile value in the protected key, the escaped output asserted.
The contract is `rules/freemarker-escaping.md`; the guard test and the build are `rules/testing.md`. Read both first.

## 1. Choose the level

| The fixed value goes through | Level | Test |
|---|---|---|
| a template, `safeUrl()`, `cssUrl()`, `?url`, `?js_string`, `HtmlMarkup`, a `params` map | FreeMarker only | plain JUnit 5 class, `reference/MyPluginXssRenderTest.java` |
| `richText()`, `RichTextContentService`, `HtmlMarkup.ofSanitized`, `XSSSanitizerService`, `i18n()`, a JspBean, XPage or include filling the model, stored data | core services (CDI, properties, database) | extends `LuteceTestCase`, the same render method plus `cfg.setSharedVariable( "richText", new RichTextContentMethod( ) )` |
| a Java method building HTML (a marker, a list) | plain unit test | `assertEquals` on the exact string: the plugin owns its escaping |

Prefer the lowest level that reaches the fix. A browser check (dialogs, console, injected scripts on the running
site) is the `lutece-e2e` skill, not a render test.

## 2. Build the test

Start from `reference/MyPluginXssRenderTest.java` (package, template path, model keys, stand-in macros to adapt; add
the license header of the plugin). Name it `<Subject>RenderTest` under `src/test/java/…/web/` (or `…/service/` for a
marker provider).

- The configuration is the one `AbstractFreeMarkerTemplateService` builds: HTML output format,
  `ENABLE_IF_DEFAULT_AUTO_ESCAPING_POLICY`, `setURLEscapingCharset( "UTF-8" )` (without it `?url` fails), number format
  `0.######`.
- The model is the controller's: same keys, same types. Read the JspBean or XPage: a value put as `String` and one put
  as `HtmlMarkup` render differently, and the test must use the one the code puts.
- Stand-ins only for the layout macros the template calls (`<#macro cTpl rest...><#nested></#macro>`). The protection
  under test is the real one: `safeUrl.ftl` and `cssUrl.ftl` read from the exploded core
  (`target/lutece/WEB-INF/templates/skin/themes/macros/utilities/functions/`, present after `lutece:exploded`),
  `new HtmlAttributesMethod( true )` as `htmlAttributes`, `RichTextContentMethod` as `richText`. A stand-in written
  in the test drifts from the core and tests itself.
- Template paths are relative to the module root (`webapp/WEB-INF/templates`), the working directory of the tests.
- `HtmlAttributesMethod( true )` is the strict mode: a refused `params` name fails the rendering, as with
  `portal.template.params.strict=true`.
- A render test that came with develop and builds a bare `Configuration` tests another escaping than the application's:
  give it the same configuration and shared variables before trusting its result (`rules/testing.md`, render test).

## 3. Pick the payloads

`reference/payloads.md` gives, per output context, the payloads, the raw output and the assertion. Put each payload
in the model key the fix protects, one context at a time, the other values benign:

- text and attributes: `"><svg onload=alert(1)>`, and `'><svg onload=alert(1)>` for single-quoted attributes;
- whole URLs: `javascript:alert(1)`, `JaVa\tScript:alert(1)`, ` javascript:alert(1)`, `data:text/html,x`;
- script strings: `</script><script>alert(1)</script>'`, `<!--`, U+2028;
- CSS: `x') ; background:url(javascript:alert(1)`, `expression(alert(1))`;
- rich text: `<script>`, `on*` attributes, `javascript:` links inside otherwise valid HTML.

Add one benign value that must come out unchanged (`https://example.org/a?b=1&c=2`, `<p>` in a `HtmlMarkup`): it
proves the fix does not break the page.

## 4. Assert

- Assert the value is written: the escaped form is in the raw HTML (`&lt;svg`, `<\/script>`, `url('')`). Without it a
  template that drops the value passes every absence check.
- Escaping on the raw HTML (`rules/testing.md`); structure on the parsed DOM with Jsoup (`org.jsoup`, a dependency of
  lutece-core): `doc.select( "svg, [onload]" ).isEmpty( )`, decoded `attr( "href" )`.
- Count the `<script>` elements against a benign rendering: the page template has scripts of its own, and an escaped
  script string still holds the text `<script>alert(1)` (`'<\/script><script>alert(1)…'`). "No `<script`" fails on
  both.
- Sanitized output (`richText()`, `getMarkup`): never an exact string. The policy adds `rel`, writes `=` as `&#61;` in
  a URL, closes `<img />`, and its allowed classes, roles and iframe hosts change with the core and
  `portal.sanitizer.iframe.allowedHosts`. Select the kept tags, the removed attributes and the decoded `href`. An `id`
  of the content comes out as `user-content-<id>`, and `href="#<id>"` as `href="#user-content-<id>"`
  (`rules/freemarker-escaping.md`, rich text): assert the prefixed form and the absence of the bare one.
- A refused `params` name: `assertThrows( TemplateException.class, ( ) -> render( … ) )`.
- JUnit 5 `@Test` on each method; in a `LuteceTestCase`, no `test` prefix on a parameterized method
  (`rules/testing.md`).

## 5. Prove it fails without the fix

Before keeping the test, run it on the code before the fix:

1. Revert only the fixed files: `git diff -- <files> > <patch>` then `git checkout -- <files>`, or
   `git show <base>:<file> > <file>` for a branch. Never `git stash`: the worktrees of a repository share one stash,
   two runs in parallel swap their changes.
2. Run the build of `rules/testing.md` and read `target/surefire-reports/`.
3. The test fails on the assertion of the fix. A `ParseException` (`?html` on a template not migrated), a missing
   template or a compile error proves nothing: adapt the test until the assertion itself fails.
4. Restore the fix (`git apply <patch>`), run again: green.

Report the failing assertion of step 3 with the test (ticket, review).

## 6. The guard test

When the fix keeps a `?no_esc` (a value built safe in Java), its entry in the whitelist of the guard test states the
reason, and the render test proves it: the hostile payload put where the value comes from, escaped or sanitized in
the output. The guard test itself is set up by `lutece-update-autoescape`.

## Not in this skill

- Finding the sinks and choosing the fix: `lutece-template-xss`. Migrating an artifact: `lutece-update-autoescape`.
- Browser and end-to-end checks on a running site: `lutece-e2e`.
- Writing the fix itself, and accessibility or performance tests: separate work, separate commits.
