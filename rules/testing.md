---
description: "Lutece 8 build and test commands, JUnit 5 conventions, test base classes"
paths:
  - "**/test/**/*.java"
  - "pom.xml"
---

# Build & Test — Lutece 8

## Build Commands

| Goal | Command |
|------|---------|
| Compile only (skip tests) | `mvn clean install -Dmaven.test.skip=true` |
| Full build with tests | `mvn clean lutece:exploded antrun:run -Dlutece-test-hsql test -q` |

**NEVER use `mvn test` alone** — Lutece requires `lutece:exploded` (webapp explosion) + `antrun:run` (HSQL DB setup via `-Dlutece-test-hsql`) before tests can run. Without `-Dlutece-test-hsql` the HSQL driver is missing and the database tests read 0 rows **without failing**; without `lutece:exploded` the configuration is missing (`SRCFG02000`).

## Reading the result

`lutece-global-pom` up to 8.0.x configures surefire with `testFailureIgnore=true`: **BUILD SUCCESS does not mean the tests pass.** From `lutece-global-pom` 8.1.0-SNAPSHOT (develop) the setting is gone and a failing test fails the build; until a project moves to that parent, the verdict comes from `target/surefire-reports/*.txt`:

```bash
cat target/surefire-reports/*.txt | grep -h '^Tests run:' \
  | awk -F'[:,]' '{r+=$2; f+=$4; e+=$6; s+=$8} END {printf "Tests run: %d, Failures: %d, Errors: %d, Skipped: %d\n", r, f, e, s}'
```

Tests pass only when Failures = 0 and Errors = 0. No `target/surefire-reports/` directory means no test ran.

A guard test written for a defect the artifact does not have passes on the base branch too: say so in the report,
never weaken the base to force a red.

## Before delivering a site image

Start the image on a fresh, empty database of the engine it will run on (at least the target environment's, ideally
each supported one: MariaDB, MySQL, PostgreSQL), then read the server log: the deployment message (`CWWKZ0001I` on
Open Liberty) and no `Error instantiating plugin`. Green unit tests on HSQLDB do not prove the startup on another
engine (`rules/sql-liquibase.md`).

## JUnit 5

- `@Test` from `org.junit.jupiter.api.Test` (NOT `org.junit.Test`) on every test method. `LuteceTestCase` still runs un-annotated `testXXX()` methods through a `@TestFactory`, but that compatibility net is not a target: `verify-migration.sh` fails (TS06) on any test method without `@Test`
- Assertions from `org.junit.jupiter.api.Assertions` — message parameter is LAST: `assertEquals(expected, actual, "msg")`
- `@BeforeEach` / `@AfterEach` (NOT `@Before` / `@After`)
- `@BeforeAll` / `@AfterAll` (NOT `@BeforeClass` / `@AfterClass`)
- `@Disabled` (NOT `@Ignore`)

## POM Dependency

`library-lutece-unit-testing` MUST be present in `pom.xml` — it provides `LuteceTestCase`, mock classes, and Weld-testing support:

```xml
<!-- Required — test base classes, mocks, Weld-testing -->
<dependency>
    <groupId>fr.paris.lutece.plugins</groupId>
    <artifactId>library-lutece-unit-testing</artifactId>
    <type>jar</type>
    <scope>test</scope>
</dependency>

<!-- Optional — add if tests use bean validation, Jakarta EL, or JAXB.
     EL implementation: org.glassfish.expressly:expressly (managed by the parent). -->
<dependency>
    <groupId>org.hibernate.validator</groupId>
    <artifactId>hibernate-validator</artifactId>
    <scope>test</scope>
</dependency>
<dependency>
    <groupId>org.glassfish.expressly</groupId>
    <artifactId>expressly</artifactId>
    <scope>test</scope>
</dependency>
<dependency>
    <groupId>org.glassfish.jaxb</groupId>
    <artifactId>jaxb-runtime</artifactId>
    <scope>test</scope>
</dependency>
```

Versions are managed by the Lutece global POM — do NOT specify `<version>` for these.
See `dependency-convergence.md` for the Jakarta EE 10 baseline and the enforcer rules.

## Test Base Classes

- Business layer tests: extend `LuteceTestCase` (from `library-lutece-unit-testing`)
- Web layer tests: extend `LuteceTestCase`, use `MockHttpServletRequest` from `fr.paris.lutece.test.mocks` (NOT `org.springframework.mock`)

