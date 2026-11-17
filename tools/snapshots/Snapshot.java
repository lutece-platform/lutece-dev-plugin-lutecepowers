import freemarker.cache.ConditionalTemplateConfigurationFactory;
import freemarker.cache.FileExtensionMatcher;
import freemarker.cache.FileTemplateLoader;
import freemarker.cache.FirstMatchTemplateConfigurationFactory;
import freemarker.cache.MultiTemplateLoader;
import freemarker.cache.TemplateLoader;
import freemarker.core.CSSOutputFormat;
import freemarker.core.HTMLOutputFormat;
import freemarker.core.JSONOutputFormat;
import freemarker.core.JavaScriptOutputFormat;
import freemarker.core.TemplateClassResolver;
import freemarker.core.TemplateHTMLOutputModel;
import freemarker.template.Configuration;
import freemarker.template.Template;
import freemarker.template.TemplateDateModel;
import freemarker.template.TemplateExceptionHandler;
import freemarker.template.TemplateMethodModelEx;
import freemarker.template.TemplateModel;
import freemarker.template.TemplateModelException;
import freemarker.template.TemplateNumberModel;
import freemarker.template.TemplateScalarModel;
import freemarker.template.Version;

import java.io.File;
import java.io.StringWriter;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.text.MessageFormat;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.TimeZone;
import java.util.TreeSet;
import java.util.function.Function;

/**
 * Renders the snapshot cases of an artefact with the production configuration of AbstractFreeMarkerTemplateService
 * (library-freemarker, buildConfiguration) and, adapted, the error normalisation of the lutece-core macro harness
 * (src/test/e2e/macros/MacroHarness.java, ac922f3d0). One case is a template and a JSON model (Render.Json:
 * {"$date": ...} is a date, {"$markup": ...} an HTML markup value); a name the model lacks is missing, as in production.
 * Writes each rendering to out/render/<case>, a failed one as "!! <exception>: <message>", and prints one line per
 * case: CASE, the case, cold and warm rendering time in ms, length, status, i18n keys resolving to nothing.
 * Settings come from system properties: snap.core, snap.templates, snap.out, snap.escape, snap.ii, snap.locale,
 * snap.includes (comma separated), snap.imports (namespace=path, comma separated), snap.messages (JSON table).
 * The htmlAttributes function of the core is shared when the compiled core is on the class path.
 */
public class Snapshot
{
    /** A message method formatted the way AbstractMessageFormatTemplateMethod does: the pattern, then MessageFormat when arguments follow. */
    static class Message implements TemplateMethodModelEx
    {
        final Function<String, String> pattern;
        final Locale locale;

        /** A message method reading its patterns from a lookup. */
        Message( Function<String, String> pattern, Locale locale )
        {
            this.pattern = pattern;
            this.locale = locale;
        }

        /** The pattern of the key, formatted with the remaining arguments. */
        public Object exec( @SuppressWarnings( "rawtypes" ) List arguments ) throws TemplateModelException
        {
            if ( arguments.isEmpty( ) )
            {
                throw new TemplateModelException( "Must be called with at least one argument (the message key)" );
            }
            String key = ( (TemplateScalarModel) arguments.get( 0 ) ).getAsString( );
            String value = pattern.apply( key );
            if ( arguments.size( ) == 1 )
            {
                return value;
            }
            Object[] args = new Object[arguments.size( ) - 1];
            for ( int i = 1; i < arguments.size( ); i++ )
            {
                Object arg = arguments.get( i );
                if ( arg instanceof TemplateScalarModel ) args[i - 1] = ( (TemplateScalarModel) arg ).getAsString( );
                else if ( arg instanceof TemplateNumberModel ) args[i - 1] = ( (TemplateNumberModel) arg ).getAsNumber( );
                else if ( arg instanceof TemplateDateModel ) args[i - 1] = ( (TemplateDateModel) arg ).getAsDate( );
                else throw new TemplateModelException( "Unsupported argument type : " + arg );
            }
            return new MessageFormat( value, locale ).format( args, new StringBuffer( ), null ).toString( );
        }
    }

