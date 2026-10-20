import fr.paris.lutece.portal.service.template.AbstractFreeMarkerTemplateService;
import freemarker.cache.CacheStorageWithGetSize;
import freemarker.cache.ConcurrentCacheStorage;
import freemarker.cache.CacheStorage;
import freemarker.cache.MultiTemplateLoader;
import freemarker.cache.StringTemplateLoader;
import freemarker.cache.TemplateLoader;
import freemarker.core.Environment;
import freemarker.template.Configuration;
import freemarker.template.DefaultObjectWrapperBuilder;
import freemarker.template.ObjectWrapper;
import freemarker.template.SimpleCollection;
import freemarker.template.TemplateBooleanModel;
import freemarker.template.TemplateCollectionModel;
import freemarker.template.TemplateDateModel;
import freemarker.template.TemplateDirectiveBody;
import freemarker.template.TemplateDirectiveModel;
import freemarker.template.TemplateHashModel;
import freemarker.template.TemplateHashModelEx;
import freemarker.template.TemplateMethodModelEx;
import freemarker.template.TemplateModel;
import freemarker.template.TemplateModelException;
import freemarker.template.TemplateNumberModel;
import freemarker.template.TemplateScalarModel;
import freemarker.template.TemplateSequenceModel;
import freemarker.template.Version;

import java.io.IOException;
import java.io.Reader;
import java.lang.management.ManagementFactory;
import java.lang.reflect.Field;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.text.MessageFormat;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Properties;
import java.util.Set;
import java.util.TreeMap;
import java.util.TreeSet;

/**
 * Offline FreeMarker render bench. The Configuration is the one library-freemarker builds: a subclass of
 * AbstractFreeMarkerTemplateService initialised without a ServletContext (FileTemplateLoader on the templates
 * directory, then the StringTemplateLoader), the plugin auto-includes registered before the build and the commons
 * auto-includes added after it, as AppTemplateService.initMacros and CommonsService.activateCommons do.
 * A workload is a list of processes (template + JSON model); one operation runs them all once.
 * Modes: counts (exact cache, loader and include counters of one operation, cold, warm and with every
 * key stale), run (one fork: warmup and timed iterations, raw lines on stdout) and report (aggregates the raw
 * lines of every fork into CSV lines).
 */
public class RenderBench
{
    static final String VALUE_MISSING = "DS Value Missing";
    static final String CSV_HEADER = "date,lot,scenario,template,commit_core,commit_libfm,commit_plugin,jdk,mode,score,erreur,unite,alloc_B_op,lookups_par_process,includes_par_process,note";
    static final Counters COUNT = new Counters( );
    static boolean counting;

    /** The counters of one operation; reset before each measured phase. */
    static final class Counters
    {
        final Map<String, long[]> getTemplate = new TreeMap<>( );
        long loaderFind;
        long loaderFound;
        long loaderMissed;
        long lastModified;
        long parsed;
        long dskey;
        long i18n;
        final Set<String> dskeys = new TreeSet<>( );
        final Set<String> lenient = new TreeSet<>( );

        /** Clears every counter. */
        void reset( )
        {
            getTemplate.clear( );
            loaderFind = loaderFound = loaderMissed = lastModified = parsed = dskey = i18n = 0;
            dskeys.clear( );
            lenient.clear( );
        }

        /** Counts one cache consultation by its caller: [calls, served negative, not in cache]. */
        void consult( String by, int outcome )
        {
            long[] c = getTemplate.computeIfAbsent( by, k -> new long[3] );
            c[0]++;
            if ( outcome > 0 )
            {
                c[outcome]++;
            }
        }

        /** The calls of one caller, or of all when by is null. */
        long calls( String by, int index )
        {
            long n = 0;
            for ( Map.Entry<String, long[]> e : getTemplate.entrySet( ) )
            {
                if ( by == null || e.getKey( ).equals( by ) )
                {
                    n += e.getValue( )[index];
                }
            }
            return n;
        }
    }

    /** The library service, with the two methods the core implements; the templates path is already absolute. */
    static final class BenchService extends AbstractFreeMarkerTemplateService
    {
        final String datePattern;

        BenchService( String datePattern )
        {
            this.datePattern = datePattern;
        }

        @Override
        public String getAbsolutePathFromRelativePath( String strPath )
        {
            return strPath;
        }

        @Override
        public String getDefaultPattern( Locale locale )
        {
            return datePattern;
        }
    }

    /** Counts the cache consultations (TemplateCache.getTemplate does one storage.get per call) by the FreeMarker frame that asked. */
    static final class CountingStorage implements ConcurrentCacheStorage, CacheStorageWithGetSize
    {
        static Field templateOrException;
        final CacheStorage inner;

        CountingStorage( CacheStorage inner )
        {
            this.inner = inner;
        }

        @Override
        public Object get( Object key )
        {
            Object value = inner.get( key );
            int outcome = 0;
            if ( value == null )
            {
                outcome = 2;
            }
            else if ( negative( value ) )
            {
                outcome = 1;
            }
            COUNT.consult( caller( ), outcome );
            return value;
        }

        @Override
        public void put( Object key, Object value )
        {
            inner.put( key, value );
        }

        @Override
        public void remove( Object key )
        {
            inner.remove( key );
        }

        @Override
        public void clear( )
        {
            inner.clear( );
        }

