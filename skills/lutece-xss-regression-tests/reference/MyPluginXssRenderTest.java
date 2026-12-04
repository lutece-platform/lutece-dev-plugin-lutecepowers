package fr.paris.lutece.plugins.myplugin.web;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.File;
import java.io.StringWriter;
import java.util.HashMap;
import java.util.Map;

import org.jsoup.Jsoup;
import org.jsoup.nodes.Document;
import org.jsoup.nodes.Element;
import org.junit.jupiter.api.Test;

import fr.paris.lutece.portal.service.template.HtmlAttributesMethod;
import fr.paris.lutece.portal.service.template.HtmlMarkup;
import freemarker.cache.FileTemplateLoader;
import freemarker.cache.MultiTemplateLoader;
import freemarker.cache.StringTemplateLoader;
import freemarker.cache.TemplateLoader;
import freemarker.core.HTMLOutputFormat;
import freemarker.template.Configuration;

/**
 * Renders view_myplugin.html with hostile values, as the controller fills its model, and asserts the escaped output.
 * FreeMarker only: the core macros are stand-ins, safeUrl() and cssUrl() are the core functions of the exploded webapp.
 */
public class MyPluginXssRenderTest
{
    private static final String TEMPLATES_ROOT = "webapp/WEB-INF/templates";
    private static final String CORE_TEMPLATES_ROOT = "target/lutece/WEB-INF/templates";
    private static final String TEMPLATE = "skin/plugins/myplugin/view_myplugin.html";
    private static final String STUBS = "xss_test_stubs.ftl";
    private static final String STUBS_SOURCE = "<#include '/skin/themes/macros/utilities/functions/safeUrl.ftl'>"
            + "<#include '/skin/themes/macros/utilities/functions/cssUrl.ftl'>"
            + "<#macro cTpl rest...><#nested></#macro>";

    private static final String MARK_ITEM = "item";
    private static final String TEXT = "\"><svg onload=alert(1)>";
    private static final String[] URLS = { "javascript:alert(1)", "JaVa\tScript:alert(1)", " javascript:alert(1)", "data:text/html,x" };
    private static final String SCRIPT = "</script><script>alert(1)</script>'";

    /**
     * Renders the template with the core configuration of HTML templates.
     *
     * @param model
     *            the model
     * @return the HTML
     * @throws Exception
     *             if the rendering fails
     */
    private static String render( Map<String, Object> model ) throws Exception
    {
        StringTemplateLoader stubs = new StringTemplateLoader( );
        stubs.putTemplate( STUBS, STUBS_SOURCE );
        Configuration cfg = new Configuration( Configuration.VERSION_2_3_35 );
        cfg.setOutputFormat( HTMLOutputFormat.INSTANCE );
        cfg.setAutoEscapingPolicy( Configuration.ENABLE_IF_DEFAULT_AUTO_ESCAPING_POLICY );
        cfg.setURLEscapingCharset( "UTF-8" );
        cfg.setNumberFormat( "0.######" );
        cfg.setTemplateLoader( new MultiTemplateLoader( new TemplateLoader[] {
                stubs, new FileTemplateLoader( new File( TEMPLATES_ROOT ) ), new FileTemplateLoader( new File( CORE_TEMPLATES_ROOT ) )
        } ) );
        cfg.addAutoInclude( STUBS );
        cfg.setSharedVariable( "htmlAttributes", new HtmlAttributesMethod( true ) );
        StringWriter writer = new StringWriter( );
        cfg.getTemplate( TEMPLATE ).process( model, writer );

        return writer.toString( );
    }

    /**
     * The model the controller builds, one value replaced.
     *
     * @param strKey
     *            the key of the value
     * @param value
     *            the value
     * @return the model
     */
    private static Map<String, Object> model( String strKey, Object value )
    {
        Map<String, Object> item = new HashMap<>( );
        item.put( "title", "Title" );
        item.put( "url", "jsp/site/Portal.jsp?page=myplugin" );
        item.put( "intro", HtmlMarkup.of( "<p>Intro</p>" ) );
        item.put( strKey, value );
        Map<String, Object> model = new HashMap<>( );
        model.put( MARK_ITEM, item );

        return model;
    }

    /**
     * A value in text and in an attribute is escaped and adds no element nor attribute.
     *
     * @throws Exception
     *             if the rendering fails
     */
    @Test
    public void testTextIsEscaped( ) throws Exception
    {
        String strHtml = render( model( "title", TEXT ) );
        Document doc = Jsoup.parse( strHtml );

        assertTrue( strHtml.contains( "&quot;&gt;&lt;svg onload=alert(1)&gt;" ), strHtml );
        assertTrue( doc.select( "svg, [onload]" ).isEmpty( ), strHtml );
    }

    /**
     * A URL from data with another scheme than http, https, mailto or tel is replaced by the fallback of safeUrl().
     *
     * @throws Exception
     *             if the rendering fails
     */
    @Test
    public void testUrlIsReplaced( ) throws Exception
    {
        for ( String strUrl : URLS )
        {
            Document doc = Jsoup.parse( render( model( "url", strUrl ) ) );

            assertFalse( doc.select( "a[href=#]" ).isEmpty( ), strUrl );
            for ( Element a : doc.select( "a[href]" ) )
            {
                assertFalse( a.attr( "href" ).replaceAll( "[\\x00-\\x20]", "" ).toLowerCase( ).matches( "(javascript|data|vbscript):.*" ), a.outerHtml( ) );
            }
        }
    }

    /**
     * A value in a script string can neither end the string nor the script element.
     *
     * @throws Exception
     *             if the rendering fails
     */
    @Test
    public void testScriptStringIsEscaped( ) throws Exception
    {
        int nScripts = Jsoup.parse( render( model( "title", "Title" ) ) ).select( "script" ).size( );
        String strHtml = render( model( "title", SCRIPT ) );

        assertEquals( nScripts, Jsoup.parse( strHtml ).select( "script" ).size( ), strHtml );
        assertTrue( strHtml.contains( "<\\/script><script>alert(1)<\\/script>\\'" ), strHtml );
    }

    /**
     * HTML the application builds keeps its tags as markup; the same HTML as a String is text.
     *
     * @throws Exception
     *             if the rendering fails
     */
    @Test
    public void testMarkupKeepsItsTags( ) throws Exception
    {
        assertTrue( render( model( "intro", HtmlMarkup.of( "<p>Intro</p>" ) ) ).contains( "<p>Intro</p>" ) );
        assertTrue( render( model( "intro", "<p>Intro</p>" ) ).contains( "&lt;p&gt;Intro&lt;/p&gt;" ) );
    }
}
