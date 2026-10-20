package fr.paris.lutece.plugins.example.web;

import java.io.StringReader;
import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

import jakarta.servlet.http.HttpServletRequest;

import org.apache.commons.lang3.math.NumberUtils;

import freemarker.cache.StringTemplateLoader;
import freemarker.template.Configuration;
import freemarker.template.Template;

import fr.paris.lutece.portal.service.template.AppTemplateService;
import fr.paris.lutece.util.html.HtmlTemplate;

public class ExampleTemplateJspBean
{
    private static final String TEMPLATE_PREVIEW = "admin/plugins/example/preview.html";

    public String doPreview( HttpServletRequest request, Locale locale ) throws Exception
    {
        Map<String, Object> model = new HashMap<>( );
        String strBody = request.getParameter( "body" );
        // ruleid: lutece-template-source-untrusted
        HtmlTemplate template = AppTemplateService.getTemplateFromStringFtl( strBody, locale, model );
        // ruleid: lutece-template-source-untrusted
        AppTemplateService.getTemplateFromStringFtl( "preview", "<p>" + strBody + "</p>", locale, model, true );
        // ok: lutece-template-source-untrusted
        AppTemplateService.getTemplateFromStringFtl( "<p>${name}</p>", locale, model );
        model.put( "body", strBody );
        // ok: lutece-template-source-untrusted
        AppTemplateService.getTemplateFromStringFtl( "<p>${body}</p>", locale, model );
        // ok: lutece-template-source-untrusted
        AppTemplateService.getTemplate( TEMPLATE_PREVIEW, locale, model );
        int nIdTemplate = NumberUtils.toInt( request.getParameter( "id_template" ), -1 );
        // ok: lutece-template-source-untrusted
        AppTemplateService.getTemplateFromStringFtl( _templateService.getSource( nIdTemplate ), locale, model );
        return template.getHtml( );
    }

    public void doRaw( HttpServletRequest request, Configuration cfg ) throws Exception
    {
        String strSource = request.getParameter( "source" );
        if ( strSource != null )
        {
            // ruleid: lutece-template-source-untrusted
            Template tpl = new Template( "raw", new StringReader( strSource ), cfg );
        }
        // ruleid: lutece-template-source-untrusted
        Template tpl2 = new Template( "raw", request.getHeader( "X-Template" ), cfg );
        StringTemplateLoader loader = new StringTemplateLoader( );
        // ruleid: lutece-template-source-untrusted
        loader.putTemplate( "raw", strSource );
        // ok: lutece-template-source-untrusted
        loader.putTemplate( "fixed", "<p>${label}</p>" );
        // ok: lutece-template-source-untrusted
        Template tpl3 = new Template( "fixed", new StringReader( "<p>${label}</p>" ), cfg );
    }

    public String fromStore( String strTemplate, Locale locale )
    {
        // ok: lutece-template-source-untrusted
        return AppTemplateService.getTemplateFromStringFtl( strTemplate, locale, null ).getHtml( );
    }
}
