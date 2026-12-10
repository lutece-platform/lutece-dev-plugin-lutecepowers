# MVC Patterns — Lutece v8

> Canonical rules: `rules/web-bean.md` (@Controller attributes, Models, CSRF policy, CRUD lifecycle). This file only shows the rewrites to v8.
> Core sources: `~/.lutece-references/lutece-core/src/java/fr/paris/lutece/portal/util/mvc/` (`commons/annotations/*`, `binding/BindingResult.java`, `binding/ParamError.java`, `admin/MVCAdminJspBean.java`, `xpage/MVCApplication.java`).

## 1. @RequestParam

Binds query parameters directly to method parameters.

### Before (pre-v8)
```java
String strName = request.getParameter("name");
int nPage = Integer.parseInt(request.getParameter("page"));
```

### After (v8)
```java
@View(VIEW_LIST)
public String getList(@RequestParam(value = "page", defaultValue = "1") int nPage,
                      @RequestParam(value = "query", defaultValue = "") String strQuery,
                      Models model) {
    return getPage(PROPERTY_PAGE_TITLE, TEMPLATE_LIST);
}
```

## 2. @RequestHeader / @CookieValue

```java
@View(VIEW_LIST)
public String getList(@RequestHeader(value = "Accept-Language") String strLang,
                      @CookieValue(value = "sessionId", defaultValue = "") String strSession) {
}
```

## 3. @ModelAttribute + BindingResult

Auto-binds request parameters to a Java bean. `BindingResult` must be the parameter right after the bound bean. Reference: xmltransformer `StylesJspBean.doCreateStyle`.

```java
@Action(ACTION_CREATE)
public String doCreate(@Valid @ModelAttribute MyItem item, BindingResult bindingResult,
                       Models model, HttpServletRequest request) {
    if (bindingResult.isFailed()) {
        model.put(MVCUtils.MARK_ERRORS, bindingResult.getAllErrors());
        return getCreate(model, request);
    }
    MyItemHome.create(item);
    return redirectView(request, VIEW_LIST);
}
```

`BindingResult` API: `isFailed()`, `getAllMessages()` (`List<String>`), `getAllErrors()` (`Set<ParamError>`), `getBindingErrors()`, `getValidationErrors()`, `getErrors(param)`. `ParamError`: `getMessage()`, `getParamName()`. There is no `hasErrors()` nor `getDefaultMessage()`.

## 4. @Validated + BindingResult

Bean validation with groups.

```java
@Action(ACTION_CREATE)
public String doCreate(@Validated({ValidationGroups.Creation.class}) @ModelAttribute MyItem item,
                       BindingResult bindingResult, HttpServletRequest request) {
    if (bindingResult.isFailed()) {
        bindingResult.getAllMessages().forEach(this::addError);
        return redirectView(request, VIEW_CREATE);
    }
    MyItemHome.create(item);
    return redirectView(request, VIEW_LIST);
}
```

## 5. @ResponseBody

Return JSON/XML directly from a method (no template rendering).

```java
@View("getData")
@ResponseBody
public List<MyItem> getData(@RequestParam("page") int nPage) {
    return MyItemHome.getItemsList(nPage, ITEMS_PER_PAGE);
}
```

Used for AJAX pagination with the `paginationAjax` macro — the macro is in core `webapp/WEB-INF/templates/admin/themes/tabler/components/pagination/paginationAdmin.ftl`, and fetches its URL by GET. A read fetched by GET is a `@View` with `@ResponseBody` (supported on views too): a GET `@Action` falls under `lutece.mvc.action.getPolicy` and is refused without a token (`rules/web-bean.md` § CSRF Policy). The core writes the body in UTF-8 and ends the response (`rules/jsp-admin.md`).

## 6. @RequestBody

Bind HTTP body (JSON/XML) to a Java object.

```java
@Action(ACTION_API_CREATE)
public String doApiCreate(@RequestBody MyItem item, HttpServletRequest request) {
    MyItemHome.create(item);
    return redirectView(request, VIEW_LIST);
}
```

## 7. CSRF — `securityTokenEnabled = true`

Policy and mechanism: `rules/web-bean.md` § CSRF Policy. Migration steps for a `@Controller` bean:

