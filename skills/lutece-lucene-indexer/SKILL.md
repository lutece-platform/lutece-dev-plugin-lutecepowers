---
name: lutece-lucene-indexer
description: "Use when adding plugin-internal Lucene search to a Lutece 8 plugin: custom index, indexing daemon, CDI events, batch processing. Triggers on 'Lucene', 'full-text search inside the plugin', 'indexer'."
metadata:
  summary: "Add Lucene search inside a plugin."
---

# Lutece 8 Search Indexer

> Before implementing a search indexer, consult `~/.lutece-references/lutece-form-plugin-forms/src/java/fr/paris/lutece/plugins/forms/service/search/` — the reference implementation.

## Architecture Overview

```
IMyPluginSearchIndexer (interface)
    ↑ implements
LuceneMyPluginSearchIndexer (@ApplicationScoped, owns its Lucene index,
                             runs under a DB lease lock: ILuceneLockManager)
    ↓ triggered by
MyPluginSearchDaemon (declared in plugin.xml, interval from daemon.<id>.interval)
    ↓ fed by
EventListener (@ObservesAsync domain events → queues IndexerAction)
```

A plugin manages its own Lucene index independently from the core. This allows custom fields, sorting, filtering and dedicated search UI in the back-office.

Two constraints come from the forms reference and from the cluster rules (`lutece-scalability-v8` distributed-lock.md):
- The index lives **outside the webapp**, on a path every node can mount (`indexInWebapp=false`, absolute `indexPath`). `FormsPlugin.warnIfIndexPathIsNodeLocal()` logs an error when the path is under the webapp or `java.io.tmpdir`.
- Full and incremental indexing run under a **database lease lock** with heartbeat (forms `LuceneLockManagerDB` + `LockDAO`, table `forms_lucene_lock`), so a daemon that fires on every node writes the index from one node at a time.

## Step 1 — Indexer Interface

```java
public interface IEntitySearchIndexer
{
    /**
     * Index a single document (queues an action for the daemon)
     */
    void indexDocument( int nIdEntity, int nIdTask, Plugin plugin );

    /**
     * Add an indexer action to the queue
     */
    void addIndexerAction( int nIdEntity, int nIdTask, Plugin plugin );

    /**
     * Process queued actions (called by daemon)
     */
    String incrementalIndexing( );

    /**
     * Rebuild the entire index (called by daemon on flag)
     */
    String fullIndexing( );

    /**
     * Check if index is ready
     */
    boolean isIndexerInitialized( );
}
```

## Step 2 — Lucene Indexer Implementation

The class that turns one business object into a Lucene `Document` and drives the `IndexWriter`: the full
model, with its imports, its field mapping and its incremental branch, is in
[reference/indexer-implementation.md](reference/indexer-implementation.md).

## Step 3 — Index Factory

Manages index lifecycle (create, open, swap, close):

```java
import jakarta.enterprise.context.ApplicationScoped;

import org.apache.lucene.index.IndexWriter;
import org.apache.lucene.index.IndexWriterConfig;
import org.apache.lucene.store.FSDirectory;

@ApplicationScoped
public class LuceneEntitySearchFactory
{
    private static final String PROPERTY_INDEX_PATH = "myplugin.indexer.lucene.indexPath";
    private static final String PROPERTY_INDEX_IN_WEBAPP = "myplugin.indexer.lucene.indexInWebapp";

    private IndexWriter _writer;

    public IndexWriter getIndexWriter( boolean bTemp )
    {
        Path indexPath = getIndexPath( bTemp );
        FSDirectory directory = FSDirectory.open( indexPath );
        IndexWriterConfig config = new IndexWriterConfig( new StandardAnalyzer( ) );
        _writer = new IndexWriter( directory, config );
        return _writer;
    }

    public void closeWriter( )
    {
        if ( _writer != null )
        {
            _writer.close( );
            _writer = null;
        }
    }

    /**
     * Atomically replace main index with temp index
     */
    public void swapIndex( )
    {
        Path mainPath = getIndexPath( false );
        Path tempPath = getIndexPath( true );
        Path backupPath = mainPath.resolveSibling( mainPath.getFileName( ) + "_backup" );

        // Rename: main → backup, temp → main, delete backup
        Files.move( mainPath, backupPath );
        Files.move( tempPath, mainPath );
        FileUtils.deleteDirectory( backupPath.toFile( ) );
    }

    public boolean isIndexExists( )
    {
        return Files.exists( getIndexPath( false ) );
    }

    private Path getIndexPath( boolean bTemp )
    {
        String strPath = AppPropertiesService.getProperty( PROPERTY_INDEX_PATH );
        boolean bInWebapp = AppPropertiesService.getPropertyBoolean( PROPERTY_INDEX_IN_WEBAPP, false );

        Path path;
        if ( bInWebapp )
        {
            path = Paths.get( AppPathService.getWebAppPath( ), strPath );
        }
        else
        {
            path = Paths.get( strPath );
        }

        return bTemp ? path.resolveSibling( path.getFileName( ) + "_tmp" ) : path;
    }
}
```