    /** Entry point: the case and its model file ("-" for none), pair after pair. */
    @SuppressWarnings( "unchecked" )
    public static void main( String[] args ) throws Exception
    {
        System.setProperty( "org.freemarker.loggerLibrary", "none" );
        String core = System.getProperty( "snap.core" );
        String templates = System.getProperty( "snap.templates" );
        Path out = Path.of( System.getProperty( "snap.out" ) );
        boolean escape = Boolean.parseBoolean( System.getProperty( "snap.escape", "true" ) );
        Locale locale = Locale.forLanguageTag( System.getProperty( "snap.locale", "fr" ) );
        Map<String, Object> table = new HashMap<>( );
        String messages = System.getProperty( "snap.messages", "" );
        if ( !messages.isEmpty( ) && Files.isRegularFile( Path.of( messages ) ) )
        {
            table = Render.Json.parse( Files.readString( Path.of( messages ) ) );
        }
        Map<String, Object> i18nTable = section( table, "i18n" );
        Map<String, Object> dskeyTable = section( table, "dskey" );
        Path webInf = Path.of( core ).getParent( );
        Bundles bundles = new Bundles( webInf == null ? null : webInf.resolve( "classes" ), webInf == null ? null : webInf.resolve( "lib" ),
                Render.sourceBundles( templates ), Render.sourceBundles( core ) );

        Configuration cfg = new Configuration( new Version( System.getProperty( "snap.ii", "2.3.35" ) ) );
        cfg.setNewBuiltinClassResolver( TemplateClassResolver.ALLOWS_NOTHING_RESOLVER );
        cfg.setAPIBuiltinEnabled( false );
        cfg.setDefaultEncoding( "UTF-8" );
        for ( String include : list( System.getProperty( "snap.includes", "" ) ) )
        {
            cfg.addAutoInclude( include );
        }
        for ( String entry : list( System.getProperty( "snap.imports", "" ) ) )
        {
            cfg.addAutoImport( entry.substring( 0, entry.indexOf( '=' ) ), entry.substring( entry.indexOf( '=' ) + 1 ) );
        }
        cfg.setSharedVariable( "i18n", new Message( key -> i18nTable.containsKey( key ) ? String.valueOf( i18nTable.get( key ) )
                : bundles.value( key ) != null ? bundles.value( key ) : key, locale ) );
        cfg.setSharedVariable( "dskey", new Message( key -> dskeyTable.containsKey( key ) ? String.valueOf( dskeyTable.get( key ) ) : "DS Value Missing", locale ) );
        cfg.setSharedVariable( "richTextEditorBackOffice", (TemplateMethodModelEx) a -> "" );
        cfg.setSharedVariable( "richTextEditorFrontOffice", (TemplateMethodModelEx) a -> "" );
        cfg.setSharedVariable( "richText", (TemplateMethodModelEx) a -> richText( a, escape ) );
        try
        {
            Class<?> htmlAttributes = Class.forName( "fr.paris.lutece.portal.service.template.HtmlAttributesMethod" );
            cfg.setSharedVariable( "htmlAttributes", htmlAttributes.getConstructor( boolean.class ).newInstance( false ) );
        }
        catch( ClassNotFoundException e )
        {
            System.out.println( "NOTE\thtmlAttributes not shared: a core macro calling it renders its error (put the compiled core on the class path)" );
        }
        cfg.setLazyAutoImports( true );
        cfg.setLocalizedLookup( false );
        if ( escape )
        {
            cfg.setOutputFormat( HTMLOutputFormat.INSTANCE );
            cfg.setAutoEscapingPolicy( Configuration.ENABLE_IF_DEFAULT_AUTO_ESCAPING_POLICY );
            cfg.setTemplateConfigurations( new FirstMatchTemplateConfigurationFactory(
                    new ConditionalTemplateConfigurationFactory( new FileExtensionMatcher( "js" ), Render.withOutputFormat( JavaScriptOutputFormat.INSTANCE ) ),
                    new ConditionalTemplateConfigurationFactory( new FileExtensionMatcher( "json" ), Render.withOutputFormat( JSONOutputFormat.INSTANCE ) ),
                    new ConditionalTemplateConfigurationFactory( new FileExtensionMatcher( "css" ), Render.withOutputFormat( CSSOutputFormat.INSTANCE ) ) )
                    .allowNoMatch( true ) );
        }
        cfg.setNumberFormat( "0.######" );
        cfg.setURLEscapingCharset( "UTF-8" );
        cfg.setSetting( "date_format", "en".equals( locale.getLanguage( ) ) ? "MM'/'dd'/'yyyy" : "dd'/'MM'/'yyyy" );
        cfg.setLocale( locale );
        cfg.setTimeZone( TimeZone.getTimeZone( "Europe/Paris" ) );
        cfg.setTemplateExceptionHandler( TemplateExceptionHandler.RETHROW_HANDLER );
        cfg.setLogTemplateExceptions( false );
        cfg.setTemplateLoader( new Render.NoThemeOverride( new MultiTemplateLoader(
                new TemplateLoader[] { new FileTemplateLoader( new File( templates ) ), new FileTemplateLoader( new File( core ) ) } ) ) );

        Path render = out.resolve( "render" );
        for ( int i = 0; i + 1 < args.length; i += 2 )
        {
            String id = args[i];
            String template = id.replaceFirst( "@[^/]*?(?=\\.[^./]*$|$)", "" );
            Map<String, Object> model = new HashMap<>( );
            if ( !"-".equals( args[i + 1] ) )
            {
                model = Render.Json.parse( Files.readString( Path.of( args[i + 1] ) ) );
                if ( model.containsKey( "paginator" ) )
                {
                    model.put( "paginator", Render.paginator( model.get( "paginator" ) ) );
                }
                if ( !escape )
                {
                    model = (Map<String, Object>) plain( model );
                }
            }
            String html;
            long cold = 0, warm = 0;
            Set<String> missing = new TreeSet<>( );
            try
            {
                long start = System.nanoTime( );
                html = process( cfg, template, model );
                cold = System.nanoTime( ) - start;
                start = System.nanoTime( );
                process( cfg, template, model );
                warm = System.nanoTime( ) - start;
                for ( Map.Entry<String, Object> e : i18nTable.entrySet( ) )
                {
                    html = html.replace( "#i18n{" + e.getKey( ) + "}", String.valueOf( e.getValue( ) ) );
                }
                html = bundles.localize( html, missing );
            }
            catch( Exception e )
            {
                html = "!! " + normalise( e, core, templates );
            }
            Path file = render.resolve( id );
            Files.createDirectories( file.getParent( ) );
            Files.writeString( file, html, StandardCharsets.UTF_8 );
            System.out.printf( Locale.ROOT, "CASE\t%s\t%.2f\t%.2f\t%d\t%s\t%s%n", id, cold / 1e6, warm / 1e6, html.length( ),
                    html.startsWith( "!! " ) ? "error" : "ok", String.join( ",", missing ) );
        }
    }

