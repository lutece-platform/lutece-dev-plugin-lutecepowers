---
name: lutece-secure-review
description: "Use when reviewing a Lutece Java+FreeMarker change for security: trace untrusted data from JspBean/XPage/REST through the model to the template, explain each vulnerability and propose the minimal fix. Follows each value across controller, service, database, model, template, message, mail and redirect, says who controls it, rates it HIGH, MEDIUM or LOW with the reason, and affirms only what a test or a rendering reproduces. Triggers on 'Lutece security review', 'revue de sécurité Lutece', 'trace the flow to the template', 'tracer le flux jusqu'au template', 'open redirect', 'redirection ouverte', 'SSTI', 'HtmlMarkup.of', 'Host header link'."
metadata:
  summary: "Trace untrusted data from controller to template."
---

# Tracing untrusted data from controller to template

A Lutece vulnerability is a flow: a value enters a JspBean, an XPage or a REST resource, crosses services and the
database, lands in a model key, and leaves through a template, a message, a mail or a redirect. This skill follows
those flows in a change, explains each one and proposes the smallest fix. The escaping contract is
`rules/freemarker-escaping.md`: read it first, this skill does not restate it.

## 1. Collect the sinks

- Templates and their JavaScript: run the `lutece-template-xss` skill; its findings classified **data** are the
  entry points of step 2. Do not scan templates again here.
- Java and the plugin JavaScript files:

```bash
mkdir -p target
semgrep --metrics=off --config ${LUTECEPOWERS_ROOT}/tools/semgrep src/java webapp > target/secure-review-semgrep.txt
```

| Rule | Reports | Fix |
|---|---|---|
| `lutece-html-markup-untrusted` | a request value in `HtmlMarkup.of`, `ofAll`, `MessageHtml.of` | `HtmlMarkup.ofSanitized`, `RichTextContentService.getMarkup`, or a `String` |
| `lutece-template-source-untrusted` | a request value used as FreeMarker source (`getTemplateFromStringFtl`, `new Template`, `putTemplate`) | a template resource of the plugin, the value in the model |
| `lutece-host-header-link` | a URL from `getBaseUrl( request )`, `getServerName( )`, `Host` reaching `MailService.send*` | `AppPathService.getTrustedBaseUrl( request )` (null: refuse the mail), a plugin property |
| `lutece-open-redirect` | a request value, or a `str…Url` parameter, reaching `sendRedirect`, `redirect( request, url )`, the URL of `SiteMessageService.setMessage` or `AdminMessageService.getMessageUrl` | `SecurityUtil.isInternalRedirectUrlSafe( url, request )` (library-core-utils), a whitelist method, a view |
| `lutece-js-dom-xss` | `dataset`, `getAttribute`, `.data( )`, `location` reaching `innerHTML`, `.html( )`, `insertAdjacentHTML`, `location.href` | `textContent`, `.text( )`, `setAttribute`, a URL check like `safeUrl()` |

- Semgrep CE follows a value inside one method only. It loses it through a call to another method, a field, a
  session attribute or a database row, and through chained `sb.append( a ).append( b )`. It skips test directories.
  Its report is a list of places to read, not a verdict.
- `bash ${LUTECEPOWERS_ROOT}/tools/lutece-check.sh` adds the security codes of the project (escaping on input, CSRF
  token); `lutece-check.sh --explain CODE` says what each one proves.

## 2. Trace each flow by hand

From each sink back to its sources, and from each source the change adds forward to every sink:

1. **Entry**: `request.getParameter`, `getParameterValues`, `getHeader`, cookies, an uploaded file name or content,
   a REST body or `@QueryParam`/`@PathParam`, `LocalVariables.getRequest( )` in a service.
2. **Services and storage**: a value saved and shown later (to another user, in the back office, in a mail, an
   export, a PDF) is a stored flow; follow it from the form that writes it to every template that reads it.
   A field of a session-scoped JspBean carries a value across requests.
3. **Model**: the key, its Java type (`String` is escaped, `HtmlMarkup` is not), the macro argument or `params` entry
   it becomes, the `data-*` attribute a script reads again.
4. **Exit**: the template context (step 1 of `lutece-template-xss`), a message argument (escaped) or URL (not
   checked), a mail body and its links, a redirect, a template source. A rendered page given again as template
   source runs the FreeMarker written in its data. An `id` or a `name` written by data can shadow an element or a
   global a script reads (DOM clobbering): rich text gets the `user-content-` prefix (`rules/freemarker-escaping.md`),
   any other id built from data needs the same care.

Write the flow as a chain of `FILE:LINE` from source to sink. A flow cut by a check (a whitelist, a number parse,
an enum lookup, a rights check before the action) stops there: name the check.

## 3. Classify the source