## Mocking

- Use `MockHttpServletRequest` / `MockHttpServletResponse` from `fr.paris.lutece.test.mocks`
- NEVER use `fr.paris.lutece.test.MokeHttpServletRequest` (v7 legacy, removed in v8)
- For CDI beans in tests, use `@Inject` with Weld-testing or `CDI.current().select()`
- The `MockHttpServletResponse` of lutece-unit-testing does not record `sendError`: `getStatus( )` returns 0. To assert a 403 or a 429, wrap it in an `HttpServletResponseWrapper` that keeps the code passed to `sendError`
- A check reached through a filter (authentication, token, access) is proved by a test that goes through the filter (`doFilter` with a mock request and chain) and asserts the refusal: a test that calls the service directly does not prove the request reaches it (core `AdminSessionCredentialsTest.testFilterRefusesTheSessionAfterAPasswordChange`)

## Escaping guard test and render test

An artifact with templates carries a guard test over `webapp/WEB-INF/templates`, modelled on the core
`FreeMarkerAutoEscapeTest`, and a render test for each value a fix protects (`rules/freemarker-escaping.md`).

**Guard test**, one test method per check of the core model:
- every template parses with the HTML output format and `ENABLE_IF_DEFAULT_AUTO_ESCAPING_POLICY`;
- no template escapes by hand (`?html`, `<#noautoesc>`, `<#outputformat>`…);
- every `?no_esc` matches an entry of a whitelist that states its reason;
- `?js_string?no_esc` sits inside a `<script>` element; interpolated attribute values are quoted;
- `testNoParamsInterpolateAValueInAString`: no `params` is a string built from a value;
- `testNoEventHandlerNorJavaScriptUrl`: no event handler and no `javascript:` URL. Copy its patterns, applied to the
  source once FreeMarker comments and `<#if>` / `<#elseif>` conditions are removed (`(?s)<#--.*?-->|<#(?:if|elseif)\b[^>]*>`):
  - `EVENT_HANDLER`: `(?i)(?<![\w.-])on[a-z]+\s*=\s*["'\\]|['"]on[a-z]+['"]\s*:\s*['"]`
  - `JAVASCRIPT_URL`: `(?i)javascript\s*:`

The plugin copy walks `.html`, `.ftl`, `.xml` and `.txt` (the core renders every extension with the HTML output
format), and `testNoTemplateEscapesByHand` removes the XML declaration (`<\?xml\b[^>]*\?>`) before looking for `?xml`.
It adds these methods, on the source once FreeMarker comments are removed; `MACRO_CALL` is
`<@[\w.]+(?:[^>"']|"[^"]*"|'[^']*')*>`:
- `testNoEntityInMacroArguments`: no `&name;`, `&#n;` or `&#xh;` in a quoted argument of a `MACRO_CALL`
  (`(["'])[^"']*&(?:[a-zA-Z]+|#\d+|#x[0-9a-fA-F]+);[^"']*\1`): the macro escapes it a second time.
- `testNoMarkupInMacroArguments`: no tag in a quoted argument of a `MACRO_CALL` (`(["'])[^"']*</?[a-zA-Z][^"']*\1`):
  it shows as text. The markup goes in a capture (`<#assign x>…</#assign>`) given to the macro.
- `testWholeUrlsGoThroughSafeUrl`: `(?i)(?<![\w:-])(?:href|src|action|formaction)\s*=\s*["']\$\{(?!\s*safeUrl\s*\()[^}]*\}`
  finds nothing.
- `testQueryValuesAreUrlEncoded`: in a `MACRO_CALL`, `[?&][\w.-]+=\$\{(?![^}]*\?(?:url|c)\})[^}]*\}` finds nothing.
- `testIdentifiersAreWrittenAsNumbers`: each interpolation of the artifact's identifiers (`id_form`, `idFieldEntry`…)
  ends with `?c}`, and an unquoted macro argument given one (`default_value=id_form`) ends with `?c`: the locale writes
  `1 234`, and a selected value no longer matches its option.
- `testScriptSnippetValuesAreJavaScriptEscaped`: a template the caller writes inside a script (the tracking code the
  core `cConsent` macro puts in the consent platform script) is listed in `SCRIPT_SNIPPETS`, with its reason, and each
  of its interpolations matches `\$\{[^}]*(?:\?js_string\?no_esc|\?c)\}`.