    /** Processes a template against a root model and returns its output. */
    static String process( Configuration cfg, String template, Map<String, Object> model ) throws Exception
    {
        Template t = cfg.getTemplate( template );
        StringWriter writer = new StringWriter( );
        t.process( model, writer );
        return writer.toString( );
    }

    /** The richText stand-in: the content as markup, unsanitized (the core sanitizes it). */
    static Object richText( @SuppressWarnings( "rawtypes" ) List arguments, boolean escape ) throws TemplateModelException
    {
        if ( arguments.size( ) != 1 )
        {
            throw new TemplateModelException( "richText( content ) takes one argument" );
        }
        Object argument = arguments.get( 0 );
        String content = argument instanceof TemplateHTMLOutputModel ? HTMLOutputFormat.INSTANCE.getMarkupString( (TemplateHTMLOutputModel) argument )
                : argument instanceof TemplateScalarModel ? ( (TemplateScalarModel) argument ).getAsString( ) : "";
        return escape ? HTMLOutputFormat.INSTANCE.fromMarkup( content ) : content;
    }

    /** The model with every markup value turned into its string, as a model built before auto-escaping holds it. */
    @SuppressWarnings( "unchecked" )
    static Object plain( Object value ) throws TemplateModelException
    {
        if ( value instanceof TemplateHTMLOutputModel )
        {
            return HTMLOutputFormat.INSTANCE.getMarkupString( (TemplateHTMLOutputModel) value );
        }
        if ( value instanceof Map )
        {
            Map<String, Object> copy = new LinkedHashMap<>( );
            for ( Map.Entry<String, Object> e : ( (Map<String, Object>) value ).entrySet( ) ) copy.put( e.getKey( ), plain( e.getValue( ) ) );
            return copy;
        }
        if ( value instanceof List )
        {
            List<Object> copy = new ArrayList<>( );
            for ( Object o : (List<Object>) value ) copy.add( plain( o ) );
            return copy;
        }
        return value;
    }

    /** The exception (the cause of a template that failed on an earlier attempt) and its message without stack trace, positions, local paths or object hashes. */
    static String normalise( Throwable e, String core, String templates )
    {
        Throwable t = e;
        while ( t.getCause( ) != null && String.valueOf( t.getMessage( ) ).contains( "on an earlier attempt" ) )
        {
            t = t.getCause( );
        }
        String message = String.valueOf( t.getMessage( ) );
        int cut = message.indexOf( "----" );
        return t.getClass( ).getSimpleName( ) + ": " + ( cut > 0 ? message.substring( 0, cut ) : message ).replace( core, "<core>" )
                .replace( templates, "<templates>" ).replaceAll( "line \\d+, column \\d+", "L" )
                .replaceAll( "(baseDir|canonicalBasePath)=\"[^\"]*\"", "$1" ).replaceAll( "@[0-9a-f]{5,}\\b", "" ).replaceAll( "\\s+", " " ).trim( );
    }

    /** A sub-table of the messages table, empty when absent. */
    @SuppressWarnings( "unchecked" )
    static Map<String, Object> section( Map<String, Object> table, String name )
    {
        return table.get( name ) instanceof Map ? (Map<String, Object>) table.get( name ) : new HashMap<>( );
    }

    /** The non-blank items of a comma separated list. */
    static List<String> list( String csv )
    {
        List<String> items = new ArrayList<>( );
        for ( String item : csv.split( "," ) )
        {
            if ( !item.isBlank( ) ) items.add( item.trim( ) );
        }
        return items;
    }
}
