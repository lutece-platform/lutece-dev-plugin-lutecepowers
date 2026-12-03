---
description: "Lutece 8 dependency convergence: latest released global-pom 8.x as parent, Jakarta EE 10 pins, which test artifacts the parent manages, enforcer rules"
paths:
  - "pom.xml"
---

# Dependency Convergence — Lutece 8

## The Baseline

Lutece 8 targets **Jakarta EE 10** (`jakarta.platform:jakarta.jakartaee-api:10.0.0`, `provided`, declared in the parent). Every dependency must stay inside that generation.

| Spec | EE 10 — correct | EE 11 — do NOT introduce |
|------|-----------------|--------------------------|
| Servlet | 6.0 | 6.1 |
| CDI | 4.0.x | 4.1 |
| `jakarta.annotation-api` | 2.1.x | 3.0.0 |
| `jakarta.el-api` | 5.0.x | 6.x |
| `jakarta.validation-api` | 3.0.x | 3.1.x |
| `weld-junit5` | 4.0.5.Final (Weld 5.1.6) | 5.x (Weld 6) |

Pulling an EE 11 artifact in, usually by bumping a test library, silently drags the whole test classpath forward and breaks at runtime, not at compile time.

## Parent POM Version

Use the **latest released `lutece-global-pom` 8.x**. Read it from the release repository, never from memory:

```
https://dev.lutece.paris.fr/maven_repository/fr/paris/lutece/tools/lutece-global-pom/maven-metadata.xml
```

`scan-project.sh` writes it to `project.latestParent`. Always a released version, never a SNAPSHOT parent.

## What the Parent Manages

Declare these with coordinates and scope only. A local `<version>` re-creates the divergence the parent exists to prevent.
Their versions are those of the published global pom (`.../lutece-global-pom/<version>/lutece-global-pom-<version>.pom`,
`<properties>` and `<dependencyManagement>`), never copied here.

Managed for tests: `library-lutece-unit-testing`, `hibernate-validator`, `jaxb-runtime`, the EL implementation,
`jboss-logging`, `jakarta.el-api`, `jakarta.annotation-api`.

The EL implementation is `org.glassfish.expressly:expressly`, declared without version. `org.glassfish:jakarta.el` is not managed: declaring it yields a dependency without version and the build fails.

## Never redeclare what the core pins

A library the core (or the parent) declares with a fixed version (`library-workflow-core`, `library-freemarker`,
`library-core-utils`…, core `pom.xml`) comes transitively: do not declare it. A declaration in the plugin is nearer than
the core's pin and wins, and an open range `[4.0.0,)` resolves the highest version the repositories list, a SNAPSHOT
whose jar is not published included: plugin-workflow declared `library-workflow-core` `[4.0.0,)`, and the modules
depending on it resolved such a SNAPSHOT and failed to build (LUT-35124).

## Enforcer

A first execution requires Maven `[3.9,4.0.0)` and JDK 17 or later. A second execution runs on every scope except `provided`, test included:

- `requireUpperBoundDeps` **fails the build** when the resolved version of a transitive dependency is lower than what another dependency requires. `-Denforcer.dependencyRules.fail=false` turns it into a report, for diagnosis only.
- `banDuplicatePomDependencyVersions` fails on the same `groupId:artifactId` declared twice in one POM.

A third execution runs `dependencyConvergence`, which **reports only**, listing every divergence including the harmless ones.

## Reading an Enforcer Failure

```
Rule 0: ...RequireUpperBoundDeps failed with message:
Require upper bound dependencies error for org.jboss.logging:jboss-logging:3.4.3.Final
paths to dependency are:
  +-my-plugin:1.0.0-SNAPSHOT
    +-org.hibernate.validator:hibernate-validator:8.0.5.Final
      +-org.jboss.logging:jboss-logging:3.4.3.Final
```

Maven resolves the **nearest** declaration, not the highest. When two paths disagree, the shallower one wins and can downgrade a transitive dependency below what another library requires.

Fix it in this order:

1. **Align the real versions**: bump the library that pulls the old artifact. No override to maintain.
2. **Pin in the parent's `dependencyManagement`** if several plugins hit the same conflict. Inherited by the whole graph.
3. **`<exclusions>`** only to remove an artifact that must genuinely disappear. An exclusion does not resolve a version conflict: with several paths to the artifact, excluding one leaves the divergence; excluding all removes the class and produces a `NoClassDefFoundError` at runtime.

Do NOT widen `excludedScopes` to silence a failure. That is the check, not the noise.

A change of lutece-core that moves a library version (e.g. `library-core-utils` to 1.0.1-SNAPSHOT) moves `lutece-bom`
in the same push: the root `pom.xml` of `lutece-platform/lutece-platform` holds it as the property
`lutece.<artifactId>.version`. Otherwise `requireUpperBoundDeps` fails on every site built on the core `develop`.

A library or plugin never pins a library the core manages (`library-core-utils`, ...) to a fixed version: it declares
an open range whose lower bound is the line the core declares (`[1.0.1-beta-01,)` when the core holds
`1.0.1-SNAPSHOT`), or no version when the BOM or the core provides it. A fixed older version makes every project that
depends on both fail the dependency convergence rule (library-httpaccess LUT-34871, plugin-rest LUT-34862).

Open ranges belong to plugins, modules and libraries, where the BOM decides the resolved version: never flag or pin
them there. lutece-core and the BOM (`lutece-platform`) declare fixed versions, never a range, and each version they
name is published: a range or an unpublished version there breaks the build of the BOM and of the starters.

## Diagnosing

```bash
mvn dependency:tree -Dverbose -Dincludes=<groupId>:<artifactId>
mvn enforcer:enforce
```

`-Dverbose` shows the omitted-for-conflict branches, which is what identifies the winning path.

## Logging Backend

`jboss-logging` (used by Weld, SmallRye Config, Hibernate Validator) is a facade that picks its backend at first class load, in this order:

**JBoss LogManager → Log4j2 → SLF4J → Log4j 1.x → JDK**

On a Lutece classpath it selects `Log4j2LoggerProvider` natively, no bridge needed. Two consequences:

- If a dependency ever introduces `jboss-logmanager`, it takes priority over Log4j2 and silently diverts Weld / SmallRye / Hibernate Validator logs away from `log4j2.xml`. The enforcer will not catch it: a class arriving is not a version conflict. Force the backend with `-Dorg.jboss.logging.provider=log4j2` if needed.
- Those libraries log under `org.jboss.weld` / `io.smallrye.*`. With no explicit logger they inherit `<Root>`, which the test configuration sets to `ERROR`, so INFO and DEBUG are dropped. Add an explicit logger, or run with `LOG4J_LEVEL=debug`, when debugging CDI or config startup.