1. Add `securityTokenEnabled = true` to `@Controller`.
2. Remove `SecurityTokenService.MARK_TOKEN` puts, `getSecurityTokenService().getToken()/validate()`, `_securityTokenService` injection and `SecurityTokenService.getInstance()`.
3. Make sure each form view and its action share the same constant value (`VIEW_CREATE = ACTION_CREATE = "createItem"`), or set `@View(securityTokenAction = ACTION_X)`.
4. Confirm dialogs: `@View(value = VIEW_CONFIRM_REMOVE, securityTokenAction = ACTION_REMOVE)` redirecting to `AdminMessageService.getMessageUrl(..., TYPE_CONFIRMATION)`; the remove `@Action` needs nothing.
5. `@Action(value = ACTION_X, securityTokenDisabled = true)` only on a POST action that cannot carry a form token (an external client, an import validated otherwise) or that changes nothing; never on an action a form of the plugin posts. A GET on an `@Action` follows `lutece.mvc.action.getPolicy` (`rules/web-bean.md`).
6. Templates: remove `<input type="hidden" name="token" ...>`; the core injects `_csrftoken` into every `<form method="post">`: a form that posts an action declares `method="post"`.
7. One screen, several forms posting different actions: the page carries the token of **one** name, its view's
   `securityTokenAction` or else the view name (`SecurityTokenHandler.handleToken`), and the filter checks a POST
   against the token name of the action it names (`SecurityTokenHandler.resolveTokenAction`). An action posted from a
   list declares a shared token name, `@Action( value = ACTION_Y, securityTokenAction = TOKEN_Y )`; the forms post the token of
   the rendering, or one token each when they can be submitted without a new rendering (`rules/web-bean.md`, CSRF
   Policy). The `@Controller` declares
   `securityTokenEnabled = true` and its `controllerPath` is the real path of the JSP: the actions are registered
   under that name. Otherwise give each other action its own confirmation view (`@View( securityTokenAction =
   ACTION_Y )`), or post them all to one dispatch action named like the token. A dispatch action branches on a
   parameter only one of the forms sends, and every form of the page posts `action=` that name:
   ```java
   @View( value = VIEW_MANAGE_ASSIGNATIONS, securityTokenAction = ACTION_UPDATE_ASSIGNATIONS )
   public String getManageAssignations( HttpServletRequest request ) { … }

   @Action( ACTION_UPDATE_ASSIGNATIONS )
   public String doUpdateAssignations( HttpServletRequest request )
   {
       if ( request.getParameter( PARAMETER_ORDER ) != null )
       {
           moveItem( request );
       }
       else
       {
           assignItems( request.getParameterValues( PARAMETER_ITEM ) );
       }
       return redirect( request, VIEW_MANAGE_ASSIGNATIONS, PARAMETER_ID, nId );
   }
   ```
   Forms never nest: a `<form>` inside another is dropped by the browser, and its fields post with the outer one.
8. Rename every data parameter named `action_…` or `view_…` (constants, template fields, URLs built in Java, in
   properties and in SQL): once the bean is a `@Controller`, the dispatch reads it as an action or a view name
   (`rules/web-bean.md` § Parameter names, MV09). A v7 XPage carrying a return URL in `action_successful` answers 403
   on every page that receives it; it becomes `success_url`.
9. A v7 XPage or JSP that chose its page with `action=<name>` (`Portal.jsp?page=x&action=changePassword`): those
   pages become `@View`s and every URL the project produces says `view=<name>`: Java, templates, mail templates,
   properties, and the `core_datastore` rows of the SQL scripts (public URLs of an authentication module: the init
   script and an upgrade script for the installed rows). Left as `action=`, the URL names an action and is refused
   without a token (403). Links already sent (mails, bookmarks) stay served by an action that only redirects:
   ```java
   @Action( value = VIEW_CHANGE_PASSWORD, securityTokenDisabled = true )
   public XPage doLegacyChangePassword( HttpServletRequest request )
   {
       return redirectView( request, VIEW_CHANGE_PASSWORD );
   }
   ```
   A fallback written in `getPage( )` is never reached: the token filter answers before the page is called. Each such
   GET logs a WARN of `lutece.security` under the default `lutece.mvc.action.getPolicy=log`, and is refused (405) under
   `refuse` unless `lutece.mvc.action.getPolicy.allowed` lists `<xpage name>:<action>`.

