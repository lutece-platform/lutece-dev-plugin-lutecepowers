---
description: "Lutece 8 JspBean/XPage constraints: CDI annotations, @Controller attributes, CRUD lifecycle, CSRF policy, Models, pagination"
paths:
  - "**/web/**/*.java"
---

# Web Beans — Lutece 8

## JspBean (back-office admin)

- MUST have CDI scope + `@Named` + `@Controller` + extend `MVCAdminJspBean`. Without a scope annotation and `@Named`, the page will be BLANK.
- **Scope rule**: `@SessionScoped` if the bean stores per-user state as instance fields (working objects like `_task`, filters, multi-step context). This is the typical case for CRUD beans. Note: with `@Inject @Pager IPager` pagination state is managed automatically — no manual `_strCurrentPageIndex`/`_nItemsPerPage` fields needed. `@RequestScoped` if the bean is stateless (no session instance fields). A `@RequestScoped` bean that calls `getPlugin( )` overrides it with `PluginService.getPlugin( PLUGIN_NAME )`: the inherited one is set by `init` from the `plugin_name` parameter only, so it is null on every request without it (WB10).
- Right check: `processController()` calls `init(request, right)` itself with the `@Controller.right` value. Do NOT call `init()` from the JSP or from the bean. `init()` is only for non-MVC beans (portlets, legacy JspBeans).

### `@Controller` attributes (admin, `fr.paris.lutece.portal.util.mvc.admin.annotations.Controller`)

| Attribute | Required | Meaning |
|---|---|---|
| `controllerJsp` | yes | JSP file name, e.g. `"ManageTasks.jsp"` |
| `controllerPath` | yes | JSP folder, e.g. `"jsp/admin/plugins/myplugin/"`: the real folder of the JSP, the core registers the actions under `controllerPath + controllerJsp` and matches it with the requested path |
| `right` | yes | Admin right code checked by `init()`, e.g. `"MYPLUGIN_MANAGEMENT"` |
| `pageTitleProperty` / `pageTitleI18nKey` | no | Default page title |
| `pagePathI18nKey` | no | Default page path |
| `securityTokenEnabled` | no (default `false`) | Enables automatic CSRF handling — set it to `true` (see below) |

```java
@SessionScoped
@Named
@Controller( controllerJsp = "ManageTasks.jsp", controllerPath = "jsp/admin/plugins/myplugin/", right = "MYPLUGIN_MANAGEMENT", securityTokenEnabled = true )
public class TaskJspBean extends MVCAdminJspBean
```

`@Named` without value names the bean `taskJspBean`, the name its JSPs call. All the plugins of a site share one bean
namespace: a generic class name (`CommentJspBean`, `CategoryJspBean`, `AttachmentJspBean`) collides with another
plugin's and the site does not deploy (`WELD-001414`, SI88). Give such a bean a value prefixed with the plugin,
without a dot (EL reads a dot as a property): `@Named( "myPluginCommentJspBean" )`, and call that name from the JSPs.

## XPage (front-office site)

- `@Named("plugin.xpage.id")` + `@Controller` + extend `MVCApplication`. The `@Named` value MUST be `<plugin name>.xpage.<application-id>`: the core resolves the CDI bean by that name (`XPageAppService.registerXPageApplication`).
- Declared in plugin.xml `<applications>` with `<application-id>` only, no `<application-class>`.
- A view or an action that refuses (an object the user may not reach, a token the XPage checks itself) throws `AccessDeniedException`: `MVCApplication` answers 403 with one WARN line in `lutece.security`. Any other runtime exception is a 500.

### `@Controller` attributes (xpage, `fr.paris.lutece.portal.util.mvc.xpage.annotations.Controller`)

| Attribute | Required | Meaning |
|---|---|---|
| `xpageName` | yes | Page name in the URL (`Portal.jsp?page=<xpageName>`) |
| `pageTitleProperty` / `pageTitleI18nKey` | no | Default page title |
| `pagePathProperty` / `pagePathI18nKey` | no | Default page path |
| `securityTokenEnabled` | no (default `false`) | Enables automatic CSRF handling — set it to `true` (see below) |