Lucene allows one `IndexWriter` per index: every method of the service that opens one (full indexing, incremental
indexing, the update of one document) holds the same lock, e.g. one `static final Object` and `synchronized`
(plugin-blog `BlogSearchService`); otherwise the second writer fails on `write.lock`. Each writer is built with the
configured `IndexWriterConfig` (merge policy, open mode), never a bare `new IndexWriterConfig( analyzer )` on one path.

In `MyPlugin.init()`, log an error when `indexInWebapp` is true or `indexPath` is under `java.io.tmpdir` (copy `FormsPlugin.warnIfIndexPathIsNodeLocal()`): both are node-local and produce one diverging index per node.

## Step 4 — Daemon

```java
import fr.paris.lutece.portal.service.daemon.Daemon;
import fr.paris.lutece.portal.service.datastore.DatastoreService;
import jakarta.enterprise.inject.spi.CDI;

public class EntitySearchDaemon extends Daemon
{
    private static final String DATASTORE_KEY_FULL_INDEX = "myplugin.index.full";

    private final IEntitySearchIndexer _indexer = CDI.current( ).select( IEntitySearchIndexer.class ).get( );

    @Override
    public void run( )
    {
        if ( !_indexer.isIndexerInitialized( ) )
        {
            setLastRunLogs( _indexer.fullIndexing( ) );
            return;
        }

        String strFullIndex = DatastoreService.getDataValue( DATASTORE_KEY_FULL_INDEX, DatastoreService.VALUE_FALSE );

        if ( DatastoreService.VALUE_TRUE.equals( strFullIndex ) )
        {
            try
            {
                setLastRunLogs( _indexer.fullIndexing( ) );
            }
            finally
            {
                DatastoreService.setDataValue( DATASTORE_KEY_FULL_INDEX, DatastoreService.VALUE_FALSE );
            }
        }
        else
        {
            setLastRunLogs( _indexer.incrementalIndexing( ) );
        }
    }
}
```

The daemon is instantiated by `Class.forName` (core `DaemonEntry.loadDaemon`), never by CDI: no scope annotation, dependencies through `CDI.current()` (forms `FormsSearchIndexerDaemon`).

Declare in plugin.xml (no interval element exists in `plugin-digester-rules.xml`):
```xml
<daemons>
    <daemon>
        <daemon-id>entitySearchDaemon</daemon-id>
        <daemon-name>myplugin.daemon.entitySearchDaemon.name</daemon-name>
        <daemon-description>myplugin.daemon.entitySearchDaemon.description</daemon-description>
        <daemon-class>fr.paris.lutece.plugins.myplugin.service.search.EntitySearchDaemon</daemon-class>
    </daemon>
</daemons>
```

Interval and startup come from properties read by `AppDaemonService.registerDaemon` (seconds, default 10, then persisted in the datastore):
```properties
daemon.entitySearchDaemon.interval=30
daemon.entitySearchDaemon.onstartup=1
```

## Step 5 — CDI Event Listener

```java
import fr.paris.lutece.plugins.myplugin.business.search.IndexerAction;
import jakarta.enterprise.context.ApplicationScoped;
import jakarta.enterprise.event.ObservesAsync;
import jakarta.inject.Inject;

@ApplicationScoped
public class EntityIndexerEventListener
{
    @Inject
    private IEntitySearchIndexer _indexer;

    public void onEntityCreated( @ObservesAsync EntityCreatedEvent event )
    {
        _indexer.addIndexerAction( event.getEntityId( ),
                IndexerAction.TASK_CREATE, event.getPlugin( ) );
    }

    public void onEntityUpdated( @ObservesAsync EntityUpdatedEvent event )
    {
        _indexer.addIndexerAction( event.getEntityId( ),
                IndexerAction.TASK_MODIFY, event.getPlugin( ) );
    }

    public void onEntityDeleted( @ObservesAsync EntityDeletedEvent event )
    {
        _indexer.addIndexerAction( event.getEntityId( ),
                IndexerAction.TASK_DELETE, event.getPlugin( ) );
    }
}
```

Fire events from Service:
```java
@Inject
private Event<EntityCreatedEvent> _entityCreatedEvent;

public Entity create( Entity entity )
{
    EntityHome.create( entity );
    _entityCreatedEvent.fireAsync( new EntityCreatedEvent( entity.getId( ), _plugin ) );
    return entity;
}
```

## Step 6 — IndexerAction queue and lock tables

The queue entity is **plugin-local** (`business/search/IndexerAction` with `TASK_CREATE`, `TASK_MODIFY`, `TASK_DELETE`, `getIdDocument()`, `getIdTask()`), like forms' `business/form/search/IndexerAction`; the core `fr.paris.lutece.portal.business.indexeraction.IndexerAction` belongs to the core indexer and is not used here.