        @Override
        public boolean isConcurrent( )
        {
            return inner instanceof ConcurrentCacheStorage && ( (ConcurrentCacheStorage) inner ).isConcurrent( );
        }

        @Override
        public int getSize( )
        {
            return inner instanceof CacheStorageWithGetSize ? ( (CacheStorageWithGetSize) inner ).getSize( ) : -1;
        }

        /** True when the cached entry records a missing template (TemplateCache.CachedTemplate with no template). */
        static boolean negative( Object cached )
        {
            try
            {
                if ( templateOrException == null )
                {
                    Field f = cached.getClass( ).getDeclaredField( "templateOrException" );
                    f.setAccessible( true );
                    templateOrException = f;
                }
                return templateOrException.get( cached ) == null;
            }
            catch( ReflectiveOperationException e )
            {
                return false;
            }
        }

        /** The innermost FreeMarker frame that asked for a template: #include, .get_optional_template, auto-include, import, or the process itself. */
        static String caller( )
        {
            return StackWalker.getInstance( ).walk( frames -> frames.map( f -> {
                String c = f.getClassName( );
                String m = f.getMethodName( );
                if ( c.equals( "freemarker.core.Include" ) ) return "include";
                if ( c.equals( "freemarker.core.GetOptionalTemplateMethod" ) ) return "optional";
                if ( c.equals( "freemarker.template.Configuration" ) && m.equals( "doAutoIncludes" ) ) return "autoInclude";
                if ( c.startsWith( "freemarker.core.Environment" ) && ( m.equals( "importLib" ) || c.contains( "LazilyInitializedNamespace" ) ) ) return "import";
                if ( c.startsWith( "freemarker.core.Interpret" ) ) return "interpret";
                return null;
            } ).filter( s -> s != null ).findFirst( ).orElse( "process" ) );
        }
    }

    /** Counts the real lookups the cache makes on the template loader. */
    static final class CountingLoader implements TemplateLoader
    {
        final TemplateLoader inner;

        CountingLoader( TemplateLoader inner )
        {
            this.inner = inner;
        }

        @Override
        public Object findTemplateSource( String name ) throws IOException
        {
            Object source = inner.findTemplateSource( name );
            COUNT.loaderFind++;
            if ( source == null ) COUNT.loaderMissed++;
            else COUNT.loaderFound++;
            return source;
        }

        @Override
        public long getLastModified( Object source )
        {
            COUNT.lastModified++;
            return inner.getLastModified( source );
        }

        @Override
        public Reader getReader( Object source, String encoding ) throws IOException
        {
            COUNT.parsed++;
            return inner.getReader( source, encoding );
        }

        @Override
        public void closeTemplateSource( Object source ) throws IOException
        {
            inner.closeTemplateSource( source );
        }
    }

    /** A method like AbstractMessageFormatTemplateMethod: a pattern by key, formatted when arguments follow. */
    abstract static class MessageMethod implements TemplateMethodModelEx
    {
        @Override
        public Object exec( @SuppressWarnings( "rawtypes" ) List arguments ) throws TemplateModelException
        {
            if ( arguments.isEmpty( ) )
            {
                throw new TemplateModelException( "Must be called with at least one argument (the message key)" );
            }
            String key = ( (TemplateScalarModel) arguments.get( 0 ) ).getAsString( );
            String pattern = pattern( key );
            if ( arguments.size( ) == 1 )
            {
                return pattern;
            }
            Object[] args = new Object[arguments.size( ) - 1];
            for ( int i = 1; i < arguments.size( ); i++ )
            {
                Object a = arguments.get( i );
                args[i - 1] = a instanceof TemplateScalarModel ? ( (TemplateScalarModel) a ).getAsString( )
                        : a instanceof TemplateNumberModel ? ( (TemplateNumberModel) a ).getAsNumber( )
                        : a instanceof TemplateDateModel ? ( (TemplateDateModel) a ).getAsDate( ) : String.valueOf( a );
            }
            return new MessageFormat( pattern, Environment.getCurrentEnvironment( ).getLocale( ) ).format( args );
        }

        /** The pattern of a key. */
        abstract String pattern( String key );
    }

    /** dskey: a datastore lookup, VALUE_MISSING when the key has no value, as DatastoreTemplateMethod. */
    static final class DatastoreMethod extends MessageMethod
    {
        final Map<String, String> values;

        DatastoreMethod( Map<String, String> values )
        {
            this.values = values;
        }

        @Override
        String pattern( String key )
        {
            if ( counting )
            {
                COUNT.dskey++;
                COUNT.dskeys.add( key );
            }
            return values.getOrDefault( key, VALUE_MISSING );
        }
    }

    /** i18n: the key itself, since no bundle is loaded. */
    static final class I18nMethod extends MessageMethod
    {
        @Override
        String pattern( String key )
        {
            if ( counting ) COUNT.i18n++;
            return key;
        }
    }

    /** A value that is at once an empty string, sequence and hash, false, zero, a method and a directive. */
    static final class Lenient implements TemplateHashModelEx, TemplateSequenceModel, TemplateScalarModel, TemplateBooleanModel, TemplateNumberModel, TemplateMethodModelEx, TemplateDirectiveModel
    {
        static final Lenient INSTANCE = new Lenient( );

