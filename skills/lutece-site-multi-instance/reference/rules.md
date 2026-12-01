# Rules, with the evidence

Each rule was observed on minikube or podman with two or three replicas behind ingress-nginx, unless stated.

- **Session library = every jar of the war**, not the Hazelcast jar alone. The members also host the Lutece caches created by the
  clients; to migrate a partition they must resolve Lutece types (`DataEntity`…). With the Hazelcast jar only: `Could not resolve
  type`, rebalancing aborted, sessions lost on rolling restart.
- **`writeContents="GET_AND_SET_ATTRIBUTES"`** is mandatory: the default only replicates `setAttribute`; `@SessionScoped` beans
  modified in place (multi-step forms) are lost on a node switch while login keeps working, which hides the problem.
- **`writeFrequency` left at `END_OF_SERVLET_SERVICE`** (the default): the session is written at the end of every request and
  the other replica reads a value set on the first one at once (30 out of 30, no delay). With `TIME_BASED_WRITE` (10 s) the
  other replica saw it 0 times out of 30 at once and 1 out of 30 after 2 s: a write only happens at the end of a request whose
  last write is older than the period, so a change can stay unreplicated; `MANUAL_UPDATE` never writes (Lutece never calls
  the manual sync). Both lost the back office login and 47 to 97 % of the form journeys, even with affinity by a hash of
  `JSESSIONID` (2 Hazelcast members behind nginx; Playwright and k6).
- **`-Dhazelcast.jcache.provider.type=member`** in `jvm.options` (JVM system property): without it the provider loaded by
  `sessionCache-1.0` starts as a client and there is no member.
- **`include` location**: a variable used in an `<include location>` must come from `bootstrap.properties`
  (`liberty.bootstrap.*` in the pom), not from `configDropins`.
- **Member cache configuration: by exact name, never `"*"`**. A `"*"` entry also matches the session caches of OpenLiberty:
  on a cluster started from zero, `SESN0307E Incompatible cache key types` and the application does not start; a rolling
  restart hides it, the running members keeping the session caches already created (verified on minikube). A Lutece cache
  declared by its JCache name (the Lutece name without spaces: `DatastoreCacheService`, `formsCacheService`) is created from
  that declaration, which replaces the Lutece configuration of the cache: lifetime, size and backups are all set there.
  Without `library-cache-hazelcast` it is the only way to size a Lutece cache under Hazelcast (verified: `formsCacheService` at 20,000 entries, same throughput
  and CPU as without it).
- **Lifetimes and sizes under Hazelcast**: the Lutece lifetime of a cache is its JCache expiry
  (`CreatedExpiryPolicy`, 3600 s by default, 86400 s for `formsCacheService`; eternal for the caches Lutece declares
  eternal). The JCache configuration carries no size: `library-cache-hazelcast` (managed by the BOM, in the `cluster`
  profile only) sets `maxElementsInMemory` of each cache as its entry count, LRU, on the member:
  `core.cache.status.<JCache name>.maxElementsInMemory` (properties or datastore), else
  `lutece.cache.default.maxElementsInMemory` (`caches.properties`, 10,000). The size is applied when the cache is created in
  the cluster: a new size needs every replica stopped. Verified on 3 podman replicas: 10,000 by default, 1,000 for
  `LuteceUserCacheService`, 100,000 for the oauth2 version cache, 20,000 for `formsCacheService` set by its key.
  Without the library every cache holds 10,000 entries LRU. The near
  cache is not invalidated by an expiry or an eviction on the member (Hazelcast documentation): its
  `time-to-live-seconds` (600 in `templates/hazelcast-client-config-api-mode.yaml`) stays below the shortest member lifetime.
  Data changed outside Lutece is then stale for at most member lifetime + near-cache lifetime (measured: 40 s with 30 + 20 s).
  Measured with both (k6, 45 users, 3 replicas, three runs): 28.2, 32.5, 34.9 req/s, p95 1.9, 1.3, 1.04 s, 185 to 146 ms of
  CPU per request, no error.
- **OpenLiberty session caches: defaults**. Declared on the member with their types (`com.ibm.ws.session.attr.*`: key
  `java.lang.String`, value `[B`; `com.ibm.ws.session.meta.*`: `java.util.ArrayList`) they start from zero without error,
  but an asynchronous backup measured no gain (39.2 req/s and 70 ms of CPU per request against 35.7 and 72) and can lose
  the last session write when a pod stops: keep the synchronous backup.