```java
@SessionScoped
@Named( "myplugin.xpage.tasks" )
@Controller( xpageName = "tasks", pageTitleI18nKey = "myplugin.xpage.tasks.pageTitle", pagePathI18nKey = "myplugin.xpage.tasks.pagePathLabel", securityTokenEnabled = true )
public class TasksXPage extends MVCApplication
```

## Models — MANDATORY

- **NEVER use `getModel()`** — it is deprecated.
- **NEVER use `new HashMap<>()`** to build the model manually.
- **Preferred form**: declare a `Models model` parameter on the `@View`/`@Action` method — the core resolves it (`mvc/binding/ModelsParameterResolver`). Field injection `@Inject private Models _models;` is accepted. Both are the same request-scoped object: `getPage()`/`getXPage()` read it automatically.
- `Models.asMap()` returns an **unmodifiable** map — all `put()` calls go through the `Models` object.

```java
@View( value = VIEW_MANAGE_TASKS, defaultView = true )
public String getManageTasks( Models model, HttpServletRequest request )
{
    model.put( MARK_TASK_LIST, TaskHome.getTasksList( ) );
    return getPage( PROPERTY_PAGE_TITLE_MANAGE_TASKS, TEMPLATE_MANAGE_TASKS );
}
```

## CRUD Lifecycle — Strict Naming

| Method | Role | Returns |
|---|---|---|
| `getManageEntities()` | List view | HTML template |
| `getCreateEntity()` | Create form | HTML template |
| `doCreateEntity()` | Create action | Redirect URL |
| `getModifyEntity()` | Edit form | HTML template |
| `doModifyEntity()` | Edit action | Redirect URL |
| `getConfirmRemoveEntity()` | Confirm dialog | AdminMessage URL |
| `doRemoveEntity()` | Delete action | Redirect URL |

View and action constants share the same value for a given form: `VIEW_CREATE_ENTITY = ACTION_CREATE_ENTITY = "createEntity"`. This is what lets the automatic CSRF token generated by the view match the action (see below).

## Every `do*` Method — Mandatory Order

1. Bind + validate: `@Valid @ModelAttribute Entity entity, BindingResult bindingResult` parameters (or `populate(entity, request)` + `validate(entity)` for legacy beans)
2. On `bindingResult.isFailed()`: `model.put( MVCUtils.MARK_ERRORS, bindingResult.getAllErrors( ) )` and return the form view
3. Business logic: `EntityHome.create(entity)`
4. Redirect: `redirectView(request, VIEW_MANAGE)` — `request` MUST be a method parameter. A redirect to a URL the bean does not build (the login page of the authentication module, a configured page) goes through `AppPathService.getAbsoluteUrl( request, url )`: a relative URL resolves against the folder of the JSP (`jsp/admin/plugins/<plugin>/`), and a module's URL may already be absolute

`populate` first sets every boolean field of the bean to false (`BeanUtil.populate`), then writes the posted values. A
modify action loads the row by the posted id before populating it, and sets back each boolean the form does not carry
(a state, an active flag): otherwise saving the form turns it off.

A bean loaded from the database is populated with its editable properties only, never with the whole request:
`populateEditable( bean, request, setEditableProperties )` of `AdminFeaturesPageJspBean` (lutece-core 8.1;
`BeanUtil.populate( bean, request, locale, setEditableProperties )` elsewhere), the names as the bean names them. It
compares them after `BeanUtil.convertUnderscores`, which maps `id_form`, `idForm`, `id__form` to the same property, so
a check after `populate` or a list of refused names is not needed and would miss a variant. Identifiers and nested
objects (`logo.idFile`) are never in that set.

A check that must hold whatever the action (a captcha, a validation control) sits in the one method every path goes
through, the save, not in each action. Before fixing such a check, grep every caller of what it guards: a control
played in two places stays open through the one not fixed.

A helper that returns a URL for its caller to redirect to does not call `redirect( )` itself: the second redirect
throws `IllegalStateException`.

`BindingResult` API (`mvc/binding/BindingResult.java`): `isFailed()`, `getAllMessages()`, `getAllErrors()`, `getBindingErrors()`, `getValidationErrors()`, `getErrors(param)`. Each `ParamError` exposes `getMessage()` and `getParamName()`. No `hasErrors()` / `getDefaultMessage()` (Spring names).

## Access — an action checks again what its view filters

