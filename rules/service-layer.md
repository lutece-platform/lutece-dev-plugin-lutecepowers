---
description: "Lutece 8 service layer constraints: CDI scopes, injection, getInstance removal, events, configuration"
paths:
  - "**/service/**/*.java"
---

# Service Layer — Lutece 8

## CDI Scopes

- Singleton service: `@ApplicationScoped`
- Per-request service: `@RequestScoped`

## getInstance() — removed, never deprecated

Canonical statement of the rule; other files link here instead of repeating it.

- A plugin's own `getInstance()` is **deleted**, not bridged: no `@Deprecated` method returning `CDI.current().select( X.class ).get()`.
- One exception: a portlet home (`extends PortletHome`) keeps `public static PortletHome getInstance( )` returning `CDI.current( ).select( X.class ).get( )`, because its callers need an instance (`rules/dao-patterns.md` § Portlet Home, HM01).
- Migrate every caller: `@Inject` in CDI beans, `CDI.current().select( X.class ).get()` in non-CDI contexts (Home facades, reflection-instantiated classes, objects created with `new`).
- lutece-core keeps `@Deprecated( since = "8.0", forRemoval = true )` on 23 of its own `getInstance()` methods (`WorkflowService`, `SecurityTokenService`, `FileService`, `PortalMenuService`, `QueryListenersService`, `RSAKeyPairUtil`, `ExtendableResourceActionHit`…). Callers replace them with `@Inject` / `CDI.current().select()`. Check `DP01` reads the list in the core of the references.
- `SecurityService.getInstance()` and `AdminAuthenticationService.getInstance()` are **not** deprecated in core: calling them is fine.

## Injection

- Prefer `@Inject` field injection for services
- Use `CDI.current().select(IMyService.class).get()` only in static contexts (Home classes, objects created with `new`); a CDI bean injects what it looks up (CD08)
- Multiple implementations or a name known at run time, in a bean: `@Inject @Any Instance<IProvider> _providers`, then `_providers.stream( )` or `CdiHelper.resolve( _providers, strName )`; outside a bean: `CDI.current().select(IProvider.class).stream()`
- A CDI bean is never created with `new`: the container injects nothing into that instance, its `@Inject` fields stay null (`NullPointerException` at first use)
- A bean looked up by name (`CDI.current( ).select( X.class, NamedLiteral.of( strName ) ).get( )`) carries exactly that `@Named( "…" )`: without it the lookup throws `UnsatisfiedResolutionException` (WELD-001334), and in a daemon it ends the whole run
- An event, in a bean: `@Inject Event<X> _event`, then `_event.fire( x )` or `fireAsync( x )`

## CDI Eligibility — Decision Matrix

When migrating a class away from `getInstance()`, pick the pattern by class shape, not by habit:

| Class shape | Make it CDI bean? | Access pattern |
|---|---|---|
| Stateless service, no-arg constructor | ✅ `@ApplicationScoped` | `@Inject` (callers must be CDI) or `CDI.current().select(X.class).get()` |
| Stateful per-request object (constructor args, e.g. `executionId`, `nodeId`) | ❌ Impossible (no fixed identity) | `new XxxObject(...)` + dependencies via `private final X _x = CDI.current().select(X.class).get();` cached in field |
| Static utility / facade (all methods `static`) | ❌ No instance | `private static final X _x = CDI.current().select(X.class).get();` (matches Home pattern) |
| Daemon (`extends Daemon`, `<daemon-class>` in plugin.xml) | ❌ Instantiated by `Class.forName` in `DaemonEntry.loadDaemon` | Inline `CDI.current().select(X.class).get()` or cached field |
| Pipeline node / `@PipelineNodeType` | ❌ Instantiated via reflection by engine | Cached instance field with `CDI.current().select(...)` |
| Reflection / SPI loaded class | ❌ No CDI hook | Cached instance field |
| Tool / object with dynamic per-call args (`new GrepTool(datasets)`) | ❌ State varies per instance | Inline or cached `CDI.current().select(...)` |