**Render test**: render the template (or the bean's view) with a payload per context in the model:
`"><svg onload=alert(1)>` in text and attributes, `javascript:alert(1)` and `JaVa\tScript:` in URLs, `</script>` and
`'` in script strings, `)` and `expression(` in CSS. Assert on the raw HTML, never on a decoded one: `&lt;svg`
present and no `<svg`, the refused URL replaced by the fallback; a `HtmlMarkup` value keeps its tags. The output of
the sanitizer (`richText()`, `getMarkup`) is not stable text (added `rel`, `=` written `&#61;`): check its structure and
attribute values on the parsed DOM (Jsoup), and the escaping on the raw HTML. Run it with
`portal.template.params.strict=true`, so a refused `params` name fails.

A render test that builds its own `Configuration` (no Lutece context) sets what `AbstractFreeMarkerTemplateService`
and `AppTemplateService` set, or it tests another escaping than the application's: the incompatible-improvements level
`VERSION_2_3_35` (the version of the FreeMarker jar), the HTML output format with
`ENABLE_IF_DEFAULT_AUTO_ESCAPING_POLICY`, `setNumberFormat( "0.######" )`, `setURLEscapingCharset( "UTF-8" )`
(without it `?url` fails), and the shared variables the templates call: `richText` (`RichTextContentMethod`),
`htmlAttributes` (`new HtmlAttributesMethod( true )`, strict). The core macros come from the exploded webapp
(`tools/ensure-exploded.sh`), loaded after the artifact's templates. A test that goes through an MVC bean
(`processController`) needs `hibernate-validator` and `expressly` in test scope; a `Question` of plugin-forms it
creates sets `columnTitle` (`forms_question.column_title` is `NOT NULL`). An artifact without tests adds
`library-lutece-unit-testing` (POM Dependency above); when the enforcer then reports two versions of
`library-core-utils`, exclude it from `library-lutece-unit-testing` and keep the one the core brings.

**Rendering snapshots**: a template change meant to keep the output (migration, optimisation) is checked offline
against reference HTML with `tools/snapshots/render-snapshots.sh` (usage in its header).

**Snapshots or template regression**: the two tools answer different questions.
- `tools/snapshots/render-snapshots.sh`: any artefact (plugin, module, library, core). The cases are the templates
  and JSON models you write, the references are kept with them, and a hostile variant (`@hostile`) proves the
  escaping. For a change of the artefact's own templates, and behind the opt-in render-snapshots hook.
- `tools/template-regression` (its README): lutece-core only, no reference to maintain. `macros/run-macros.sh` renders
  every core macro with its argument variants on a reference revision and on the working tree; `pages-e2e.js` and
  `compare-snapshots.py` crawl a running instance, the core or a site, before and after. For a change of the core
  macros, or to see what a core change does to whole pages, plugins included.

A change of core macros that plugins call uses both: the macro run for the core, then the plugins' snapshots rendered
against the changed core templates (`--core`).

## Naming trap: LuteceTestCase

`LuteceTestCase` still runs, JUnit-3 style, every public method whose name starts with `test`. A JUnit 5
`@ParameterizedTest` named `testSomething( String value )` is then also called without arguments and errors with
"wrong number of arguments". Name parameterized tests without the `test` prefix (`rejectsBadInput( String value )`).

`LuteceTestCase` extends JUnit 5 `Assertions` and adds the JUnit 3 order `assertNotNull( String message, Object o )`:
`assertNotNull( strValue, "message" )` with a `String` value matches both and does not compile (ambiguous). Cast the
value: `assertNotNull( (Object) strValue, "message" )`.

A MicroProfile Config property read at each call (`SecurityUtil.getRealIp` and `lutece.security.trustedProxies`,
`CryptoService`) is set in a test with `System.setProperty`, removed with `System.clearProperty` in a `finally` or
`@AfterEach` so that it does not leak into the next test (core `CryptoServiceTest`).

An `AdminUser` registered in a test without a row in `core_admin_user` is signed out by
`AdminAuthenticationService.getRemoteUser` (authentication filter, `logoutUser`): insert the user, or read it with
`getRegisteredUser` / `AdminUserService.getAdminUser`. To assert the mails a plugin sends, a `@TestAlternative`
`IMailQueue` in its own `src/test` records them (pattern of the core `AlternativeMockMailQueue`).