`src/sql/plugins/myplugin/plugin/create_db_myplugin.sql` (Liquibase header required, `rules/sql-liquibase.md`):
```sql
-- liquibase formatted sql
-- changeset myplugin:create_db_myplugin.sql
-- preconditions onFail:MARK_RAN onError:WARN
DROP TABLE IF EXISTS myplugin_indexer_action;
CREATE TABLE myplugin_indexer_action (
    id_action INT AUTO_INCREMENT,
    id_document INT DEFAULT 0 NOT NULL,
    id_task INT DEFAULT 0 NOT NULL,
    PRIMARY KEY (id_action)
);
CREATE INDEX idx_mia_id_document ON myplugin_indexer_action ( id_document );

DROP TABLE IF EXISTS myplugin_lucene_lock;
CREATE TABLE myplugin_lucene_lock (
    index_name VARCHAR(50),
    instance_name VARCHAR(50),
    is_locked SMALLINT,
    date_begin TIMESTAMP NULL,
    expired_date TIMESTAMP NULL,
    uuid VARCHAR(50),
    PRIMARY KEY (index_name)
);
```

With the corresponding `IndexerAction` and `Lock` entities, DAOs and Homes in the `business/` package.

## Searching User Text

Parse the text a user types with the field's `QueryParser`; on `ParseException`, parse `QueryParser.escape( text )`
instead, a literal search. Valid Lucene syntax (`foo*`, a quoted phrase) keeps its meaning, an unclosed quote or
group never fails the search, and the raw text is never logged at ERROR (at most DEBUG, without the text). Model:
plugin-forms LUT-34813, `LuceneFormSearchEngine.parseSearchedText`.

## Lucene Field Types

| Type | For | Example |
|------|-----|---------|
| `StringField` | Exact match, stored IDs | UIDs, type codes |
| `TextField` | Full-text search | Title, description, content |
| `IntPoint` | Integer range queries | `IntPoint.newExactQuery(field, value)` |
| `LongPoint` | Long/date range queries | Timestamps |
| `NumericDocValuesField` | Sorting on numbers | Sort by ID, date |
| `SortedDocValuesField` | Sorting on strings | Sort by title |
| `StoredField` | Store-only (no search) | Display values |

## Configuration Properties

```properties
# Index location: absolute path on a volume mounted R/W by every node (NFS, PV).
# Never under the webapp nor java.io.tmpdir (node-local, one diverging index per node).
myplugin.indexer.lucene.indexPath=/var/lib/lutece/myplugin/index
myplugin.indexer.lucene.indexInWebapp=false

# Batch size for full reindex
myplugin.indexer.commitSize=100

# Lease lock TTL (ms) held in myplugin_lucene_lock; renewed while indexing runs
myplugin.index.writer.ms.timeout.lock=900000

# Daemon schedule (seconds); read by AppDaemonService, not by plugin.xml
daemon.entitySearchDaemon.interval=30
daemon.entitySearchDaemon.onstartup=1
```

Datastore flag for full reindex: `myplugin.index.full` = `true` triggers full reindex on next daemon run.

## File Checklist

| File | What to create |
|------|----------------|
| `IEntitySearchIndexer.java` | Interface in `service/search/` |
| `LuceneEntitySearchIndexer.java` | Implementation `@ApplicationScoped` |
| `LuceneEntitySearchFactory.java` | Index lifecycle (open, close, swap) |
| `EntitySearchDaemon.java` | Daemon extending `Daemon` (reflection-instantiated, no CDI scope) |
| `EntityIndexerEventListener.java` | CDI `@ObservesAsync` listener |
| `IndexerAction.java` + DAO + Home | Queue entity in `business/search/` |
| `ILuceneLockManager.java` + `LuceneLockManagerDB.java` + `LockDAO.java` | DB lease lock, copied from forms `service/lock/` and `business/form/lock/` |
| `create_db_myplugin.sql` | Liquibase header + `myplugin_indexer_action` + `myplugin_lucene_lock` |
| `plugin.xml` | `<daemon>` declaration (`<daemon-class>`, no interval) |
| `myplugin.properties` | Index path outside the webapp, lock TTL, `daemon.<id>.interval` |

## Reference Sources

| Need | File to consult |
|------|----------------|
| Indexer interface | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/search/IFormSearchIndexer.java` |
| Lucene implementation | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/search/LuceneFormSearchIndexer.java` |
| Index factory (swap, lock) | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/search/LuceneFormSearchFactory.java` |
| Daemon | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/search/FormsSearchIndexerDaemon.java` |
| Lease lock (interface, DB impl, DAO) | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/lock/` and `**/business/form/lock/LockDAO.java` |
| Node-local index warning | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/FormsPlugin.java` (`warnIfIndexPathIsNodeLocal`) |
| Index and daemon properties | `~/.lutece-references/lutece-form-plugin-forms/webapp/WEB-INF/conf/plugins/forms.properties` |
| CDI event listener | `~/.lutece-references/lutece-form-plugin-forms/src/java/**/service/listener/FormResponseEventListener.java` |
| SearchItem (field names) | `~/.lutece-references/lutece-core/src/java/**/service/search/SearchItem.java` |