        @Override
        public void execute( Environment env, @SuppressWarnings( "rawtypes" ) Map params, TemplateModel[] loopVars, TemplateDirectiveBody body ) throws freemarker.template.TemplateException, IOException
        {
            if ( body != null ) body.render( env.getOut( ) );
        }

        @Override public TemplateModel get( String key ) { return this; }
        @Override public boolean isEmpty( ) { return true; }
        @Override public int size( ) { return 0; }
        @Override public TemplateCollectionModel keys( ) { return new SimpleCollection( new ArrayList<>( ), null ); }
        @Override public TemplateCollectionModel values( ) { return new SimpleCollection( new ArrayList<>( ), null ); }
        @Override public TemplateModel get( int index ) { return this; }
        @Override public String getAsString( ) { return ""; }
        @Override public boolean getAsBoolean( ) { return false; }
        @Override public Number getAsNumber( ) { return 0; }
        @Override public Object exec( @SuppressWarnings( "rawtypes" ) List arguments ) { return this; }
    }

    /** The root: the model wrapped by the configuration's object wrapper, as Template.process does, and a lenient value for any other name that is not a shared variable. */
    static final class Root implements TemplateHashModel
    {
        final TemplateHashModel model;
        final Set<String> shared;

        Root( TemplateHashModel model, Set<String> shared )
        {
            this.model = model;
            this.shared = shared;
        }

        @Override
        public TemplateModel get( String key ) throws TemplateModelException
        {
            TemplateModel value = model.get( key );
            if ( value != null || shared.contains( key ) ) return value;
            if ( counting ) COUNT.lenient.add( key );
            return Lenient.INSTANCE;
        }

        @Override
        public boolean isEmpty( )
        {
            return false;
        }
    }

    /** One process of a workload. */
    record Step( String template, Map<String, Object> model, int repeat, boolean lenient ) { }

    /** A named list of processes, with the inline templates it needs. */
    record Workload( String name, String description, Map<String, String> inline, List<Step> steps )
    {
        /** The number of processes of one operation. */
        int processes( )
        {
            return steps.stream( ).mapToInt( Step::repeat ).sum( );
        }

        /** The template the CSV names: the only one, or the first and the process count. */
        String label( )
        {
            return steps.size( ) == 1 && steps.get( 0 ).repeat( ) == 1 ? steps.get( 0 ).template( ) : steps.get( 0 ).template( ) + " +" + ( processes( ) - 1 ) + " processes";
        }
    }

    /** The bench setup of one fork: the library service, its Configuration and the options it was built with. */
    static final class Bench
    {
        final Map<String, String> opt;
        final BenchService service;
        final Configuration cfg;
        final String root;
        final Locale locale;
        final boolean lenient;
        final Set<String> shared;
        long sink;

        @SuppressWarnings( "unchecked" )
        Bench( Map<String, String> opt, Workload workload, boolean decorate ) throws Exception
        {
            this.opt = opt;
            root = Path.of( opt.get( "templates" ) ).toAbsolutePath( ).normalize( ).toString( );
            locale = Locale.forLanguageTag( opt.getOrDefault( "locale", "fr" ) );
            lenient = opt.containsKey( "lenient" );
            service = new BenchService( opt.getOrDefault( "date-pattern", "dd/MM/yyyy" ) );
            service.setTemplateUpdateDelay( Integer.parseInt( opt.getOrDefault( "update-delay", "5" ) ) );
            service.setTemplateAutoEscape( !"false".equals( opt.get( "autoescape" ) ) );
            service.init( root );
            service.setSharedVariable( "i18n", new I18nMethod( ) );
            service.setSharedVariable( "dskey", new DatastoreMethod( datastore( opt.get( "datastore" ) ) ) );
            TemplateMethodModelEx text = a -> a.isEmpty( ) ? "" : a.get( 0 );
            service.setSharedVariable( "richText", text );
            service.setSharedVariable( "richTextEditorBackOffice", text );
            service.setSharedVariable( "richTextEditorFrontOffice", text );
            for ( String shared : list( opt.get( "shared" ) ) )
            {
                service.setSharedVariable( shared.substring( 0, shared.indexOf( '=' ) ), instance( shared.substring( shared.indexOf( '=' ) + 1 ) ) );
            }
            for ( String include : list( opt.getOrDefault( "plugin-includes", "commons_site.html,skin/themes/global_theme_commons.ftl,admin/plugins/forms/forms_commons.html" ) ) )
            {
                service.addPluginAutoInclude( include );
            }
            List<String> current = service.getAutoIncludes( );
            for ( String include : list( opt.getOrDefault( "commons-includes", "commons_bs5_tabler.html,commons_backport.html,admin/util/calendar/macro_datetimepicker.html" ) ) )
            {
                if ( !current.contains( include ) )
                {
                    service.addAutoInclude( include );
                }
            }
            cfg = configuration( service, root );
            shared = new java.util.HashSet<String>( cfg.getSharedVariableNames( ) );
            String ici = opt.getOrDefault( "ici", "" );
            if ( !ici.isEmpty( ) )
            {
                cfg.setIncompatibleImprovements( new Version( ici ) );
            }
            String wrapper = opt.getOrDefault( "wrapper", "" );
            if ( !wrapper.isEmpty( ) )
            {
                cfg.setObjectWrapper( new DefaultObjectWrapperBuilder( new Version( wrapper ) ).build( ) );
            }
            StringTemplateLoader strings = (StringTemplateLoader) ( (MultiTemplateLoader) cfg.getTemplateLoader( ) ).getTemplateLoader( 1 );
            for ( Map.Entry<String, String> e : workload.inline( ).entrySet( ) )
            {
                strings.putTemplate( e.getKey( ), e.getValue( ) );
            }
            if ( decorate )
            {
                cfg.setTemplateLoader( new CountingLoader( cfg.getTemplateLoader( ) ) );
                cfg.setCacheStorage( new CountingStorage( cfg.getCacheStorage( ) ) );
            }
        }

