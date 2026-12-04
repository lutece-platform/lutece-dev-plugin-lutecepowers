---
description: "Lutece 8 global Java conventions: Jakarta EE, CDI, forbidden patterns"
paths:
  - "**/*.java"
---

# Java Conventions — Lutece 8

## Jakarta EE (NOT javax)

- ALL imports must use `jakarta.*` — NEVER `javax.servlet`, `javax.inject`, `javax.annotation`, `javax.persistence`
- `javax.xml.*`, `javax.crypto.*`, `javax.sql.*` are fine (part of JDK, not Jakarta)

## CDI (NOT Spring)

- NEVER use `SpringContextService.getBean()` — use `@Inject` or `CDI.current().select()`
- NEVER use Spring annotations (`@Autowired`, `@Component`, `@Service`, `@Repository`, `@Configuration`)
- NEVER import from `org.springframework.*`
- Use `@ApplicationScoped`, `@RequestScoped`, `@SessionScoped` from `jakarta.enterprise.context`
- Use `@Inject` from `jakarta.inject`
- Use `@Named` from `jakarta.inject` for beans referenced by name (JSP EL, producers)
- `final` on a CDI bean is fine when the bean is only resolved through its interface; drop `final` and add a non-private no-arg constructor only when the concrete class is injected or looked up

## Forbidden Libraries

- `net.sf.ehcache` — replaced by JCache (`javax.cache`)
- `org.quartz-scheduler` in a plugin — a plugin writes a daemon, scheduled by the core (`DaemonScheduler`, `ManagedScheduledExecutorService`). Cluster-wide scheduling is a site choice: the site adds `plugin-quartz-scheduler`, which replaces the core daemon executor and carries Quartz itself
- `net.sf.json-lib` — replaced by Jackson (`com.fasterxml.jackson`)
- `org.apache.commons.fileupload` — replaced by `fr.paris.lutece.portal.service.upload.MultipartItem` (library-core-utils)
- `org.glassfish.jersey` — use standard JAX-RS (`jakarta.ws.rs`)

## DAOUtil

- ALWAYS use try-with-resources: `try ( DAOUtil daoUtil = new DAOUtil( SQL, plugin ) )`
- NEVER call `daoUtil.free()` manually

## Logging

- Use `AppLogService.getLogger( )` (Log4j2 `lutece.application` logger)
- Use parameterized messages: `AppLogService.getLogger( ).debug( "Found {} items", count )` — NOT string concatenation (LG01)
- `isDebugEnabled()` guard is unnecessary with parameterized logging (LG02)

## Maps keyed by an id

- `map.computeIfAbsent( nId, k -> new ArrayList<>( ) )`, never `ArrayList::new` (nor `HashMap::new`, `HashSet::new`): on an `Integer` key the reference resolves to `new ArrayList( int capacity )` and allocates the id as capacity (`OutOfMemoryError` on a large id)

## Lists that callers modify

- `Stream.toList( )`, `List.of( )` and `Collections.unmodifiable…` return lists that throw on `add`. A list kept in the session, held by a business object whose getter callers add to (`getUser( ).getUserWorkgroups( ).add( … )` in the core `AdminWorkgroupJspBean`), or handed to code that may change it is built with `Collectors.toCollection( ArrayList::new )`; a test changes the object after the operation that rebuilt it

**NON NEGOCIABLES RULES**
- javadocs on each methods.
- no inline comments in methods.