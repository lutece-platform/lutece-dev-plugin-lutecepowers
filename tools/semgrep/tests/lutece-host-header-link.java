package fr.paris.lutece.plugins.example.web;

import java.util.HashMap;
import java.util.Locale;
import java.util.Map;

import jakarta.servlet.http.HttpServletRequest;

import fr.paris.lutece.portal.service.mail.MailService;
import fr.paris.lutece.portal.service.template.AppTemplateService;
import fr.paris.lutece.portal.service.util.AppPathService;
import fr.paris.lutece.portal.service.util.AppPropertiesService;
import fr.paris.lutece.util.html.HtmlTemplate;

public class ExampleAccountApp
{
    private static final String TEMPLATE_MAIL = "skin/plugins/example/reset_password_mail.html";

    public void doLostPassword( HttpServletRequest request, String strEmail, Locale locale )
    {
        Map<String, Object> model = new HashMap<>( );
        model.put( "reset_url", AppPathService.getBaseUrl( request ) + "jsp/site/Portal.jsp?page=example&token=1" );
        model.put( "site_link", MailService.getSiteLink( AppPathService.getBaseUrl( request ), false ) );
        HtmlTemplate template = AppTemplateService.getTemplate( TEMPLATE_MAIL, locale, model );
        // ruleid: lutece-host-header-link
        MailService.sendMailHtml( strEmail, "noreply", "noreply@example.org", "Reset", template.getHtml( ) );
    }

    public void doNotify( HttpServletRequest request, String strEmail )
    {
        String strLink = request.getScheme( ) + "://" + request.getServerName( ) + "/jsp/site/Portal.jsp";
        // ruleid: lutece-host-header-link
        MailService.sendMailText( strEmail, "noreply", "noreply@example.org", "Link", strLink );
        String strHost = request.getHeader( "Host" );
        // ruleid: lutece-host-header-link
        MailService.sendMailHtml( strEmail, "noreply", "noreply@example.org", "Link", "<a href=\"https://" + strHost + "/\">site</a>" );
        StringBuffer sbUrl = request.getRequestURL( );
        // ruleid: lutece-host-header-link
        MailService.sendMailText( strEmail, "noreply", "noreply@example.org", "Link", sbUrl.toString( ) );
        // ruleid: lutece-host-header-link
        MailService.sendMailText( strEmail, "noreply", "noreply@example.org", "Link", AppPathService.getProdUrl( request ) + "jsp/site/Portal.jsp" );
    }

    public void doDaemonMail( String strEmail )
    {
        String strProd = AppPropertiesService.getProperty( "lutece.prod.url" );
        // ok: lutece-host-header-link
        MailService.sendMailText( strEmail, "noreply", "noreply@example.org", "Link", strProd + "jsp/site/Portal.jsp" );
        // ok: lutece-host-header-link
        MailService.sendMailText( strEmail, "noreply", "noreply@example.org", "Link", AppPathService.getProdUrl( strProd ) );
    }

    public String getView( HttpServletRequest request, Locale locale )
    {
        Map<String, Object> model = new HashMap<>( );
        model.put( "webapp_url", AppPathService.getBaseUrl( request ) );
        // ok: lutece-host-header-link
        return AppTemplateService.getTemplate( TEMPLATE_MAIL, locale, model ).getHtml( );
    }
}