- **Near cache required, `OBJECT`, `INVALIDATE`** (k6, 16 users, 2 replicas, third run, CPU per request from the pods):

  | Client near cache | req/s | CPU / request |
  |---|---|---|
  | none | 2.2 | 1,669 ms |
  | `BINARY` | 33.2 | 97 ms |
  | `OBJECT` | 37.2 | 78 ms |
  | `OBJECT`, `time-to-live-seconds: 600` | 34.7 - 35.7 | 72 - 83 ms |
  | `OBJECT`, `local-update-policy: CACHE_ON_UPDATE` | 37.3 | 76 ms |
  | `OBJECT`, `cluster-routing: SINGLE_MEMBER` | 32.6 | 90 ms |

  The lifetime costs nothing measurable; `CACHE_ON_UPDATE` gains nothing on a read-mostly site; `SINGLE_MEMBER` loses on
  every run (keep the default `ALL_MEMBERS`). `OBJECT` returns the same instance to every reader of the pod (Ehcache returns a
  copy): code that modifies an object read from a cache changes it for the concurrent requests of the pod. Forms does
  (sorted lists of the multiview: `ConcurrentModificationException`, "Internal error", seen on minikube with two concurrent
  displays): `formsCacheService` gets its own near cache entry in `BINARY` (a copy per read, +5 % CPU, no exception on 3
  replicas), the other caches stay `OBJECT`. Another cache whose plugin modifies what it reads gets the same entry.
- **Cache screen of the back office**: the state of each cache is saved and every replica
  reloads it every `lutece.cache.status.refreshSeconds` (30 by default with a shared provider, 0 with Ehcache): a cache
  enabled or disabled on one replica is in the same state on the others within 35 s (verified both ways on 3 replicas), and
  a value written through a replica where the cache is disabled is still removed from the shared cache.
- **`hazelcast.shutdownhook.enabled: false`** on the member: the default JVM hook closes the member while OpenLiberty still
  serves the requests in flight (`The cache closed`, 500 errors during a rolling update, measured on minikube: 16 errors on
  7,300 requests, 0 without the hook). OpenLiberty then closes the member gracefully when it stops `sessionCache-1.0`.
- **Liberty thread pool bounded, sized under the target load** (`<executor coreThreads="${executor.threads}" maxThreads="${executor.threads}"/>`,
  `executor.threads` set in `server.xml` by the site; an `EXECUTOR_THREADS` environment variable overrides it: keep it out of
  the deployment, except to adjust a release before the site is rebuilt). Every figure below is a measure of one
  configuration, the example Forms site: the values depend on the site (plugins, journeys, outgoing calls, SQL, uploads,
  data volume) and its infrastructure, they are a starting point, never values to copy. 12 threads for a 2 CPU limit, measured with 3
  replicas on the 11-step declaration form (k6 arrival rate, 1 to 3 s of think time): at 210 declarations/min, p99 6.1 s with
  4 threads (17 requests unanswered in 60 s), 2.8 s with 8, 2.3 s with 12, 1.8 s unbounded, CPU per request the same (117 to
  120 ms); below 150/min the four settings are equal. Too few threads queue requests while the CPU is free (Forms requests
  wait on the database, Hazelcast and files). Unbounded, Liberty used 4 to 12 threads per replica at 210/min and grew to 40
  at saturation: 12 keeps most of its latency and stops that growth. The count depends on the site (slow outgoing calls,
  heavy SQL), the pod size and the CPU the node really gives: replay a realistic journey at the expected peak with two or
  three values and keep the best p99 without errors; p99 rising with the pod CPU under its limit means requests wait for a
  thread (raise it), the pod CPU at its limit means add replicas. Larger pods: start at 6 threads per CPU of limit and
  measure.
- **`persistTimeout` above the load balancer keep-alive** (`<httpOptions persistTimeout="75s"/>` in `server.xml`): Liberty closes
  idle connections after 30 s, ingress-nginx reuses its upstream connections up to 60 s; a POST sent on a connection Liberty has
  just closed gets a 502, nginx does not retry it (seen once in 7,500 k6 journeys).
- **Client address behind the ingress** (`<remoteIp />` in the `httpEndpoint`): without it `getRemoteAddr()` returns the
  ingress address for every user, and the upload DOS Guard of the core (`lutece.upload.dosguard.minInterval`, one upload
  above 10 KB every 2 s per address) throttles all users together: 387 of 411 uploads refused (500) for 10 users with
  distinct addresses on minikube, 0 with `remoteIp`. Liberty reads `X-Forwarded-For` only from a proxy in the private ranges
  (default `proxies`); ingress-nginx replaces a client-supplied `X-Forwarded-For` by default, so a forged header changes
  nothing (verified). With a load balancer in front of the ingress, `use-forwarded-headers` must be set on ingress-nginx.