Non-MVC beans (no `@Controller`, portlets): keep `getSecurityTokenService().getToken()/validate()` (inherited accessor), never `SecurityTokenService.getInstance()`.

## 8. MultipartItem for File Upload

See `fileupload-patterns.md` for complete migration guide.

## 9. Pagination

`@Inject @Pager IPager`: `cdi-patterns.md` §20; the `paginationAdmin` / `paginationAjax` macros: core `webapp/WEB-INF/templates/admin/themes/tabler/components/pagination/paginationAdmin.ftl`. List layout choice (`@manageFeature` vs `@table`): `rules/template-back-office.md`.

## 10. XSL portlet → HTML portlet (MANDATORY, no exception)

**Any portlet still rendered by XSL must be ported to HTML during the migration.** This is not
a choice between two options: an XSL
portlet whose type does not start with `DOCUMENT` **cannot be created or modified from the back
office at all**. `create_portlet.html` and `modify_portlet.html` render the style select under
`<#if portletType.id?starts_with('DOCUMENT')>`, so no `style` parameter is posted, and
`PortletJspBean.setPortletCommonData` returns `MANDATORY_FIELDS` for any XSL portlet without a
style. The `return` sits outside the `if` that looks for the xmltransformer plugin, so
installing that plugin changes nothing but a log line.

Depending on `plugin-xmltransformer` is a stopgap for an existing install, never the migration
target. The port is four moves:

**1. Extend the core base class.** `PortletHtmlContent` forces the HTML path: it makes
`getHtmlContent` abstract, neutralises `getXml`/`getXmlDocument` (both return `null`) and
returns `false` from `isContentGeneratedByXmlAndXsl()`. Never override that method by hand.
Build the model with `createPortletModel( )` (the portlet, its id, its device display classes, its
name when the title is shown) and render with `renderTemplate( request, TEMPLATE_DEFAULT, model )`:
it applies the template chosen for the portlet in the back office, and the default template of the
type otherwise.

```java
// Before
public class MyPortlet extends Portlet
{
    public String getXml( HttpServletRequest request ) { StringBuffer b = new StringBuffer( ); … }
    public String getXmlDocument( HttpServletRequest request ) { return XmlUtil.getXmlHeader( ) + getXml( request ); }
}
// After
public class MyPortlet extends PortletHtmlContent
{
    private static final String TEMPLATE_DEFAULT = "skin/plugins/myplugin/portlet/my_portlet.html";

    @Override
    public String getHtmlContent( HttpServletRequest request )
    {
        Map<String, Object> model = createPortletModel( );
        model.put( MARK_ITEMS, MyPortletHome.getItems( getId( ) ) );
        return renderTemplate( request, TEMPLATE_DEFAULT, model );
    }
}
```

**2. Write the skin template**, one per XSL it replaces, under
`webapp/WEB-INF/templates/skin/plugins/<plugin>/portlet/`. Reference: an HTML portlet template of a
migrated plugin under `~/.lutece-references/` (`find ~/.lutece-references -path '*templates/skin/*portlet*'`).
Port the XSL structure, do not invent a new markup: the XSL is the specification of what the
page looked like.

**3. Delete the XSL and its rows.** Remove `webapp/WEB-INF/xsl/**` for that portlet and every
`INSERT INTO core_style`, `core_style_mode_stylesheet` and `core_stylesheet` from
`src/sql/**`. Those tables left the core, so the inserts fail at install time anyway.

**4. Drop the xmltransformer dependency** if it was only there for this portlet.

What the port also fixes: the style column of `core_portlet` stops mattering, and tests no
longer need `PortletHome.getStylesList(...)`, which returns an empty list as soon as
xmltransformer is absent.

## 11. Portlet JspBean — CSRF token

The automatic filter of §7 only sees MVC controllers; a `PortletJspBean` has no `@Controller`, no `@Action`, no `@View`.

**Creation and modification: the core checks the token** (`PortletJspBean`). `getCreateTemplate( pageId, typeId[, model] )`
and `getModifyTemplate( portlet[, model] )` put `portlet_token` in the model, the core `create_portlet.html` /
`modify_portlet.html` post it as `_csrftoken`, and `setPortletCommonData( request, portlet )` validates it and returns
the URL of a STOP message when it is missing or invalid. The plugin's `doCreate` / `doModify` returns that URL
(`if ( strErrorUrl != null ) return strErrorUrl;`) before writing anything. The `create_specific` / `modify_specific`
template, included inside the core form, needs nothing. A portlet that renders its own form instead of
`getCreateTemplate` / `getModifyTemplate` posts no such token: its creation and modification are refused.