| Attacker-controlled | Server-controlled |
|---|---|
| request parameters, headers (`Host`, `Referer`), cookies, file names, REST bodies | constants, i18n keys, template resources of the plugin |
| front-office user data, stored or not | `AppPropertiesService` properties, `lutece.base.url` when set |
| back-office content another administrator reads: rich text, form and step titles, mail and workflow templates | ids parsed as numbers, enum values, URLs built from `JSP_…` paths and ids |
| `getBaseUrl( request )` when `lutece.base.url` is not set (default `config.properties`) | the context path, theme paths |
| `X-Forwarded-For` read with `getHeader`, outside `SecurityUtil.getRealIp` | `SecurityUtil.getRealIp( request )` (library-core-utils): the header only from a proxy listed in `lutece.security.trustedProxies`, ignored when the list is empty |

Back-office content is not trusted: an administrator with a narrow right attacks one with wider rights.

## 4. Rate it

| Severity | When | Lutece examples |
|---|---|---|
| HIGH | exploitable by an anonymous or front-office user, or code execution | stored XSS from a front-office form shown in the back office, a request value as template source |
| MEDIUM | needs a crafted link the victim follows, a back-office right, or a configuration | reflected XSS, open redirect, mail link from the `Host` header, XSS between administrators |
| LOW | defense in depth, no direct impact | a hatch on a value the server builds, a missing check behind another check |

Give the reason in one sentence: who controls the value, who sees the output, what runs.

## 5. Prove it

A finding is affirmed only when it is reproduced: a test that fails before the fix and passes after (the
`lutece-xss-regression-tests` skill for a rendering; a unit test of the whitelist method for a redirect), or a
rendering observed on a running site (the `lutece-e2e` skill). Otherwise write it as a **hypothesis** with the step
that would confirm it.

## 6. Propose the minimal fix

One fix per flow, at the place the contract names, without refactoring around it:

- output: the row of `rules/freemarker-escaping.md` for the context; never escape on input;
- `HtmlMarkup.of` on user HTML: `HtmlMarkup.ofSanitized` or `RichTextContentService.getMarkup`;
- redirect or message URL: a whitelist check where the URL enters (keep the site's relative and same-origin URLs,
  refuse `//`, `\`, other schemes), or a redirect to a view;
- template source: keep the template in the plugin; a template stored in the database and edited in the back office
  is a design decision: report it, do not patch it;
- mail link: `AppPathService.getTrustedBaseUrl( request )`: the virtual host URL, `lutece.base.url`, or the request
  host only when listed in `lutece.security.allowedHosts`; null means no trusted URL, and the mail is not sent. The
  base URL kept in session comes from a request too: never build a link from it;
- an action that compares a secret (the current password): check the CSRF token first, so that a forged request gets
  no answer about the secret; a wrong secret counts as a login failure;
- an anonymous form about an account (forgotten password, forgotten login): the same answer whether the account
  exists or not;
- client address (a block, a quota, a log by address): `SecurityUtil.getRealIp( request )`, never the header read
  directly; a site behind a reverse proxy declares it in `lutece.security.trustedProxies` (`lutece.properties`);
- login failures: lock the login, not the address. Failures counted by address lock every user behind the same proxy
  or NAT together; a lock by address is off by default (`access_failures_max_ip=0`) and, when set, uses a threshold
  higher than the one by login (`LuteceDefaultAdminAuthentication` of the core, `BaseAuthentication.processLogin` of
  mylutece-database);
- signing a user out: `logoutUser` then `unregisterUser`; `logoutUser` returns early when it cannot read the user
  (external authentication module), and the user cached for the request outlives `session.invalidate( )`.

Propose the fixes; apply them only when the user asks, one track at a time (XSS, SSTI, redirect, accessibility and
performance never share a commit).

## 7. Report

Per finding: title, severity and reason, status (**reproduced** with the test or page, or **hypothesis**), the flow
`FILE:LINE → … → FILE:LINE`, the fix, the rule section. Then the Semgrep findings judged false positives, each with
its reason (a check in a called method, a server-built URL).

The report goes to the user, not to a public place. A vulnerability is tracked in a private ticket when the tracker
allows it; a public ticket, a commit message or a pull request describes the defect as the behaviour it corrects
(an encoding, a missing check), never the payload nor the way to exploit it. Ask the user before writing anywhere
public.

## Not in this skill

- Finding XSS sinks in templates: `lutece-template-xss`. Migrating to auto-escaping: `lutece-update-autoescape`.
- Writing the regression test: `lutece-xss-regression-tests`. Browser checks: `lutece-e2e`.
- Lutece 8 conformity: `lutece-v8-review`. Code outside the controller-to-template path: the agent's own security
  review.