**Rule of thumb:** if the class CAN be a CDI bean, it MUST be one. Programmatic lookup (`CDI.current()`) is reserved for classes that genuinely cannot be CDI-managed.

**Caching the lookup:** when calling `CDI.current().select(X.class).get()` more than once per instance, cache it in a `private final` (or `private static final`) field — repeated lookups walk the BeanManager. The cached reference is safe for `@ApplicationScoped` dependencies (singleton anyway).

**`final` and proxies:** a normal-scoped bean must be non-`final` with a non-private no-arg constructor only when it is resolved by its **concrete class** (`@Inject FooService`, `select( FooService.class )`). A bean resolved only through an interface may stay `final` (core and forms DAOs are `@ApplicationScoped public final class`).

## CDI Qualifiers (custom)

For custom `@Qualifier` annotations (e.g. `@BlockingIO`, `@Orchestration`), provide a nested `Literal` for programmatic lookup. The canonical CDI pattern triggers a misleading Eclipse warning ("annotation type should not be used as a superinterface for Literal") — it's the spec-mandated form. Suppress it:

```java
@Qualifier
@Retention( RetentionPolicy.RUNTIME )
@Target( { ElementType.METHOD, ElementType.FIELD, ElementType.PARAMETER, ElementType.TYPE } )
public @interface MyQualifier
{
    @SuppressWarnings( "all" )
    final class Literal extends AnnotationLiteral<MyQualifier> implements MyQualifier
    {
        private static final long serialVersionUID = 1L;
        public static final Literal INSTANCE = new Literal( );
    }
}
```

Usage: `CDI.current().select( SomeService.class, MyQualifier.Literal.INSTANCE ).get();`

## Code reached without a request

An indexer or a daemon calls page, portlet and content code with `request == null` (core `PageIndexer`:
`getPageContent( nIdPage, 0, null )`). A method that receives the request tests it before it reads a session, a
user or a role from it; a visibility or role check answers for an anonymous visitor when the request is null.

## Events (CDI)

- Fire synchronous: `_event.fire( new MyEvent( ... ) )` on an `@Inject Event<MyEvent> _event` in a bean, `CDI.current( ).getBeanManager( ).getEvent( ).fire( ... )` in static code only — triggers `@Observes` observers
- Fire asynchronous: `fireAsync( ... )` on the same objects — triggers `@ObservesAsync` observers
- With qualifier: `.select(new TypeQualifier(EventAction.CREATE)).fire(event)` or `.fireAsync(event)`
- Observe sync: `public void onEvent(@Observes MyEvent event) { }`
- Observe async: `public void onEvent(@ObservesAsync MyEvent event) { }`
- NEVER use deprecated `ResourceEventManager` or Spring event patterns
- `ResourceEvent` lives in `fr.paris.lutece.portal.business.event`; its accessors are `getIdResource()` and `getTypeResource()`

## Configuration

Canonical ordinal table; other files link here.

MicroProfile Config is the single read path: `AppPropertiesService` reads `ConfigProvider.getConfig()`. Highest ordinal wins:

| Ordinal | Source |
|---|---|
| 400 | System properties (`-D`) |
| 300 | Environment variables |
| 250 | `LuteceOverrideConfigSource` — `WEB-INF/conf/override/**/*.properties` |
| 150 | `LuteceConfigSource` — every other `WEB-INF/conf/**/*.properties` |
| 100 | `META-INF/microprofile-config.properties` (plugin defaults) |

- Static read: `AppPropertiesService.getProperty("key", "default")`
- Injected: `@Inject @ConfigProperty(name = "key", defaultValue = "x")`
- Datastore: `DatastoreService.getInstanceDataValue("key", "default")` is a database key-value store read explicitly by the caller. It is **not** a ConfigSource and does not override properties.
- A key written in a configuration file is the one the code reads, letter for letter: a key nothing reads is ignored without a log and the default applies (library-httpaccess reads `httpAccess.connectionTimeout`; `httpAccess.connexionTimeout` sets nothing). Grep the constant in the component before writing the key.
- A URL written in a mail or a notification is `AppPathService.getProdUrl( request )`: `lutece.prod.url`, the base URL of the request when it is empty. `init.webapp.prod.url` is the install default `http://127.0.0.1/lutece`, not the address of the site.