A view that hides rows or choices does not restrict the request: every view and action that loads an object by its id,
or receives a value, checks it again on the server and refuses otherwise.

- Workgroup: when the listing filters by workgroup (`AdminWorkgroupService.getAuthorizedCollection`), each row loaded
  by its id is checked, `AdminWorkgroupService.isAuthorized( resource, (User) getUser( ) )` (WG01).
- RBAC permission on the object: `RBACService.isAuthorized( … )`; for a page,
  `isAuthorizedAdminPage( nIdPage, PageResourceIdService.PERMISSION_MANAGE, user )` (`IPageService`).
- User level: an action on a user or a right applies the level rules its view applied (core `RightJspBean`).
- Every submitted value (right, role, user, workgroup, class name) is one the form offered: compare it with the list the
  view built, never trust an id or a list from the request. The values of the target the user could not see or choose
  stay as they are: they are not removed because the form did not post them (core `AdminUserJspBean`, roles and
  workgroups).
- An export or a bulk action works on exactly the rows the list view shows, with the same filters and checks.
- A screen behind a second right (advanced parameters behind a feature right) checks that right in its actions too.
- A removal refused while the object is in use tests everything the removal deletes (its children, what depends on
  them), in the confirmation view and again in the action.

The CSRF token proves the form came from the application, not that the user may act on the object.

## Request values parsed defensively

A malformed or unknown value answers a page or an `AdminMessage`, never a 500: parse with
`NumberUtils.toInt( strId, default )` (commons-lang3), check the loaded object is not null, then answer as in Errors from
a view below. An `Integer.parseInt` or a dereference on a missing row turns a typing error into a
`NumberFormatException` or a `NullPointerException`.

A request value kept in session (a filter, a search text, selected ids) is validated before it is stored: a number
with `NumberUtils.toInt` or a try-parse helper, a date parsed, a choice among the allowed values. An invalid value is
ignored (no filter), never stored: stored, it fails again at every rendering of the page that reads the session.

An action validates before it writes into a session object: a value set on the session `_item` and then refused stays
there, and the same form submitted again finds nothing changed and passes. An action loads what it needs from the
request, never from a field a view was supposed to set: a second tab has reset it.

## CSRF Policy — `securityTokenEnabled = true` (single source of truth)

Set `securityTokenEnabled = true` on every `@Controller` (JspBean and XPage). A controller left without it checks POST and the token itself in every action that writes, the front office actions that change a response being filled in included. This is the current core mechanism; manual `MARK_TOKEN` / `validate()` is legacy.

What the core does (`SecurityTokenHandler`, `SecurityTokenFilterAdmin`, `SecurityTokenFilterSite`, `AppTemplateService`):
- **Generation**: on each `@View` (and default view) a token is generated for the action named by `@View.securityTokenAction`, or by the view value when the attribute is empty. `getPage()`/`getXPage()` put it in the model under `_csrftoken` and `AppTemplateService` injects `<input type="hidden" name="_csrftoken">` into every `<form ... method="post">` of the rendered template. Templates need nothing but `method="post"` on a form that posts an action: a form without `method` is a GET form and gets no token (403 on submission).
- **Validation**: the filter validates the token of every `@Action` of the controller, and of a GET/HEAD one as the policy below says. A missing or invalid token answers 403 (`sendError`), with a WARN of the logger `lutece.security` naming the action, the controller and the referer, and the page `skin/site/page_error403.html`.
- **Confirm dialogs**: `@View( value = VIEW_CONFIRM_REMOVE, securityTokenAction = ACTION_REMOVE )` generates the token for the remove action; `AdminMessageService` / `SiteMessageService` confirmation pages pick it up from the session and post it with the confirmation form.
- **Token key shared by a view and its actions**: each rendering of a `@View` issues one token, under its `securityTokenAction` (or the view name); a POSTed `@Action` consumes one valid `_csrftoken` under its own `securityTokenAction` (or the action name), several values posted, one is enough. A token is single use, and the core keeps at most `lutece.security.token.maxPerAction` (50) per key and session, the oldest dropped. An action posted from a list declares `@Action( value = ACTION_X, securityTokenAction = TOKEN_X )`, the key of the view; otherwise its token is refused with a 403 (plugin-genericattributes: the entry type list and its enable, move up and move down actions).
  - **One token per rendering** is enough when every submission leads to a new rendering (submit, action, redirect, view): every form of the page posts the same `_csrftoken`.
  - **One token per form** when several forms of one rendering can each be submitted without a new rendering (a results page, a new tab): the view calls `getSecurityTokenService( ).getToken( request, TOKEN_X )` once per form, puts each under its own model name, and each form posts its own as `_csrftoken` (module-mylutece-users `MyLuteceSearchUserJspBean`, import results). Each `getToken` call also writes its token into the MVC model as `_csrftoken` (`SecurityTokenService.fillSecurityToken`), overwriting the previous one: write in each form the token of its own model name, never rely on `_csrftoken` for the extra forms. Paginate beyond about 50 forms per key, or raise the property.
  - **A fresh token before each submission**, recommended for a page that posts by script (several forms, repeated submissions): a GET `@View` with `@ResponseBody` returns a token in its JSON body, the script fetches it with `cache: 'no-store'` just before each POST and sends it as `_csrftoken` (core `themes/admin/shared/js/editors/lutece-editor-upload.js`).
