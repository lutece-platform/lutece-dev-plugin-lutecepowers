package fr.paris.lutece.plugins.example.web;

import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;

import org.apache.commons.lang3.StringUtils;
import org.apache.commons.lang3.math.NumberUtils;

import fr.paris.lutece.portal.service.message.AdminMessage;
import fr.paris.lutece.portal.service.message.AdminMessageService;
import fr.paris.lutece.portal.service.message.SiteMessage;
import fr.paris.lutece.portal.service.message.SiteMessageService;
import fr.paris.lutece.portal.service.util.AppPathService;
import fr.paris.lutece.util.http.SecurityUtil;

public class ExampleRedirectJspBean extends MVCAdminJspBean
{
    private static final String PARAMETER_URL_RETURN = "url_return";

    public String doAction( HttpServletRequest request, HttpServletResponse response ) throws Exception
    {
        String strUrlReturn = request.getParameter( PARAMETER_URL_RETURN );
        if ( StringUtils.isNotBlank( strUrlReturn ) )
        {
            // ruleid: lutece-open-redirect
            response.sendRedirect( strUrlReturn );
        }
        // ruleid: lutece-open-redirect
        return redirect( request, request.getParameter( "back_url" ) );
    }

    public String doConfirm( HttpServletRequest request )
    {
        String strBack = request.getParameter( "back" );
        Object [ ] args = { strBack };
        // ok: lutece-open-redirect
        AdminMessageService.getMessageUrl( request, "example.message.invalid", args, AdminMessage.TYPE_STOP );
        // ok: lutece-open-redirect
        AdminMessageService.getMessageUrl( request, "example.message.invalid", new Object [ ] { strBack }, AdminMessage.TYPE_STOP );
        String strUrlRemove = JSP_REMOVE + "?" + PARAMETER_ID + "=" + request.getParameter( PARAMETER_ID );
        // ok: lutece-open-redirect
        AdminMessageService.getMessageUrl( request, "example.message.confirm", strUrlRemove, AdminMessage.TYPE_CONFIRMATION );
        // ok: lutece-open-redirect
        redirect( request, getSafeReturnUrl( request, strBack ) );
        // ruleid: lutece-open-redirect
        return AdminMessageService.getMessageUrl( request, "example.message.confirm", strBack, AdminMessage.TYPE_CONFIRMATION );
    }

    public void doSiteMessage( HttpServletRequest request ) throws Exception
    {
        String strUrl = request.getParameter( "url" );
        // ruleid: lutece-open-redirect
        SiteMessageService.setMessage( request, "example.message.done", SiteMessage.TYPE_INFO, strUrl );
        // ok: lutece-open-redirect
        SiteMessageService.setMessage( request, "example.message.done", new Object [ ] { strUrl }, SiteMessage.TYPE_INFO );
        // ok: lutece-open-redirect
        SiteMessageService.setMessage( request, "example.message.done", SiteMessage.TYPE_INFO, AppPathService.getBaseUrl( request ) );
    }

    public String doChecked( HttpServletRequest request, HttpServletResponse response ) throws Exception
    {
        String strReturnUrl = request.getParameter( "return_url" );
        if ( StringUtils.isBlank( strReturnUrl ) || !SecurityUtil.isInternalRedirectUrlSafe( strReturnUrl, request ) )
        {
            return redirect( request, AppPathService.getBaseUrl( request ) );
        }
        // ok: lutece-open-redirect
        return redirect( request, strReturnUrl );
    }

    public void doCheckedInside( HttpServletRequest request, HttpServletResponse response ) throws Exception
    {
        String strNext = request.getParameter( "next" );
        if ( SecurityUtil.isInternalRedirectUrlSafe( strNext, request ) )
        {
            // ok: lutece-open-redirect
            response.sendRedirect( strNext );
        }
        // ok: lutece-open-redirect
        response.sendRedirect( AppPathService.getBaseUrl( request ) + "jsp/admin/AdminMenu.jsp" );
        // ok: lutece-open-redirect
        response.sendRedirect( "jsp/admin/plugins/example/ManageExample.jsp?id=" + Integer.parseInt( request.getParameter( "id" ) ) );
        // ok: lutece-open-redirect
        response.sendRedirect( "jsp/admin/plugins/example/ManageExample.jsp?view=" + request.getParameter( "view" ) );
        // ruleid: lutece-open-redirect
        response.sendRedirect( "/" + request.getParameter( "path" ) );
        // ruleid: lutece-open-redirect
        response.setHeader( "Location", "https://" + request.getParameter( "host" ) + "/" );
    }

    public void setSiteMessage( HttpServletRequest request, String strMessage, int nTypeMessage, String strUrlReturn ) throws Exception
    {
        if ( StringUtils.isNotBlank( strUrlReturn ) )
        {
            // ruleid: lutece-open-redirect
            SiteMessageService.setMessage( request, strMessage, null, null, null, null, nTypeMessage, null, strUrlReturn );
        }
    }

    public void setCheckedSiteMessage( HttpServletRequest request, String strMessage, int nTypeMessage, String strUrlReturn ) throws Exception
    {
        if ( isSiteReturnUrl( strUrlReturn, AppPathService.getBaseUrl( request ) ) )
        {
            // ok: lutece-open-redirect
            SiteMessageService.setMessage( request, strMessage, null, null, null, null, nTypeMessage, null, strUrlReturn );
        }
    }

    public String doSaveTask( HttpServletRequest request )
    {
        int nIdAction = NumberUtils.toInt( request.getParameter( "id_action" ), -1 );
        String strError = _workflowService.doSaveTasksForm( nIdAction, request );
        if ( strError != null )
        {
            // ok: lutece-open-redirect
            return redirect( request, strError );
        }
        String strNextUrl = _service.getNextUrl( request.getParameter( "next" ) );
        // ruleid: lutece-open-redirect
        return redirect( request, strNextUrl );
    }

    public void redirectTo( HttpServletResponse response, String strView ) throws Exception
    {
        // ok: lutece-open-redirect
        response.sendRedirect( "jsp/admin/plugins/example/ManageExample.jsp?view=" + strView );
    }

    public static boolean isSiteReturnUrl( String strUrl, String strBaseUrl )
    {
        return strUrl != null && strUrl.startsWith( strBaseUrl );
    }
}
