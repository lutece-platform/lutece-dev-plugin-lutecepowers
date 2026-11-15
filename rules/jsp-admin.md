---
description: "Lutece 8 JSP constraints: admin feature JSP boilerplate, bean naming, errorPage, no init() for MVC beans"
paths:
  - "**/*.jsp"
---

# JSP Admin Pages — Lutece 8

## Boilerplate (MANDATORY)

Each admin-feature MUST have a JSP in `webapp/jsp/admin/plugins/{name}/`:

```jsp
<%@ page errorPage="../../ErrorPage.jsp" %>

${ pageContext.setAttribute( 'strContent', entityJspBean.processController( pageContext.request , pageContext.response ) ) }

<jsp:include page="../../AdminHeader.jsp" />

${ pageContext.getAttribute( 'strContent' ) }

<%@ include file="../../AdminFooter.jsp" %>
```

Reference: `~/.lutece-references/lutece-core/webapp/jsp/admin/theme/ManageThemes.jsp`, `~/.lutece-references/lutece-form-plugin-forms/webapp/jsp/admin/plugins/forms/ManageForms.jsp`.

## Rules

- One JSP per `@Controller` bean. Views and actions are dispatched by `processController()` from the `view=` / `action=` parameters — no separate `DoXxx.jsp` files.
- **A migration keeps no legacy admin JSP.** A `DoXxx.jsp` (or any admin JSP) calling a bean that is not a `@Controller` is ported to `MVCAdminJspBean`, whatever its size: the core's CSRF filter only covers `@Action` methods, so a legacy action accepts a forged call. `verify-migration.sh` fails on it (JS04). Portlet JspBeans are the one exception (their token: CS01).
- **An insert service** (the "insert a link" popups of the editors) ports to a `@Controller` too, but the core does not
  obtain it through CDI: `InsertService.getSelectionActionBean()` instantiates the class by reflection, and the
  core's `admin/insert/page_insertservice_data.html` reads `selectionActionBean.subCategories`. The bean keeps a
  public no-argument constructor and a `getSubCategories()` method (only the legacy `InsertServiceJspBean` base
  class provided it); without it the insert list throws a FreeMarker InvalidReferenceException.
- NEVER call `init()` in the JSP: `processController()` calls `init(request, right)` itself with the `@Controller.right` value. `${bean.init(request, bean.RIGHT_X)}` is also invalid EL (a static constant cannot be read through an instance).
- `init()` in a JSP is only for non-MVC beans (portlet JspBeans without `@Controller`).
- No `<jsp:useBean>`, no scriptlets (`<% %>`, `<%= %>`). The bean is resolved by CDI name in EL.
- `processController()` returns `null` when the bean has already written the response (a `@ResponseBody` view, a
  redirect, a download, a 405): the JSP then adds nothing. lutece-core 8.1 (develop, 398123934) closes the response
  after a `@ResponseBody` view or a download, so the header and footer are dropped; on a core without it, the JSP
  includes header, content and footer only when `strContent` is not null (plugin-verifybackurl
  `ManageAuthorizedUrls.jsp`, a scriptlet JS02 reports: say why in the report).
- Download endpoints: `${ entityJspBean.download( pageContext.request, pageContext.response ) }` after the `errorPage` directive, no header/footer.

## Bean Naming

The bean name is `{entity}JspBean` in **camelCase**: `taskJspBean`, `projectJspBean`, `formResponseJspBean`.

This name MUST match the `@Named` value (or default CDI name) of the corresponding JSPBean class (`@SessionScoped` if stateful, `@RequestScoped` if stateless).
