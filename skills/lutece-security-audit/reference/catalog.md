# Catalog of Lutece flaws

One entry per family: what it looks like in the code, the search that finds it fast, how to confirm (or dismiss) it, and the typical fix. The examples come from the audit of a booking plugin (users, slots, bookings, booklets of tickets, price categories); they show the shape of the flaw, not a list to find again.

Searches are starting points: they find the candidates, reading the code decides.

## Contents

- [A. Missing authentication or authorization](#a-missing-authentication-or-authorization)
- [B. IDOR: id not checked](#b-idor-id-not-checked)
- [C. Bypassed session whitelist](#c-bypassed-session-whitelist)
- [D. Mass assignment: populate and copyProperties](#d-mass-assignment-populate-and-copyproperties)
- [E. Unescaped LIKE wildcards](#e-unescaped-like-wildcards)
- [F. Criterion dropped by an invalid value](#f-criterion-dropped-by-an-invalid-value)
- [G. Personal data leak](#g-personal-data-leak)
- [H. Journey bypassed by a direct call](#h-journey-bypassed-by-a-direct-call)
- [I. Replay and stale session state](#i-replay-and-stale-session-state)
- [J. Business value chosen by the client](#j-business-value-chosen-by-the-client)
- [K. Injection into SQL, JSON, HTML or JavaScript](#k-injection-into-sql-json-html-or-javascript)
- [L. Robustness and weak spots](#l-robustness-and-weak-spots)
- [M. Race conditions](#m-race-conditions)
- [N. Rule checked on screen, not in the action](#n-rule-checked-on-screen-not-in-the-action)
- [O. External data trusted without being checked again](#o-external-data-trusted-without-being-checked-again)
- [P. Core, login and technical pages](#p-core-login-and-technical-pages)
- [Q. Injection into a generated document (PDF)](#q-injection-into-a-generated-document-pdf)
- [R. Secret in clear or logged](#r-secret-in-clear-or-logged)

---

## A. Missing authentication or authorization

**Signature.** A view, an action, a servlet or a REST method that reads or changes user data without requiring a signed-in user.

- XPage: the method calls neither `SecurityService.getInstance( ).getRemoteUser( request )` nor the project's helper that throws `UserNotSignedException`, and relies on an instance field (`_user`) or on nothing.
- `plugin.xml` servlet: `doGet`/`doPost` without `AdminAuthenticationService.getInstance( ).getRegisteredUser( request )` nor `SecurityService.getInstance( ).getRegisteredUser( request )`.
- REST: no authentication binding on the resource class while `rest.security.activated` stays `false`, or a producer that falls back to `NoSecurityAuthenticator` (`rules/rest-resource.md`).
- Back-office JspBean: an `@Action` or a `doXxx` method that writes without `RBACService.isAuthorized( … )` (or the project's equivalent), while only the screen hides the button. A `canXxx` marker put in the model for display is not a check (`lutece-rbac`).

**Search.**
```bash
grep -n "<servlet-class>\|<url-pattern>" webapp/WEB-INF/plugins/*.xml
grep -rn "extends HttpServlet" src/java
grep -rL "getRegisteredUser\|getRemoteUser\|UserNotSignedException" src/java/**/web   # files without any check
grep -rn "rest.security.activated\|NoSecurityAuthenticator\|@NameBinding" src/java webapp/WEB-INF/conf
```
Then, method by method: look for the authentication call in the body or in what it calls.

**Confirm.** Check in the site `web.xml` which URL patterns the authentication filter covers (`/jsp/admin/*` and `/service/admin/*` in the core) and whether the portal enforces a global front-office authentication (plugin-mylutece configuration). What is not visible goes into "Depends on configuration not visible".

**Typical fix.** XPage: require the signed-in user at the top of the method. Back-office servlet: require the `AdminUser` and the right of the feature that uses it (`adminUser.checkRight( RIGHT_… )`), otherwise 403. Containment: block the URL at the reverse proxy of the public instance.

**Example.** A document servlet served `/servlet/plugins/<plugin>/document?id=N` (identity documents, proofs of address) without any check; the ids were sequential. Critical.

---

## B. IDOR: id not checked

**Signature.** An id read from the request (`request.getParameter( "id…" )`) then `XxxHome.findByPrimaryKey( id )`, and the object is displayed, changed, cancelled or downloaded **without comparing its owner to the signed-in user**.

**Search.**
```bash
grep -rn "findByPrimaryKey( .*parse\|findByPrimaryKey( n\?Id" src/java/**/web
grep -rn "getParameter( PARAMETER_ID" src/java/**/web
```

**Confirm.** Follow the loaded object: is there an `if ( object.getIdUser( ) != signedInUser.getIdUser( ) )` before its use? The check counts only if it compares with the user **read again from the session of the identity provider**, not with an instance field filled by another step nor with a parameter. Check also what the views do with the object (a template that shows the partners, the e-mails…).

**Typical fix.** Load the object again and refuse it if it does not belong to the signed-in user. Better: do not take the id from the request when the server can find it itself ("the next booking of the signed-in user").

**Examples.** `getPartners&idPartner=N` returned name, e-mail in clear and birth date of any user (High, enumerable). `getEditPartnersStep1&id=<booking>` opened someone else's booking and exposed its partners (High). Postponing a booking took `idBooking` from the request when the session was empty, and cancelled a third party's booking (Critical).

---

## C. Bypassed session whitelist

**Signature.** The screen offers a limited choice (identity duplicates, search results, allowed categories, the user's booklets); the action receives the chosen id **without checking that it belongs to what was offered**.

**Search.** Find the lists put in session or in the model (`_listXxx`, `model.put( MARK_LIST_… )`), then the action that receives the matching id: does it compare it to that list?

**Confirm.** Write the direct call with an id outside the list and follow the code. A good counter-example to quote as sound: an action that checks `_booklets.contains( idBooklet )`.

**Typical fix.** Keep the offered ids in session (search results, duplicates) and refuse any id outside that set.

**Examples.** Sign-up: `action=chooseUser&id_user_dup=N` linked the caller's account to the record of any user N (account takeover, Critical). Adding any id as a favourite, then reading its data through the booking screen.

---

## D. Mass assignment: populate and copyProperties

**Signature.** `populate( dto, request )`, `BeanUtil.populate`, `BeanUtils.copyProperties( source, dto )` followed by an `update`/`create` in the database. Every parameter whose name matches a property is bound: `idUser`, `guid`, `blockedUntil`, `absenceCredit`, `idPriceType`, `amount`…

**Search.**
```bash
grep -rn "populate( \|copyProperties(" src/java/**/web
```

**Confirm.** List the bean properties and compare them to the fields really present in the form (`grep -o "name=['\"][a-zA-Z_]*" template.html`). Any sensitive property that can be bound but is absent from the form is a flaw if the object is then persisted. Check what the DAO `update` really writes (often every column).

**Typical fix.** Bind explicitly the whitelist of input fields (`setXxx( request.getParameter( … ) )`, only when the parameter is present), and never persist an object built from the request without loading its sensitive fields again from the database.

**Example.** Sign-up ran `populate( userDto, request )` then `UserHome.update`: `idUser` and `guid` set by the attacker overwrote another user's record, and `blockedUntil` / `absenceCredit` lifted their own sanctions.

---

## E. Unescaped LIKE wildcards

**Signature.** A user input concatenated into, or bound as a parameter of, a `LIKE`/`ILIKE` **without escaping `%`, `_` and `\`**. It is especially severe when the search is meant to be "exact" (`ILIKE ?` without `%` around): the author believes in an equality, but `name=%` matches everything.

**Search.**
```bash
grep -rn "LIKE" src/java --include=*DAO.java
grep -rn "'%' +\|\"%\" +" src/java --include=*DAO.java
```

**Confirm.** Go back to the entry point that feeds the filter: does the value come from the user? What does the response return? A `LIKE` on the name of a public facility is harmless (note it as sound); on people, it is an enumeration.

**Typical fix.** Escape (`\` → `\\`, `%` → `\%`, `_` → `\_`, with `ESCAPE '\'` where the database needs it) or switch to an equality (`UPPER(TRIM(col)) = UPPER(?)`) when the search is exact.

**Example.** `lastName=%25&firstName=Alain` returned every "Alain" of the database with e-mail and birth date (leak reported by a user).

---

## F. Criterion dropped by an invalid value

**Signature.** The server checks only that a field is not empty (`isBlank`), then converts it (`parseDate`, a lenient `parseInt`); the conversion returns `null`/`0` without error, and the DAO **does not add the criterion** when the value is null (`if ( filter.getBirthDate( ) != null )`). A value such as `.` passes the check and makes the filter disappear.

**Search.**
```bash
grep -rn "parseDate(\|parseInt( .*, 0 )\|toInt( .*, -1 )" src/java/**/web
grep -rn "!= null )" src/java --include=*DAO.java     # conditional criteria
```

**Confirm.** Check that the conversion utility swallows the exception, and that the DAO skips the criterion on `null`.

**Typical fix.** Refuse explicitly a value that does not convert, with a dedicated message ("invalid date", distinct from "mandatory field"), before building the filter.

**Example.** `birthDate=.` passed the "not empty" check, `parseDate` returned `null`, the birth date criterion vanished: combined with E, the search returned the whole database.

---

## G. Personal data leak

**Signature.** Data of **third parties** (e-mail in clear, birth date and place, address, phone, emergency contact, identity provider id) sent to the browser while the screen shows only part of it, or written to the logs.

**Where to look.**
- JSON built by hand: `append( "\"mail\"`, `toJson` helpers.
- Hidden fields of templates: `type="hidden" value='${…mail…}'`, `${…birthDate…}`.
- i18n messages fed with a third party's name.
- Logs: `AppLogService.(info|error|debug)( … getUserInfos|getMail|getBirthDate|getPhone …)`, a loop over `user.getUserInfos( )`.

**Search.**
```bash
grep -rn "\\\\\"mail\\\\\"\|\\\\\"birthDate\\\\\"" src/java
grep -rn "type=.hidden.*\(mail\|birth\|phone\)" webapp/WEB-INF/templates
grep -rn "AppLogService\.\(info\|error\|debug\).*\(getUserInfo\|getMail\|getBirth\|getPhone\|getGuid\)" src/java
grep -rn "getUserInfos( )" src/java
```

**Confirm.** Compare what is sent with what the screen really shows (read the JavaScript that consumes the response). Data the user just typed as a criterion is no leak; data they did not know is. A log at ERROR level is kept in production.

**Typical fix.** Minimal response (id, name, masked e-mail, status flags); never return the e-mail in clear of a verified account; remove the logs of personal data.

---

## H. Journey bypassed by a direct call

**Signature.** A final step (automatic validation, booking confirmation, payment, grant of a right) in practice conditioned by a previous step (external check, captcha, proof document), but which **does not check itself** that this step succeeded. The only link is a redirect from the previous step to the final action.

**Search.**
```bash
grep -rn "PARAMETER_ACTION, ACTION_\|redirect.*( request, params )" src/java/**/web   # redirects to an action
grep -rn "isAutomatic\|validate.*( .*true\|needPayment.*false" src/java/**/web
```
Then, for every final action: what guarantees on the server side that the previous step happened, **for this user, in this case**?

**Confirm.** Write the attack sequence: step 1 with chosen parameters (a category that skips the check), then a direct call of the final action. Spot also the **redirects computed then ignored** (`redirectXxx( request, null );` without `return`), which let through a user meant to be sent away.

**Typical fix.** A server-side marker set only by the success of the justifying step (for instance the id of the checked user), read and **consumed** (reset) by the final action, plus the check of the business conditions again (category, right to apply, quota). Return the redirects.

**Example.** Pricing: step 1 accepted any category and checked the employment agency only for the "job seeker" category; the "job seeker step 2" action, called directly, created and automatically validated the request without proof: free price obtained without any check (Critical).

---

## I. Replay and stale session state

**Signature.** An action acts on an object kept in a session field (`_nextBooking`) **without reading it again from the database** nor checking its state, and **does not reset it to `null`** after use. Replaying the URL repeats the effect: booklet credited again, double cancellation, double payment.

**Search.**
```bash
grep -rn "protected .* _[a-z]\+Next\|private .* _[a-z]\+;" src/java/**/web
grep -rn "cancel\|credit\|setRemainingTickets\|+ 1 )" src/java/**/web
```

**Confirm.** Follow the action: does it check the state (already cancelled?), the business delay (24 h…), and the success of the workflow transition before crediting? Is the field emptied?

**Typical fix.** Load the object again, check owner and state, apply the effect once (condition on the state), empty the session field.

---

## J. Business value chosen by the client

**Signature.** The client sends the element that decides the price or the right: `idService`, `idPrice`, `amount`, `quantity`, `isFree`, and the server uses it without comparing it to what it would have computed itself for this slot and this user.

**Search.**
```bash
grep -rn "getParameter( .*\(SERVICE\|PRICE\|AMOUNT\|QUANTITY\|TARIF\|MONTANT\)" src/java/**/web
```

**Confirm.** Find where the server computes the expected value (often when the step is displayed) and check that the action compares it again.

**Typical fix.** Keep the computed value in session at display time and refuse any other value, or compute it again in the action.

---

## K. Injection into SQL, JSON, HTML or JavaScript

**Signature.** An SQL query built by concatenating a received value (`"… WHERE code = '" + code + "'"`, `"ORDER BY " + sort`) instead of a bound parameter. JSON built by concatenation (`"\"name\" : \"" + name + "\""`) without escaping, i18n messages with input data, templates that print values unescaped into attributes, into HTML or into JavaScript.

**Search.**
```bash
grep -rnE "'\" *\) *\.append\(|'\" *\+|ORDER BY \" *\+" src/java --include=*DAO.java   # "…'" + value, append( "…'" ).append( value )
grep -rn "StringBuilder( \"\[\" )\|append( \"{ \\\\\"" src/java
grep -rn "?no_esc\|noautoesc\|HtmlMarkup.of(" webapp/WEB-INF/templates src/java
grep -rn "value='\${" webapp/WEB-INF/templates
```

**Confirm.** SQL: follow the concatenated value back to the entry point; a value taken from an enumeration or a closed server-side list is no injection (note it as sound). HTML/JavaScript: can a value a user controls (the name or e-mail of a partner they create) hold `"`, `'`, `<` and reach this point? On lutece-core 8.1 auto-escaping is always on (`rules/freemarker-escaping.md`); below, read `service.freemarker.templateAutoEscape` in the site configuration: when it is off, `${x}` prints `x` as it is. When it is on, `?no_esc`, `<#noautoesc>` and `HtmlMarkup.of( … )` cancel it, and a value inside `<script>` needs `?js_string` (`rules/template-front-office.md`, `rules/template-back-office.md`). Read the site's macros too.

**Typical fix.** SQL: bound parameter (`daoUtil.setString`, `setObject( …, Types.OTHER )` for a PostgreSQL enumerated type), whitelist for a sort column name. Build JSON with Jackson (`ObjectMapper`), escape in the templates, validate the format of the fields on input.

---

## L. Robustness and weak spots

List as "Low", without lingering:

- **NPE out of the journey**: an instance field `null` dereferenced when the action is called before the view (`_user.getIdUser( )`) → error 500.
- **Redirect computed then ignored**: `redirectXxx( request, … );` without `return`.
- **CSRF**: the core token filters validate only the `@Action` methods of a controller declared with `securityTokenEnabled = true`, and never a `GET` request (`SecurityTokenHandler.shouldNotFilter`). List the state-changing actions of controllers without `securityTokenEnabled`, those with `securityTokenDisabled = true`, and those that run on a `GET` (contacts changed, journey abandoned, partner added by a plain link from another site; a session cookie without `SameSite` allows it). Look first for a project-specific mechanism (filter, token in a site macro) before concluding. Fix: `rules/web-bean.md`, and a `POST` check in the action; see also M for a token that is not consumed.
- **Temporary file** named after external data, without unique prefix nor path check (collision, path traversal).
- **Unbounded loop** or recursive call to an external service the user can trigger.
- **Parameter concatenated into an outgoing URL** without encoding (`URLEncoder`).
- **Open redirect**: a return URL parameter followed without a domain check (`SecurityUtil.isInternalRedirectUrlSafe`); see P for the login modules.

---

## M. Race conditions

**Signature.** An action reads a datum (payment status, cancellation date, balance, "already processed?"), decides, then writes, **without lock nor conditional write**. Two simultaneous requests read the same state and both pass. Typical cases:
- **Payment confirmation processed by several paths**: browser return (`view=confirmation&idop=…`), provider notification (`/servlet/plugins/<payment>/return?idop=…`), catch-up daemon. Each one credits, creates a booklet, switches the order to "paid" or triggers a workflow action. In production, the notification and the browser return arrive at the same time by themselves: the duplicate happens without cheating.
- **Cancellation, refund, ticket consumption**: `if ( booking.getCancellationDate( ) == null ) { cancel; refund; }` read then written in two SQL queries.
- **"One at a time" rule** (one upcoming booking, one pending order) checked by a `count` then an `insert`.
- **CSRF token not consumed** or issued at every display: it does not prevent sending the same action N times in parallel.

**Search.**
```bash
grep -rli "idop\|notif\|callback" src/java webapp/WEB-INF/plugins | grep -i "pay\|tipi\|payment"
grep -rn "FOR UPDATE\|synchronized\|ReentrantLock\|TransactionManager\|@Transactional" src/java
grep -rn "getCancellationDate( ) == null\|isPaid( )\|getStatus( ) ==" src/java
```
List every path that ends in the same effect (same service method, same workflow transition) and check what prevents two executions.

**Confirm.** Is the state read **inside** a transaction with a lock (`SELECT … FOR UPDATE`), or is the write conditional (`UPDATE … SET state = 'PAID' WHERE id = ? AND state <> 'PAID'`, effect applied only if a row changed)? A unique constraint in the database ("one operation = one credit") is enough too. A `synchronized` protects one JVM only: note it if the application runs on several nodes (`lutece-scalability-v8`). A workflow transition protects nothing by itself: read the workflow service the project calls, and check that something verifies the resource is still in its initial state, under a lock, before the action runs.

**Typical fix.** Conditional write or a lock per business key (`idop`, booking id), and a unique constraint in the database. In addition, a daily database check ("one operation = one credit") detects the defect in production until the fix ships.

**Examples.** Payment: fifteen simultaneous confirmations of the same `idop` created fifteen booklets for one payment; in production, 3 % of the payments created a duplicate without any cheating (Critical). Cancellation: twelve simultaneous cancellations of the same booking credited back five tickets instead of one (High).

---

## N. Rule checked on screen, not in the action

**Signature.** A business limit (hours quota, number of absences, "one upcoming booking", greyed choice, hidden button) is applied **at display only**: disabled box, missing option, message. The saving action does not check it again, or checks it on one path only (creation, but not modification, postponement or later addition).

**Search.**
```bash
grep -rn "disabled\|quota\|exceed\|limit\|isBlocked\|canBook" webapp/WEB-INF/templates src/java
```
For every rule found at display, look for its check in **every** action that writes the object: creation, modification, postponement, partner addition, step change.

**Confirm.** Write the direct call of the saving action with a value the screen does not offer. Check also that an intermediate state ("being modified") does not take the object out of what the rule counts.

**Typical fix.** Put the rule in the service and call it from every saving action; count the objects being modified too; decide the path (creation or postponement) from the database, not from the displayed view.

**Variant, bulk creation without limit.** An action creates at every call a "pending" object that holds a shared resource (slot, stock, number) for N minutes, with no limit per user: a script holds everything. Fix: one pending object per user.

**Examples.** A partner over quota, greyed on screen but accepted by the action (Medium); a postponement accepted for a user blocked for absences (Medium); eight slots held for 20 minutes by one user through the postponement journey (Medium).

---

## O. External data trusted without being checked again

**Signature.** The site relies on an identity, an e-mail, a status or a right coming from an external service (identity provider, identity registry, identity verification service, employment or benefits agency…):
- **checked at one time, used at another** (TOCTOU): the identity sent to the check is not kept; on return, the site reads the current identity again and certifies what it finds, which the user may have changed in between;
- **not validated**: an e-mail or an identity of "declarative" level links the user to an existing record (same name + birth date + e-mail ⇒ same person);
- **read but not checked**: start and end dates, category, certification level present in the response but never compared (a closed registration accepted);
- **favourable default** when the datum is missing: no current price category ⇒ free price, no status ⇒ right granted.

**Search.**
```bash
grep -rn "findBy.*Mail\|findByName\|link\|attach" src/java
grep -rn "getCertification\|getLevel\|isVerified\|getEndDate\|getCategory" src/java
grep -rn "FREE\|GRATUIT\|== null ) ? 0" src/java
```

**Confirm.** For every call to the external service: what is sent, what is kept, what is read again at decision time? Read the level field (certified / declarative, e-mail validated) and check that it is tested. For a dated status, check the comparison with today's date. The stable subject id of the identity provider is reliable; the e-mail and civil identity that come with it are only when certified.

**Typical fix.** Keep the identity submitted to the check and refuse if it changed; a "compliant" result usable once; automatic linking reserved to a certified identity and a validated e-mail, otherwise processed by an agent; check dates and category; full price (or refusal) when the right is missing.

**Examples.** Identity changed at the identity provider during the identity verification, then certified under the name of another user whose record and booklets are taken over (High). A user's record linked to a new account that copied their name, birth date and unvalidated e-mail (High). A free "job seeker" price granted for a registration closed a year ago (High). A postponement to a more expensive court confirmed without payment when the user has no price category any more (Low).

---

## P. Core, login and technical pages

**Signature.** The flaw is not in the plugin but in what the site ships. Read in the site `pom.xml` the resolved versions of `lutece-core`, `plugin-mylutece`, `module-mylutece-oauth2`, `plugin-oauth2` and the filters, and their overrides, then check:

| Point | What to check |
|---|---|
| Open redirect at login | A return URL (`bck_prompt_url`, `redirect_uri`, `next`) followed after login. In the references, `AuthDataClient` of `module-mylutece-oauth2` checks it with `SecurityUtil.isInternalRedirectUrlSafe`: check that the resolved version does, and that no override or site filter redirects without it. |
| Session fixation | Same session id before and after login. The references renew nothing at login (`changeSessionId` appears in no main code of the core nor of the oauth2 modules; the session is only invalidated at logout): look for `request.changeSessionId( )` in the site or a filter on the login return. |
| XSS filters | `safeRequestFilterSite` and `safeRequestFilterAdmin` mapped in the core `web.xml`: check that the site `web.xml` keeps them and does not set `activateXssFilter` to `false`. |
| Technical pages | Every JSP of the assembled WAR under `jsp/site/` (core, plugins, site) answers an anonymous visitor: check that each one requires what it should. |
| Session cookie | `SameSite` and `Secure` in `<cookie-config>` of the site `web.xml` or the server configuration. |

**Search.**
```bash
grep -n -A2 "lutece-core\|mylutece-oauth2\|plugin-mylutece\|plugin-oauth2" ../site-*/pom.xml
grep -rn "activateXssFilter\|safeRequestFilter" ../site-*/webapp/WEB-INF ../site-*/src/conf
grep -rn "changeSessionId" src/java ../site-*/src
grep -rn "sendRedirect( .*getParameter\|isInternalRedirectUrlSafe" src/java ../site-*/src
grep -rn "SameSite\|<cookie-config>" ../site-*/webapp/WEB-INF/web.xml
```

**Confirm.** The version really declared (a range `[x.y.z]` pins it) and the absence of override. A block at the front server is not visible in the repository: file it under "Depends on configuration not visible".

**Typical fix.** Upgrade; in the meantime, block the exposed pages at the front server; `request.changeSessionId( )` on the login return; `SameSite=Lax` on the session cookie.

---

## Q. Injection into a generated document (PDF)

**Signature.** An invoice, a certificate or an attestation is produced from a FreeMarker HTML template converted to PDF (openhtmltopdf, flying-saucer, plugin `htmltopdf`). The user's values (name, billing address, reference) are inserted **unescaped**, and the engine **loads the external resources** it meets (`<img src="http://…">`, `<link>`, `@import`): the user writes arbitrary text into an official document and makes the server send requests to the address of their choice (SSRF).

**Search.**
```bash
grep -rln "PdfRendererBuilder\|ITextRenderer\|HtmlToPdf\|htmltopdf" src/java
grep -rln "invoice\|certificate\|attestation\|facture" webapp/WEB-INF/templates
grep -rn "useUriResolver\|useHttpStreamImplementation\|withUri\|setBaseUri" src/java
```
In every template found, list the `${…}` that print unescaped (see K for when auto-escaping applies).

**Confirm.** Follow every value printed unescaped back to its input: can the user put `<` there (input check, filter of the external registry)? Check whether a restrictive URI resolver is installed on the engine.

**Typical fix.** Escape every value of the template; a URI resolver that refuses everything that is not a local resource; format check on input.

---

## R. Secret in clear or logged

**Signature.**
- A password, an API key, a token or a private key whose value is written in a file tracked by git: `.properties` of the plugin and of the site profiles (`src/conf/<env>/…`), `microprofile-config.properties`, `db.properties`, `server.xml`, `server.env`, SQL script, test class, JSON fixture; or written as a **default value in the code** (`AppPropertiesService.getProperty( "…secret", "abc123" )`, `@ConfigProperty( name = "…secret", defaultValue = "abc123" )`). Aggravating: the same value in test and production.
- A **request header or body logged** when a call to an external service fails: `Authorization`, `apiKey`, OAuth token, a response carrying a secret.

**Search.**
```bash
git ls-files | grep -iE '(\.properties|\.xml|\.env|\.ya?ml|\.json|\.sql)$'
grep -rniE '(password|passwd|pwd|secret|token|apikey|api_key|client_secret|private_key|credential)[^=]*=' --include=*.properties --include=*.env .
grep -rniE 'name="[^"]*(password|secret|token|key|credential)[^"]*"[^>]*value="[^"$]' --include=*.xml .
# value in a child element: <property name="apiCredentials"><value>…</value></property>
grep -rniE -A2 '<property name="[^"]*(password|secret|token|key|credential)[^"]*" *>' --include=*.xml . | grep -iE '<value>[^<$]'
# default value in the code
grep -rniE 'getProperty\( *"[^"]*(secret|password|pwd|token|apikey)[^"]*" *, *"[^"]|defaultValue *= *"[^"]+"' src/java
# logged headers
grep -rnE 'AppLogService.*(getHeader|Authorization|headers)' src/java
```
Show a result with **every** value masked (`sed -E 's/value="[^"]*"/value="***"/g; s/>[^<]+</>***</g; s/=.*/=***/'`). To qualify a value without seeing it, print only its length and its nature (empty, `${…}` variable) with a small `perl` script that prints `length`. To compare test and production, compare a hash (`md5sum`), never the values.

**Confirm.** A real value, not an example (`changeme`, `xxx`), not a variable (`${…}`) nor a value only a test accepts. Check that it is shipped or that it opens a real system (database, API gateway, service account); a local workstation value (`localhost`) is still a leak if the same secret is used elsewhere. `git log -p -S '<property key>'` shows since when it is committed, without copying the value. A secret vault injected at deployment is not visible: file it under "Depends on configuration not visible". For a log, check the level (an ERROR is kept in production).

**Typical fix.** Take the value out of the tracked configuration (environment variable, secret vault, untracked deployment override), one secret per environment, and **rotate** the secret: the value stays in the git history. Never log an authentication header.

**Report.** File, line or property key, and number of values; never the value, neither in the report, nor in the answer, nor in a subagent prompt.