## One-shot actions

- Claim before writing anything: call the DAO's guarded `UPDATE` (`dao-patterns.md`, one-shot action). A lost claim
  means another request is doing it: return an information message and stop.
- No transaction spans the steps that follow (workflow state, history, e-mail): each one sits in a
  `try { … } catch ( RuntimeException e ) { reopen( ); throw e; }` that releases the claim, so a failure does not lock
  the resource for good. A history row a retry writes again uses a create-or-update, not a plain insert.
- A back-office action without a table to claim (send a newsletter) is guarded by a single-use token for that action:
  the confirmation page puts `getSecurityTokenService( ).getToken( request, "<action>" )` in a hidden field, the action
  starts with `validate( request, "<action>" )` and stops when the token is spent. Disabling the button in JS is comfort only.

## Signed links

A link that acts without a session (a workflow action by e-mail) carries an HMAC of its values joined by a separator,
compared in constant time:

```java
String strKey = CryptoService.hmacSHA256( String.join( ":", String.valueOf( nIdAction ), String.valueOf( nIdUser ),
        String.valueOf( lTimestamp ), String.valueOf( nIdResource ) ) );
boolean bValid = MessageDigest.isEqual( strKey.getBytes( StandardCharsets.UTF_8 ), strReceived.getBytes( StandardCharsets.UTF_8 ) );
```

Never `CryptoService.encrypt( nIdAction + nIdUser + … + strSecret, "SHA-256" )`: `int` and `long` operands are added
before the concatenation, so two sets of values with the same sum carry the same key. Never `StringUtils.equals` on a
signature, and check both values for null first. `hmacSHA256` keys with the application crypto key (core `CryptoService`).

## Session and administrator accounts

- No server state keyed by the session id (a map, a cache or a row keyed by `session.getId( )`, a captcha or upload
  store): `SecurityService.registerUser` gives the session a new id when a user signs in, and the entry is orphaned.
  Keep such state in session attributes, `changeSessionId` keeps them. An authentication module that registers the
  user again on each request passes a user with the same `getName( )`, otherwise the id changes each time.
- An administrator's password changes through `AdminUserHome.update( user, PasswordUpdateMode.UPDATE )`, an account is
  removed through `AdminUserHome.remove`: they end the back office sessions of that administrator
  (`AdminUserCredentialsService`). A write in SQL or through another DAO is seen only when the cache entry expires.

## Imports, exports and shared configuration

- An import (JSON of a form, a step) resolves every id of the file to an object of the same file, and checks all the
  references before it writes anything.
- An export run in the background gets a copy of the filters taken when the rights were checked, never the session
  objects the user can still change.
- An upload that replaces part of a shared configuration (a singleton, an application-scoped bean) is validated
  before the configuration changes: a refused save leaves it as it was.

## Stored files

- A file is read, copied and deleted through the file store provider that stored it. Keep the provider name with the key (a column next to it, as forms keeps it with each response), or write and read through one fixed provider name; never read it through another provider, the default one included. The database file store deletes a file only for the provider recorded in its origin (`core_file.origin`, core LUT-35924): a delete through another provider is refused and logged.
- `FileImagePublicService` serves only the files stored through `publicImageFileStoreProvider`; an image shown publicly is stored through that provider.
- The filegenerator provider serves only its own temporary files: it is not a general-purpose provider.

## Cache Integration

- Extend `AbstractCacheableService<K, V>` for cacheable services
- Invalidate on mutations: `_cache.remove(key)` or `_cache.removeAll()`
- Fire cache events via CDI on reset