- **Trusted proxies for Lutece** (`lutece.security.trustedProxies` in `conf/override/lutece.properties`: the addresses or
  CIDR ranges of the ingress and load balancers). Lutece reads `X-Forwarded-For` itself, `SecurityUtil.getRealIp` of
  library-core-utils, for every count by address (login locks when `access_failures_max_ip` is set, the upload DOS
  guard, the limits of the anonymous forms); mylutece uses the same method. Unset or empty, the header is ignored and
  every user has the address of the proxy (or, with Liberty `remoteIp`, the address Liberty resolved); set, it is read
  only from those proxies.
- **`hazelcast.cache.invalidation.batch.enabled: false`** on the member: otherwise near-cache invalidations are batched and a
  change takes seconds to be visible on the other replicas.
- **Liquibase**: run migrations from one instance only. Disable at startup with `-Dliquibase.enabled.at.startup=false` in
  `JVM_ARGS` (the `LIQUIBASE_*` environment names are reserved by Liquibase; a system property wins over `conf/override`).
  On a fresh database and after each new war: one replica with `true`, wait until it is ready, then the replicas with
  `false` (`templates/kubernetes-migration.yaml`). With `false` everywhere, a fresh database gets no table.
  A replica killed during a migration leaves `DATABASECHANGELOGLOCK` locked: stop every replica, release the lock, start
  one replica.
- **`plugins.dat`**: on a fresh database only the plugins listed there are installed (one line per `<name>` of the war descriptors plus `core_extensions`; keep `installed=0` only for a plugin the site wants off). A dependency may ship its own file that
  overwrites the core one: the site ships its own (`<plugin>.installed=1` per plugin; names with spaces cannot be listed).
  Generate it from the assembled war with `site_check.py plugins-dat <war>`; SI40-SI44 compare it with the war.
- **Forms Lucene index on a shared volume** (`ReadWriteMany`, mounted on the parent directory `/opt/data/lucene`, with
  `forms.internalIndexer.lucene.indexInWebapp=false`, the plugin default, and
  `-Dforms.internalIndexer.lucene.indexPath=/opt/data/lucene/plugins/forms/index` in `JVM_ARGS`: the default path,
  `java.io.tmpdir/plugins/forms/index`, is local to the pod; `fsGroup: 0` lets OpenLiberty, user 1001 group 0, write). Not optional: the back office authorization on a form response searches the
  local index, so with one index per pod the response detail shows "access denied" as soon as the request changes pod (verified on
  minikube).
- **Data changed outside Lutece** (SQL script, restore): the Lutece caches live in Hazelcast and survive a rolling restart
  as long as one member stays up. Reset them from the back office (system, caches: applies to the whole cluster) or stop
  every replica. Verified: a form inserted in SQL after the form list was cached stayed invisible to the Forms indexer
  ("associated form not found") across a rolling restart, and was found after the reset.
- **Quartz**: `quartzscheduler.cluster.enable=true` (the plugin ships `false`: without it no clustered scheduler starts and
  the daemons declared exclusive still run on every replica, verified in the plugin source), and every daemon that acts on
  shared state (database, mails, workflow, purges) listed with its `daemon-id` (from `core.xml` and each plugin `.xml`).
  A daemon working on a resource of its own pod stays local: the core search `indexer` (one index per pod) and
  `threadLauncherDaemon`. `site_check.py check --war` lists the daemons of the war left on every replica (INFO SI66).
  Classification of the daemons of a Forms site (core, forms, workflow, mylutece-database, accesscontrol, filegenerator):

  | Daemon | Plugin | Exclusive | Why |
  |---|---|---|---|
  | `mailSender` | core | yes | sends the mail queue |
  | `anonymizationDaemon`, `accountLifeTimeDaemon` | core | yes | update the admin users |
  | `indexer` | core | no | core search index, one per pod (`search.lucene.indexPath`) |
  | `threadLauncherDaemon` | core | no | runs the threads queued by its own pod |
  | `formsIndexerDaemon` | forms | yes | indexes the responses into the shared index (it also takes the database lock) |
  | `formsBackupPurgeDaemon` | forms | yes | purges in database |
  | `automaticActionDaemon`, `archiveDaemon`, `chooseStateActionDaemon`, `changeStateDaemon` | workflow | yes | run workflow actions: twice means the tasks repeated |
  | `notifyHistoryCleanerDaemon` | workflow-notifygru | yes | purges in database |
  | `databaseAnonymizationDaemon`, `databaseAccountLifeTimeDaemon` | mylutece-database | yes | update the users, send mails |
  | `userControllerCodeDataDaemon` | accesscontrol | yes | purges in database |
  | `temporaryfilesDaemon` | filegenerator | yes | purges the generated files, stored in database | The logs show `Lutece clustered job scheduler started.` and `qrtz_SCHEDULER_STATE` one row per
  replica.