**Every other mutation carries its own token**: a row deletion, an order change, an action reached by a link or by a
form of the specific part. `getModifyTemplate( portlet, model )` takes the model that carries it (CS01).

```java
private static final String ACTION_REMOVE_ITEM = "myplugin.removePortletItem";
private static final String MARK_TOKEN_REMOVE_ITEM = "token_remove_item";

public String getModify( HttpServletRequest request )
{
    Map<String, Object> model = new HashMap<>( );
    model.put( MARK_TOKEN_REMOVE_ITEM, getSecurityTokenService( ).getToken( request, ACTION_REMOVE_ITEM ) );
    ...
    return getModifyTemplate( portlet, model ).getHtml( );
}

public String doRemoveItem( HttpServletRequest request )
{
    if ( !getSecurityTokenService( ).validate( request, ACTION_REMOVE_ITEM ) )
    {
        return AdminMessageService.getMessageUrl( request, Messages.USER_ACCESS_DENIED, AdminMessage.TYPE_STOP );
    }
    ...
}
```

```html
<@input type='hidden' name='token' value='${token_remove_item}' />
```

`getSecurityTokenService( )` is inherited from `AdminFeaturesPageJspBean`; never `SecurityTokenService.getInstance( )`.
`doCreate` / `doModify` are abstract **without** `throws`, so a refusal is an `AdminMessage`, not an
`AccessDeniedException`.

Traps:

- **One action name per operation**, and the same one on both sides. A token is one-shot: `validate` removes it from
  the session, so a page showing N rows needs N tokens for the same action — that works, the session holds a set per
  action. Give each operation its own mark (`token_order`, `token_unselect`) so one template can carry several.
- **Every mutation, not only creation.** A row deletion reached by `<@aButton href='…Do…?id=1'>` is a GET that
  writes: make it a POST form carrying its token as a hidden field, or a link to a confirmation message whose form
  posts it (`rules/web-bean.md`, Delete from a list), with its own `validate`; never a token in the URL.
- **A specific template that opens with `</form>`** (a v7 habit to nest its own forms) closes the core form early: a
  hidden field of the plugin must come *before* that tag, or it lands outside.
- **The bench's own scenarios break.** Any scenario that drove a mutation by a forged URL now gets refused, and one that
  only asserted "an error is shown" turns green for the wrong reason. Rewrite them to submit the real form, which is
  the real user path anyway.

Core 8.0.2: the common portlet form carries no token; the plugin generates one for its creation and its modification in
the `create_specific` / `modify_specific` template and validates it in `doCreate` / `doModify`, as above.

**An unknown portlet id.** Core `PortletHome.findByPrimaryKey` returns null for an id `core_portlet` does not hold,
and throws a `NullPointerException` when only the plugin's row is missing and its DAO returns null (`p.copy( … )`). Check
the result, or that the row exists through the plugin's own home or DAO, and answer by the return type:
`getModify` returns HTML that the JSP prints, so it returns an error fragment rendered from a template (an
`AdminMessage` URL would show as text); `doModify` returns a URL, so it returns
`AdminMessageService.getMessageUrl( … )`. `gru-plugin-appointment` `AbstractPortletJspBean` guards the same way.

## 12. An admin JSP outside the MVC dispatch (JS04)

One `@Controller` per JSP: `@Controller( controllerJsp = "ManageX.jsp", controllerPath = "jsp/admin/plugins/x/", right = …,
securityTokenEnabled = true )`, and the JSP prints what `processController( pageContext.request, pageContext.response )`
returns between `AdminHeader.jsp` and `AdminFooter.jsp`, and calls nothing else (core `ManageAutoIncludes.jsp` /
`AutoIncludeJspBean`). A page the JSP rendered by calling
a bean method becomes a `@View` of that controller, its `defaultView` when the admin menu links the JSP (WB12). A menu
home page that belongs to no existing controller (a dashboard listing the plugin's features) gets a small controller of
its own on its JSP rather than a second JSP of another controller. A download or an export is an `@Action` calling
`download( … )` of `MVCAdminJspBean`.
