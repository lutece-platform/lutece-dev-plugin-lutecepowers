package fr.paris.lutece.plugins.example.web;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.ws.rs.GET;
import jakarta.ws.rs.QueryParam;

import org.apache.commons.text.StringEscapeUtils;

import fr.paris.lutece.portal.service.editor.RichTextContentService;
import fr.paris.lutece.portal.service.html.XSSSanitizerService;
import fr.paris.lutece.portal.service.message.MessageHtml;
import fr.paris.lutece.portal.service.template.AppTemplateService;
import fr.paris.lutece.portal.service.template.HtmlMarkup;
import fr.paris.lutece.portal.web.LocalVariables;

public class ExampleJspBean
{
    private static final String MARK_CONTENT = "content";

    public String getView( HttpServletRequest request )
    {
        Map<String, Object> model = new HashMap<>( );
        String strComment = request.getParameter( "comment" );
        // ruleid: lutece-html-markup-untrusted
        model.put( MARK_CONTENT, HtmlMarkup.of( strComment ) );
        // ruleid: lutece-html-markup-untrusted
        model.put( "title", HtmlMarkup.of( "<b>" + request.getParameter( "title" ) + "</b>" ) );
        StringBuilder sbHtml = new StringBuilder( "<ul>" );
        sbHtml.append( "<li>" );
        sbHtml.append( request.getHeader( "Referer" ) );
        sbHtml.append( "</li>" );
        // ruleid: lutece-html-markup-untrusted
        model.put( "list", HtmlMarkup.of( sbHtml.toString( ) ) );
        // ok: lutece-html-markup-untrusted
        model.put( "sanitized", HtmlMarkup.ofSanitized( strComment ) );
        // ok: lutece-html-markup-untrusted
        model.put( "rich", RichTextContentService.getMarkup( strComment ) );
        // ok: lutece-html-markup-untrusted
        model.put( "text", strComment );
        // ok: lutece-html-markup-untrusted
        model.put( "constant", HtmlMarkup.of( "<span class=\"badge\">new</span>" ) );
        return "";
    }

    public void doSave( HttpServletRequest request ) throws Exception
    {
        String [ ] tabValues = request.getParameterValues( "value" );
        List<String> listHtml = new ArrayList<>( );
        for ( String strValue : tabValues )
        {
            listHtml.add( "<li>" + strValue + "</li>" );
        }
        // ruleid: lutece-html-markup-untrusted
        HtmlMarkup.ofAll( listHtml );
        if ( tabValues.length > 0 )
        {
            // ruleid: lutece-html-markup-untrusted
            Object [ ] args = { MessageHtml.of( tabValues [0] ) };
        }
        String strClean = XSSSanitizerService.sanitize( request.getParameter( "body" ) );
        // ok: lutece-html-markup-untrusted
        HtmlMarkup.of( strClean );
        // ok: lutece-html-markup-untrusted
        HtmlMarkup.of( "<em>" + StringEscapeUtils.escapeHtml4( request.getParameter( "name" ) ) + "</em>" );
        Map<String, Object> model = new HashMap<>( );
        model.put( "name", request.getParameter( "name" ) );
        String strRendered = AppTemplateService.getTemplate( "admin/plugins/example/fragment.html", null, model ).getHtml( );
        // ok: lutece-html-markup-untrusted
        HtmlMarkup.of( strRendered );
        String strId = request.getParameter( "id" );
        int nId = Integer.parseInt( strId );
        // ok: lutece-html-markup-untrusted
        HtmlMarkup.of( "<span>" + nId + "</span>" );
    }

    public void fromLocalRequest( )
    {
        try
        {
            String strLabel = LocalVariables.getRequest( ).getParameter( "label" );
            // ruleid: lutece-html-markup-untrusted
            MessageHtml.of( "<strong>" + strLabel + "</strong>" );
        }
        catch( Exception e )
        {
            // ok: lutece-html-markup-untrusted
            HtmlMarkup.of( "" );
        }
    }

    @GET
    public String getRest( @QueryParam( "q" ) String strQuery )
    {
        // ruleid: lutece-html-markup-untrusted
        return HtmlMarkup.of( strQuery ).toString( );
    }

    public String fromService( String strHtml )
    {
        // ok: lutece-html-markup-untrusted
        return HtmlMarkup.of( strHtml ).toString( );
    }
}