        /** Runs every process of the workload once; returns the rendered bytes, or feeds the digest when given one. */
        long operation( Workload workload, MessageDigest digest, Path dump ) throws TemplateModelException, IOException
        {
            long bytes = 0;
            int n = 0;
            ObjectWrapper wrapper = cfg.getObjectWrapper( );
            for ( Step step : workload.steps( ) )
            {
                for ( int r = 0; r < step.repeat( ); r++ )
                {
                    Map<String, Object> model = new HashMap<>( step.model( ) );
                    Object rootModel = !lenient && !step.lenient( ) ? model : new Root( (TemplateHashModel) wrapper.wrap( model ), shared );
                    String html = service.loadTemplate( root, step.template( ), locale, rootModel ).getHtml( );
                    bytes += html.length( );
                    if ( digest != null )
                    {
                        digest.update( html.getBytes( StandardCharsets.UTF_8 ) );
                    }
                    if ( dump != null )
                    {
                        Files.createDirectories( dump );
                        Files.writeString( dump.resolve( String.format( "%s-%02d.html", workload.name( ), ++n ) ), html );
                    }
                }
            }
            sink += bytes;
            return bytes;
        }
    }

    /** An instance of CLASS, CLASS:true|false (boolean constructor) or CLASS:text (String constructor). */
    static Object instance( String spec ) throws ReflectiveOperationException
    {
        int colon = spec.indexOf( ':' );
        Class<?> type = Class.forName( colon < 0 ? spec : spec.substring( 0, colon ) );
        if ( colon < 0 ) return type.getDeclaredConstructor( ).newInstance( );
        String arg = spec.substring( colon + 1 );
        if ( arg.equals( "true" ) || arg.equals( "false" ) ) return type.getDeclaredConstructor( boolean.class ).newInstance( Boolean.parseBoolean( arg ) );
        return type.getDeclaredConstructor( String.class ).newInstance( arg );
    }

    /** The Configuration the service built for its templates path (AbstractFreeMarkerTemplateService._mapConfigurations). */
    @SuppressWarnings( "unchecked" )
    static Configuration configuration( AbstractFreeMarkerTemplateService service, String path ) throws ReflectiveOperationException
    {
        Field f = AbstractFreeMarkerTemplateService.class.getDeclaredField( "_mapConfigurations" );
        f.setAccessible( true );
        Configuration cfg = ( (Map<String, Configuration>) f.get( service ) ).get( path );
        if ( cfg == null )
        {
            throw new IllegalStateException( "library-freemarker built no Configuration for " + path );
        }
        return cfg;
    }

    /** Entry point: counts, run or report, then --name value options. */
    public static void main( String[] args ) throws Exception
    {
        System.setProperty( "org.freemarker.loggerLibrary", "none" );
        if ( args.length == 0 )
        {
            System.err.println( "usage: RenderBench counts|run|report --name value ..." );
            System.exit( 2 );
        }
        Map<String, String> opt = options( Arrays.copyOfRange( args, 1, args.length ) );
        switch ( args[0] )
        {
            case "counts" -> counts( opt );
            case "run" -> run( opt );
            case "report" -> report( opt );
            default -> {
                System.err.println( "unknown mode " + args[0] );
                System.exit( 2 );
            }
        }
    }