- **Never a token in a URL**: no token in a link, in a GET form or in a redirect URL. The core writes the token into posted forms only (`SecurityTokenHandler`), so a GET search form stays clean.
- **Opt-out per action**: `@Action( value = ACTION_X, securityTokenDisabled = true )` — only for actions that do not change state (AJAX reads, imports validated otherwise). Never on an action that changes state.
- **In a controller with an `@Action` or a `@View`, only `@Action` methods are actions**: a helper named `do…` is not one and changes no token check (`SecurityTokenHandler.registerActions`). A controller without any `@Action` or `@View` has every `do…` method handled without token: give it `@Action`s. A test posts every action without a token and expects the refusal.
- **The back office page preview checks the token of an XPage action** like `Portal.jsp`: an XPage form that posts its token on the front office works in the preview, no other path.
- **An exclusion in `*.securityTokenFilterAdmin.exclude` is removed** once the form posts its token: a leftover exclusion leaves the action unchecked.

```java
@View( value = VIEW_CONFIRM_REMOVE_TASK, securityTokenAction = ACTION_REMOVE_TASK )
public String getConfirmRemoveTask( HttpServletRequest request )
{
    UrlItem url = new UrlItem( getActionUrl( ACTION_REMOVE_TASK ) );
    url.addParameter( PARAMETER_ID_TASK, request.getParameter( PARAMETER_ID_TASK ) );
    return redirect( request, AdminMessageService.getMessageUrl( request, MESSAGE_CONFIRM_REMOVE_TASK, url.getUrl( ), AdminMessage.TYPE_CONFIRMATION ) );
}

@Action( ACTION_REMOVE_TASK )
public String doRemoveTask( HttpServletRequest request )
{
    TaskHome.remove( Integer.parseInt( request.getParameter( PARAMETER_ID_TASK ) ) );
    return redirectView( request, VIEW_MANAGE_TASKS );
}
```

**Delete from a list.** The list links a confirmation view by GET, without token
(`ManageTasks.jsp?view=confirmRemoveTask&id=3`); the view changes nothing and redirects to an
`AdminMessage.TYPE_CONFIRMATION` whose URL is the action without token (example above); `admin/util/message.html`
renders a POST `<@tform>` that carries the token as a hidden field, and the `@Action` checks it
(`securityTokenEnabled = true`). Extra values go in the parameters map of `getMessageUrl( request, key, args,
titleKey, url, target, type, parameters, backUrl )`, posted as hidden fields: a bean without `@Controller` puts its
own token there (core `AdminWorkgroupJspBean.getConfirmRemoveWorkgroup`). Alternative: a small POST `<@tform>` per
row carrying a token (above) and `data-lutece-confirm` on its submit button (`rules/freemarker-escaping.md`).
Never `?action=removeTask&id=3&token=…` in an `href` (the v7 pattern), never a link to an `@Action`, never
`securityTokenDisabled` on it.

