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

**NEVER use `mvn test` alone** — Lutece requires `lutece:exploded` (webapp explosion) + `antrun:run` (HSQL DB setup via `-Dlutece-test-hsql`) before tests can run.

## Reading the result

The global-pom configures surefire with `testFailureIgnore=true`: **BUILD SUCCESS does not mean the tests pass.** The verdict comes from `target/surefire-reports/*.txt`:

```bash
cat target/surefire-reports/*.txt | grep -h '^Tests run:' \
  | awk -F'[:,]' '{r+=$2; f+=$4; e+=$6; s+=$8} END {printf "Tests run: %d, Failures: %d, Errors: %d, Skipped: %d\n", r, f, e, s}'
```

Tests pass only when Failures = 0 and Errors = 0. No `target/surefire-reports/` directory means no test ran.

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

**Render test**: render the template (or the bean's view) with a payload per context in the model:
`"><svg onload=alert(1)>` in text and attributes, `javascript:alert(1)` and `JaVa\tScript:` in URLs, `</script>` and
`'` in script strings, `)` and `expression(` in CSS. Assert on the raw HTML, never on a decoded one: `&lt;svg`
present and no `<svg`, the refused URL replaced by the fallback; a `HtmlMarkup` value keeps its tags. Run it with
`portal.template.params.strict=true`, so a refused `params` name fails.

## Naming trap: LuteceTestCase

`LuteceTestCase` still runs, JUnit-3 style, every public method whose name starts with `test`. A JUnit 5
`@ParameterizedTest` named `testSomething( String value )` is then also called without arguments and errors with
"wrong number of arguments". Name parameterized tests without the `test` prefix (`rejectsBadInput( String value )`).