    /** Prints the counters of one operation per workload: cold (empty cache), warm, and stale (update delay 0, every key rechecked). */
    static void counts( Map<String, String> opt ) throws Exception
    {
        int failed = 0;
        List<String> lines = new ArrayList<>( );
        for ( String file : list( opt.get( "workload" ) ) )
        {
            Workload w = workload( Path.of( file ) );
            try
            {
                Bench bench = new Bench( opt, w, true );
                counting = true;
                StringBuilder note = new StringBuilder( "processes/op=" + w.processes( ) );
                String lookups = "";
                String includes = "";
                for ( String phase : new String[] { "cold", "warm", "stale" } )
                {
                    if ( phase.equals( "stale" ) )
                    {
                        bench.cfg.setTemplateUpdateDelayMilliseconds( 0 );
                    }
                    COUNT.reset( );
                    MessageDigest digest = MessageDigest.getInstance( "SHA-256" );
                    long bytes = bench.operation( w, digest, phase.equals( "warm" ) && opt.containsKey( "dump" ) ? Path.of( opt.get( "dump" ) ) : null );
                    String sha = hex( digest.digest( ) ).substring( 0, 16 );
                    System.out.println( "COUNTS variant=" + opt.getOrDefault( "variant", "base" ) + " workload=" + w.name( ) + " phase=" + phase + " processes=" + w.processes( ) + " ici=" + bench.cfg.getIncompatibleImprovements( )
                            + " wrapper=" + wrapperLabel( bench.cfg.getObjectWrapper( ) ) + " getTemplate=" + COUNT.calls( null, 0 ) + " process=" + COUNT.calls( "process", 0 ) + " include=" + COUNT.calls( "include", 0 )
                            + " autoInclude=" + COUNT.calls( "autoInclude", 0 ) + " optional=" + COUNT.calls( "optional", 0 ) + " optionalMissing=" + COUNT.calls( "optional", 1 )
                            + " import=" + COUNT.calls( "import", 0 ) + " negative=" + COUNT.calls( null, 1 ) + " notCached=" + COUNT.calls( null, 2 )
                            + " loaderFind=" + COUNT.loaderFind + " loaderFound=" + COUNT.loaderFound + " loaderMissed=" + COUNT.loaderMissed
                            + " lastModified=" + COUNT.lastModified + " parsed=" + COUNT.parsed + " dskey=" + COUNT.dskey + " dskeyKeys=" + COUNT.dskeys.size( )
                            + " i18n=" + COUNT.i18n + " chars=" + bytes + " sha256=" + sha
                            + " lenient=" + ( COUNT.lenient.isEmpty( ) ? "-" : String.join( "|", COUNT.lenient ) ) );
                    note.append( " " ).append( phase ).append( ": getTemplate=" ).append( COUNT.calls( null, 0 ) ).append( " include=" ).append( COUNT.calls( "include", 0 ) )
                            .append( " autoInclude=" ).append( COUNT.calls( "autoInclude", 0 ) ).append( " optional=" ).append( COUNT.calls( "optional", 0 ) )
                            .append( " loaderFind=" ).append( COUNT.loaderFind ).append( "/" ).append( COUNT.loaderMissed ).append( " missed" )
                            .append( " lastModified=" ).append( COUNT.lastModified ).append( " parsed=" ).append( COUNT.parsed );
                    if ( phase.equals( "warm" ) )
                    {
                        lookups = fmt( (double) COUNT.calls( null, 0 ) / w.processes( ) );
                        includes = fmt( (double) ( COUNT.calls( "include", 0 ) + COUNT.calls( "autoInclude", 0 ) ) / w.processes( ) );
                        note.append( " dskey=" ).append( COUNT.dskey ).append( " sha256=" ).append( sha );
                    }
                }
                counting = false;
                note.append( opt.containsKey( "settings" ) ? " " + opt.get( "settings" ) : "" );
                lines.add( csv( LocalDateTime.now( ).format( DateTimeFormatter.ofPattern( "yyyy-MM-dd'T'HH:mm" ) ), opt.getOrDefault( "lot", "C1" ), w.name( ) + "/" + opt.getOrDefault( "variant", "base" ),
                        w.label( ), opt.getOrDefault( "commit-core", "" ), opt.getOrDefault( "commit-libfm", "" ), opt.getOrDefault( "commit-plugin", "" ), System.getProperty( "java.version" ),
                        "counts", "", "", "", "", lookups, includes, note.toString( ) ) );
            }
            catch( Exception e )
            {
                failed++;
                String message = detail( String.valueOf( e.getMessage( ) ) );
                System.out.println( "ERROR workload=" + w.name( ) + " :: " + e.getClass( ).getSimpleName( ) + ": " + message );
            }
        }
        if ( opt.containsKey( "csv" ) && !lines.isEmpty( ) )
        {
            append( Path.of( opt.get( "csv" ) ), lines );
        }
        System.exit( failed == 0 ? 0 : 1 );
    }

    /** Appends CSV lines to a file, writing the header first when the file is new or empty. */
    static void append( Path out, List<String> lines ) throws IOException
    {
        if ( !Files.exists( out ) || Files.size( out ) == 0 )
        {
            Files.writeString( out, CSV_HEADER + "\n" );
        }
        Files.write( out, lines, StandardCharsets.UTF_8, java.nio.file.StandardOpenOption.APPEND );
        System.out.println( "CSV " + lines.size( ) + " line(s) appended to " + out );
    }

    /** One fork: one untimed operation fills the cache, then warmup and measured iterations of one workload, each running operations for a fixed time; prints RAW lines. */
    static void run( Map<String, String> opt ) throws Exception
    {
        Workload w = workload( Path.of( opt.get( "workload" ) ) );
        Bench bench = new Bench( opt, w, false );
        int warmup = Integer.parseInt( opt.getOrDefault( "warmup", "5" ) );
        int iterations = Integer.parseInt( opt.getOrDefault( "iterations", "10" ) );
        long timeNs = Long.parseLong( opt.getOrDefault( "time-ms", "1000" ) ) * 1_000_000L;
        System.out.println( "LABEL workload=" + w.name( ) + " template=" + w.label( ) );
        com.sun.management.ThreadMXBean threads = (com.sun.management.ThreadMXBean) ManagementFactory.getThreadMXBean( );
        long thread = Thread.currentThread( ).getId( );
        bench.operation( w, null, null );
        for ( int i = -warmup; i < iterations; i++ )
        {
            long ops = 0;
            long alloc = threads.getThreadAllocatedBytes( thread );
            long start = System.nanoTime( );
            long elapsed;
            do
            {
                bench.operation( w, null, null );
                ops++;
                elapsed = System.nanoTime( ) - start;
            }
            while ( elapsed < timeNs );
            alloc = threads.getThreadAllocatedBytes( thread ) - alloc;
            if ( i >= 0 )
            {
                System.out.println( "RAW variant=" + opt.getOrDefault( "variant", "base" ) + " workload=" + w.name( ) + " fork=" + opt.getOrDefault( "fork", "1" ) + " iteration=" + ( i + 1 )
                        + " nsPerOp=" + ( elapsed / ops ) + " bytesPerOp=" + ( alloc / ops ) + " ops=" + ops + " processes=" + w.processes( ) );
            }
        }
        System.out.println( "SINK " + ( bench.sink & 1 ) );
    }