**Blind spots of the automatic token**: write the controller around them and
cover each one with a negative e2e scenario:
- **An `@Action` requested by GET or HEAD** (a link, an `<img>`, a GET fetch) follows `lutece.mvc.action.getPolicy`
  (core `lutece.properties`, `SecurityTokenHandler`): `log` by default, the action runs only with a valid token, as a
  POST, and a WARN of `lutece.security` names it; `token` the same without the WARN; `refuse` answers 405 with
  `Allow: POST`; `allow` runs it unchecked. `lutece.mvc.action.getPolicy.allowed` lists `controller:action` entries
  served as `allow`. A `@View` is never concerned. Every mutation stays a POST form (a link goes to a confirmation
  `@View`, never to the action), with no method check in the plugin; the negative e2e scenario that forges the GET
  without token expects the refusal (403, 405 under `refuse`).
- **A `@View` never calls a `do*` `@Action` of its bean** (MV05): a view is a GET, the filter checks only the action
  the request names, so the write runs unvalidated, and a crawler or a link preview triggers it. A view with nothing
  to show (an entry type without creation screen, a workflow action without form) redirects to an
  `AdminMessage.TYPE_CONFIRMATION` (FO: `SiteMessage.TYPE_CONFIRMATION`) whose form posts the action with its token.
- **One token per rendered view**: `@View.securityTokenAction` names a single action. A screen with several mutations
  (move, copy, enable per row) shares the token key of the view (`@Action.securityTokenAction`, above),
  routes them through one dispatching action posted with an operation field, or through confirmation views, each
  carrying its own token.

Forbidden with `securityTokenEnabled = true`: `SecurityTokenService.MARK_TOKEN` in the model, `validate()`, `@Inject SecurityTokenService` in the bean, `getToken()` except for a shared token named by `@Action.securityTokenAction` and the token an `AdminMessage` confirmation carries to its action (core `EditorProfileJspBean`). Keep them ONLY in non-MVC beans (no `@Controller`), where `getSecurityTokenService()` (inherited from `AdminFeaturesPageJspBean`) is the accessor.

A portlet bean (`PortletJspBean`, no `@Controller`): the common portlet form (`create_portlet.html`,
`modify_portlet.html`) posts a `_csrftoken`, the model value `portlet_token`, checked by
`PortletJspBean.setPortletCommonData`. A plugin with its own portlet form (not the common template) posts that token
as `_csrftoken`; its other mutations carry their own token (`skills/lutece-update-plugin/patterns/mvc-patterns.md`
§11).

## Parameter names — never `action_…` or `view_…` for data

`MVCUtils.getAction` reads the `action` parameter and, without one, takes the first parameter whose name starts with
`action_` as the action (`action_save` → action `save`); `getView` does the same with `view` and `view_`. That is how a
form with several submit buttons names what was clicked (`<@button type='submit' name='action_modifyItem' />`,
`name='view_manageItems'` to cancel). The prefixes belong to that use: no data parameter, form field or URL parameter
is named `action_…` or `view_…` (MV09).

- XPage with `securityTokenEnabled = true`: `SecurityTokenFilterSite` checks the token of whatever action the request
  names, before the page runs and on a GET too (`lutece.mvc.action.getPolicy`, `log` by default, checks the token).
  `Portal.jsp?page=x&view=changePassword&action_successful=…` names the action `successful`: 403, the view is never
  called.
- Back office: the name is checked, or run, when a controller declares an action of that name; a `view_…` field that
  matches a view renders that view instead of running the posted action (views dispatch first). Otherwise the log
  carries `No method found to process action|view`.
- A request naming both a view and an action runs the view, never the action (`findViewAnnotedMethod` is tried
  first): a form submitted by an `action_…` button carries no `view=` in its `action` URL; its identifiers are hidden
  fields.

Name the data for what it holds (`success_url`, `display_mode`). The same holds for a field a module adds to a form
another plugin's controller receives (entry type, workflow task).

Core 8.0.2: an invalid token throws `AccessDeniedException` (back office: `AdminTokenAccessDeniedException`) instead of
the 403, and a multipart request drops its query string (`action=` / `view=` go in hidden fields of the form).

## Request parameters arrive raw (lutece-core 8.1)

lutece-core 8.1 no longer rewrites the request parameters: the sanitize mode of `SafeRequestFilter` is removed
(`lutece.properties`); only a rejection mode remains, off by default. `request.getParameter( )` returns
the text as typed, and FreeMarker auto-escaping escapes it where a template prints it.