    /** Aggregates the RAW, COUNTS and META lines of a raw file into one CSV line per variant and workload, appended to --csv. */
    static void report( Map<String, String> opt ) throws IOException
    {
        Map<String, List<Map<String, String>>> raw = new LinkedHashMap<>( );
        Map<String, Map<String, String>> warm = new HashMap<>( );
        Map<String, Map<String, String>> meta = new HashMap<>( );
        Map<String, String> labels = new HashMap<>( );
        for ( String line : Files.readAllLines( Path.of( opt.get( "raw" ) ) ) )
        {
            String[] parts = line.split( " ", 2 );
            if ( parts.length < 2 ) continue;
            Map<String, String> f = fields( parts[1] );
            switch ( parts[0] )
            {
                case "RAW" -> raw.computeIfAbsent( f.get( "variant" ) + "\t" + f.get( "workload" ), k -> new ArrayList<>( ) ).add( f );
                case "COUNTS" -> { if ( "warm".equals( f.get( "phase" ) ) ) warm.put( f.get( "variant" ) + "\t" + f.get( "workload" ), f ); }
                case "META" -> meta.put( f.get( "variant" ), f );
                case "LABEL" -> labels.put( f.get( "workload" ), f.get( "template" ) );
                default -> { }
            }
        }
        List<String> lines = new ArrayList<>( );
        Map<String, double[]> byKey = new LinkedHashMap<>( );
        for ( Map.Entry<String, List<Map<String, String>>> e : raw.entrySet( ) )
        {
            String variant = e.getKey( ).split( "\t" )[0];
            String workload = e.getKey( ).split( "\t" )[1];
            List<Map<String, String>> rows = e.getValue( );
            double[] us = rows.stream( ).mapToDouble( r -> Long.parseLong( r.get( "nsPerOp" ) ) / 1000.0 ).sorted( ).toArray( );
            double[] alloc = rows.stream( ).mapToDouble( r -> Long.parseLong( r.get( "bytesPerOp" ) ) ).sorted( ).toArray( );
            Map<String, List<Double>> perFork = new TreeMap<>( );
            for ( Map<String, String> r : rows )
            {
                perFork.computeIfAbsent( r.get( "fork" ), k -> new ArrayList<>( ) ).add( Long.parseLong( r.get( "nsPerOp" ) ) / 1000.0 );
            }
            double[] forkMedians = perFork.values( ).stream( ).mapToDouble( l -> median( l.stream( ).mapToDouble( Double::doubleValue ).sorted( ).toArray( ) ) ).sorted( ).toArray( );
            double score = median( us );
            double error = ( forkMedians[forkMedians.length - 1] - forkMedians[0] ) / 2;
            int processes = Integer.parseInt( rows.get( 0 ).get( "processes" ) );
            Map<String, String> c = warm.getOrDefault( e.getKey( ), Map.of( ) );
            Map<String, String> m = meta.getOrDefault( variant, Map.of( ) );
            String lookups = c.isEmpty( ) ? "" : fmt( Double.parseDouble( c.get( "getTemplate" ) ) / processes );
            String includes = c.isEmpty( ) ? "" : fmt( ( Double.parseDouble( c.get( "include" ) ) + Double.parseDouble( c.get( "autoInclude" ) ) ) / processes );
            String note = "processes/op=" + processes + " forks=" + perFork.size( ) + " iterations=" + us.length + " p5..p95=" + fmt( percentile( us, 5 ) ) + ".." + fmt( percentile( us, 95 ) )
                    + " fork medians=" + fmt( forkMedians[0] ) + ".." + fmt( forkMedians[forkMedians.length - 1] ) + ( m.containsKey( "settings" ) ? " " + m.get( "settings" ) : "" )
                    + ( c.isEmpty( ) ? "" : " sha256=" + c.get( "sha256" ) );
            lines.add( csv( LocalDateTime.now( ).format( DateTimeFormatter.ofPattern( "yyyy-MM-dd'T'HH:mm" ) ), opt.getOrDefault( "lot", "C1" ), workload + "/" + variant,
                    labels.getOrDefault( workload, workload ), m.getOrDefault( "commit_core", "" ), m.getOrDefault( "commit_libfm", "" ), m.getOrDefault( "commit_plugin", "" ),
                    System.getProperty( "java.version" ), "avgt", fmt( score ), fmt( error ), "us/op", fmt( median( alloc ) ), lookups, includes, note ) );
            byKey.put( e.getKey( ), new double[] { score, forkMedians[0], forkMedians[forkMedians.length - 1], forkMedians.length } );
            System.out.println( "RESULT " + workload + "/" + variant + " " + fmt( score ) + " us/op (fork medians " + fmt( forkMedians[0] ) + ".." + fmt( forkMedians[forkMedians.length - 1] ) + ") alloc " + fmt( median( alloc ) ) + " B/op" );
        }
        compare( byKey );
        if ( opt.containsKey( "csv" ) )
        {
            append( Path.of( opt.get( "csv" ) ), lines );
        }
    }

    /** Prints, per workload, each variant against the first one: ratio of medians and whether the fork intervals (two forks at least) are disjoint. */
    static void compare( Map<String, double[]> byKey )
    {
        Map<String, String> first = new HashMap<>( );
        for ( Map.Entry<String, double[]> e : byKey.entrySet( ) )
        {
            String variant = e.getKey( ).split( "\t" )[0];
            String workload = e.getKey( ).split( "\t" )[1];
            String base = first.putIfAbsent( workload, e.getKey( ) );
            if ( base == null ) continue;
            double[] a = byKey.get( base );
            double[] b = e.getValue( );
            boolean disjoint = b[2] < a[1] || b[1] > a[2];
            String verdict = Math.min( a[3], b[3] ) < 2 ? " (one fork: no conclusion)" : disjoint ? " (fork intervals disjoint)" : " (fork intervals overlap: no conclusion)";
            System.out.println( "COMPARE " + workload + " " + variant + "/" + base.split( "\t" )[0] + " = " + fmt( b[0] / a[0] ) + verdict );
        }
    }

    /** The object wrapper class and its incompatible_improvements. */
    static String wrapperLabel( ObjectWrapper wrapper )
    {
        String name = wrapper.getClass( ).getSimpleName( );
        return wrapper instanceof freemarker.ext.beans.BeansWrapper ? name + "(" + ( (freemarker.ext.beans.BeansWrapper) wrapper ).getIncompatibleImprovements( ) + ")" : name;
    }

    /** The median of sorted values. */
    static double median( double[] sorted )
    {
        int n = sorted.length;
        return n % 2 == 1 ? sorted[n / 2] : ( sorted[n / 2 - 1] + sorted[n / 2] ) / 2;
    }

    /** The nearest-rank percentile of sorted values. */
    static double percentile( double[] sorted, int p )
    {
        int rank = (int) Math.ceil( p / 100.0 * sorted.length );
        return sorted[Math.max( 0, Math.min( sorted.length - 1, rank - 1 ) )];
    }

    /** A number with at most three decimals. */
    static String fmt( double d )
    {
        return new java.math.BigDecimal( d ).setScale( 3, java.math.RoundingMode.HALF_UP ).stripTrailingZeros( ).toPlainString( );
    }

    /** One CSV line, quoting the fields that need it. */
    static String csv( String... values )
    {
        StringBuilder b = new StringBuilder( );
        for ( String v : values )
        {
            if ( b.length( ) > 0 ) b.append( ',' );
            b.append( v.contains( "," ) || v.contains( "\"" ) ? "\"" + v.replace( "\"", "\"\"" ) + "\"" : v );
        }
        return b.toString( );
    }

    /** The key=value fields of a line. */
    static Map<String, String> fields( String line )
    {
        Map<String, String> f = new HashMap<>( );
        for ( String token : line.split( " " ) )
        {
            int eq = token.indexOf( '=' );
            if ( eq > 0 ) f.put( token.substring( 0, eq ), token.substring( eq + 1 ) );
        }
        String settings = line.contains( " settings=" ) ? line.substring( line.indexOf( " settings=" ) + 10 ) : null;
        if ( settings != null ) f.put( "settings", settings );
        String template = line.startsWith( "workload=" ) && line.contains( " template=" ) ? line.substring( line.indexOf( " template=" ) + 10 ) : null;
        if ( template != null ) f.put( "template", template );
        return f;
    }

    /** --name value pairs; a flag followed by another option or nothing is "true". */
    static Map<String, String> options( String[] args )
    {
        Map<String, String> opt = new HashMap<>( );
        for ( int i = 0; i < args.length; i++ )
        {
            String name = args[i].substring( 2 );
            if ( i + 1 < args.length && !args[i + 1].startsWith( "--" ) )
            {
                opt.put( name, args[++i] );
            }
            else
            {
                opt.put( name, "true" );
            }
        }
        return opt;
    }

    /** A comma-separated list, blanks dropped. */
    static List<String> list( String value )
    {
        List<String> l = new ArrayList<>( );
        if ( value == null ) return l;
        for ( String s : value.split( "," ) )
        {
            if ( !s.isBlank( ) ) l.add( s.trim( ) );
        }
        return l;
    }

    /** The datastore values of comma-separated files: the core_datastore INSERT lines of a .sql file, else a properties file; later files win. */
    static Map<String, String> datastore( String files ) throws IOException
    {
        Map<String, String> values = new HashMap<>( );
        java.util.regex.Pattern insert = java.util.regex.Pattern.compile( "(?i)INSERT INTO core_datastore\\s+VALUES\\s*\\(\\s*'([^']*+(?:''[^']*+)*+)'\\s*,\\s*'([^']*+(?:''[^']*+)*+)'" );
        for ( String file : list( files ) )
        {
            if ( file.endsWith( ".sql" ) )
            {
                java.util.regex.Matcher m = insert.matcher( Files.readString( Path.of( file ) ) );
                while ( m.find( ) )
                {
                    values.put( m.group( 1 ).replace( "''", "'" ), m.group( 2 ).replace( "''", "'" ) );
                }
                continue;
            }
            Properties p = new Properties( );
            try ( Reader r = Files.newBufferedReader( Path.of( file ) ) )
            {
                p.load( r );
            }
            p.forEach( ( k, v ) -> values.put( k.toString( ), v.toString( ) ) );
        }
        return values;
    }