- Store the value as typed. Never escape it in Java before storing (`replace( "&", "&amp;" )`,
  `StringEscapeUtils.escapeHtml*`, an own escaping helper, a multipart special case): the template escapes it a
  second time and the page shows `L&amp;#39;idée` (WB11).
- Rich text a user or an administrator typed (an editor, BBCode rendered to HTML) is stored as typed and printed
  through `${richText(x)}` or `HtmlMarkup.ofSanitized( x )`, never `?no_esc`.
- A project that stored escaped text before 8.1 (the core filter wrote `&#39;`, `&#34;`, `&#61;`, `&amp;`… into
  every parameter of `/jsp/admin/*` and `/jsp/site/*`) decodes its plain text columns once, in an upgrade changeset,
  as `update_db_lutece_core-8.0.2-8.1.0.sql` (rev3) does for the core: a `REPLACE` chain per column, `WHERE col LIKE
  '%&%;%'`, columns holding HTML left out.

## Errors from a view

`addError( … )` then `redirectView( … )` carries the message only from an `@Action` (the redirect goes through the
alert-message handler). From a `@View` the message is lost: the next page shows no error. A view that cannot render
(unknown or non-numeric id) answers an `AdminMessage` of type STOP (`redirect( request,
AdminMessageService.getMessageUrl( request, key, AdminMessage.TYPE_STOP ) )`); an action that refuses its input
uses `addError` + `redirectView` back to the form.

A message whose button returns to the screen the user came from (core 8.1):
`AdminMessageService.getMessageUrlReturningTo( request, key, args, type, strReturnUrl )`. The browser goes back in its
history (what was typed is kept); with no previous page (a new tab) the button opens `strReturnUrl`. Build that URL
on the server (`getViewFullUrl( VIEW_X )`, ids), never from a request parameter or the `Referer`: the button accepts
any http(s) URL, so a URL read from the request is an open redirect.

## Uploads refused by the DOS guard

The core `DosGuardFilter` refuses a large upload (above 10 KB, chunked bodies included) sent by the same client within
`lutece.upload.dosguard.minInterval` (2 s) with HTTP 429. A script that sends several uploads queues them, or waits and
retries on 429 with a message; behind a proxy the site declares it in `lutece.security.trustedProxies`, otherwise every
user shares one address.

## Responses written by the bean

A `@ResponseBody` view returns its data only (the JSON a `@paginationAjax` table parses), never a page fragment: the
controller JSP writes nothing after it (`rules/jsp-admin.md`).

## Admin dashboard component

`getName( )` returns the `<dashboard-component-name>` of the plugin XML, the value the core sets with `setName`: it
stores the column and order under that name (`core_admin_dashboard.dashboard_name`). Never override it with a
translated label (plugin-captcha `CaptchaLutecePanelJspBean`); the title is translated in the template.

A component whose template posts to a token-enabled controller puts the token of that action in its own model: the
core adds `_csrftoken` to the forms of a template only when its model carries one, and no controller fills the model
of a component: `model.put( SecurityTokenHandler.MARK_CSRF_TOKEN, securityTokenService.getToken( request, ACTION_X ) )`.
The same holds for any renderer outside a controller.

## Unit tests of a JspBean

A test registers a user before calling a view or an action: `AdminUserUtils.registerAdminUserWithRight( request, new
AdminUser( ), RIGHT_X )` (library-lutece-unit-testing) then `bean.init( request, RIGHT_X )`, as core
`RightJspBeanTest` does.

## Pagination (list views)

Use `@Inject @Pager IPager` for CDI-managed pagination (recommended). The `@Pager` qualifier configures paginator name, list bookmark, default items per page, and base URL. Call `_pager.withListItem(list).populateModels(request, model, getLocale())`. For AJAX tables, add a `@View` `@ResponseBody` endpoint (the macro fetches it by GET) and use the `paginationAjax` macro. Full example: core `web/style/PortletTemplateJspBean.java`; `defaultItemsPerPage` names a property, not a number, declared in the plugin's properties (MV08: an undeclared key pages by 50 whatever is configured). `withListItem` and `withIdList` return the pager to its first page; a bean that keeps its own page index resets it when a filter changes, otherwise the filtered list opens on a page it no longer has.