    /** Reads a workload file: {"name", "description", "inline": {name: text}, "steps": [{"template", "model", "repeat", "lenient"}]}. */
    @SuppressWarnings( "unchecked" )
    static Workload workload( Path file ) throws IOException
    {
        Map<String, Object> json = (Map<String, Object>) new Json( Files.readString( file ) ).value( );
        List<Step> steps = new ArrayList<>( );
        for ( Object o : (List<Object>) json.get( "steps" ) )
        {
            Map<String, Object> s = (Map<String, Object>) o;
            Object repeat = s.get( "repeat" );
            steps.add( new Step( (String) s.get( "template" ), (Map<String, Object>) s.getOrDefault( "model", Map.of( ) ), repeat == null ? 1 : ( (Number) repeat ).intValue( ), Boolean.TRUE.equals( s.get( "lenient" ) ) ) );
        }
        Map<String, String> inline = new LinkedHashMap<>( );
        ( (Map<String, Object>) json.getOrDefault( "inline", Map.of( ) ) ).forEach( ( k, v ) -> inline.put( k, (String) v ) );
        String name = (String) json.getOrDefault( "name", file.getFileName( ).toString( ).replaceFirst( "\\.json$", "" ) );
        return new Workload( name, (String) json.getOrDefault( "description", "" ), inline, steps );
    }

    /** The lines of a FreeMarker message that say what failed and where, joined with " | ", up to its stack trace. */
    static String detail( String message )
    {
        StringBuilder out = new StringBuilder( );
        int kept = 0;
        for ( String line : message.split( "\n" ) )
        {
            String t = line.trim( );
            if ( t.startsWith( "----" ) || t.startsWith( "FTL stack trace" ) || kept == 6 ) break;
            if ( !t.isEmpty( ) ) out.append( kept++ == 0 ? "" : " | " ).append( t );
        }
        return out.toString( );
    }

    /** Lowercase hexadecimal of bytes. */
    static String hex( byte[] bytes )
    {
        StringBuilder b = new StringBuilder( );
        for ( byte x : bytes ) b.append( String.format( "%02x", x ) );
        return b.toString( );
    }

    /** Minimal JSON reader: objects, arrays, strings, numbers, booleans, null. */
    static final class Json
    {
        final String s;
        int i;

        Json( String s )
        {
            this.s = s;
        }

        /** The next value. */
        Object value( )
        {
            ws( );
            char c = s.charAt( i );
            if ( c == '{' ) return object( );
            if ( c == '[' ) return array( );
            if ( c == '"' ) return string( );
            if ( s.startsWith( "true", i ) ) { i += 4; return Boolean.TRUE; }
            if ( s.startsWith( "false", i ) ) { i += 5; return Boolean.FALSE; }
            if ( s.startsWith( "null", i ) ) { i += 4; return null; }
            int start = i;
            while ( i < s.length( ) && "+-0123456789.eE".indexOf( s.charAt( i ) ) >= 0 ) i++;
            String n = s.substring( start, i );
            return n.matches( "-?\\d+" ) ? (Object) Long.parseLong( n ) : (Object) Double.parseDouble( n );
        }

        /** An object, keys in order. */
        Map<String, Object> object( )
        {
            Map<String, Object> m = new LinkedHashMap<>( );
            i++;
            ws( );
            if ( s.charAt( i ) == '}' ) { i++; return m; }
            while ( true )
            {
                ws( );
                String key = string( );
                ws( );
                i++;
                m.put( key, value( ) );
                ws( );
                if ( s.charAt( i++ ) == '}' ) return m;
            }
        }

        /** An array. */
        List<Object> array( )
        {
            List<Object> l = new ArrayList<>( );
            i++;
            ws( );
            if ( s.charAt( i ) == ']' ) { i++; return l; }
            while ( true )
            {
                l.add( value( ) );
                ws( );
                if ( s.charAt( i++ ) == ']' ) return l;
            }
        }

        /** A string with its escapes resolved. */
        String string( )
        {
            StringBuilder b = new StringBuilder( );
            i++;
            while ( s.charAt( i ) != '"' )
            {
                char c = s.charAt( i++ );
                if ( c != '\\' ) { b.append( c ); continue; }
                char e = s.charAt( i++ );
                switch ( e )
                {
                    case 'n' -> b.append( '\n' );
                    case 't' -> b.append( '\t' );
                    case 'r' -> b.append( '\r' );
                    case 'u' -> { b.append( (char) Integer.parseInt( s.substring( i, i + 4 ), 16 ) ); i += 4; }
                    default -> b.append( e );
                }
            }
            i++;
            return b.toString( );
        }

        /** Skips white space. */
        void ws( )
        {
            while ( i < s.length( ) && Character.isWhitespace( s.charAt( i ) ) ) i++;
        }
    }
}
