# Keeping a migrated branch on top of develop

A migrated branch lives until it is merged, and develop keeps moving: new templates, new tests, fixes on the same
lines. When the user asks to bring develop in, a rebase keeps develop's commits first and the migration after, so each
migration commit still reads as one intent applied to the current code. Read this file before such a rebase; the user
decides when it runs and whether the result is pushed.

## Before

- One writer per worktree for the whole rebase: tell the other agents and wait for them.
- Fetch, then tag every head (`pre-rebase-<date>/<branch>`): the tag is the way back.
- Name the base `refs/remotes/origin/develop`, never `origin/develop`: a local branch called `origin/develop`, left by
  an old checkout, takes precedence and the rebase lands on a stale base without any warning.
- Several branches of the same work (a plugin and its modules, branches stacked on one another): rebase the base first
  and the stacked ones with `git rebase --onto <new base head> <old fork point>`, so their commits are not copied twice.

## A conflict: develop's code, then the commit's intent

The rule that keeps both: take develop's side of the conflict and apply the intent of the commit being replayed to it.
The other side shows what the commit did to the old code, which develop may have rewritten, moved or deleted.

| Commit being replayed | Resolution |
|---|---|
| Mechanical rewrite (`params` codemod, `has_content`, `attrs` to `params`) | develop's side, then the same tool on the file: `params_codemod.py --apply`, or the same rewrite limited to the `<#if>` / `<#elseif>` tags it targets |
| `?html` removed, scripts escaped, entities in macro arguments | develop's side, then `${x}`, `?js_string?no_esc` in `<script>`, `&` instead of `&amp;` in quoted arguments |
| HTML marked in Java (`HtmlMarkup.of`) | develop's line wrapped the same way; a call develop added in the same file gets it too |
| A file develop deleted or moved | delete it with develop, or carry the change to the new path |
| Minified JS or CSS | develop's file, then the commit's change applied to it again; never merge minified text |
| A fix develop already carries under another hash | let the rebase drop the empty commit |
| A fix develop wrote differently (partial, other id or name) | develop's behaviour, completed with what the commit adds and develop lacks |

Then check the whole file, not only the conflict: develop's new lines outside the conflict block are not migrated yet.

## What develop adds and the migration does not cover

After the rebase, every template, test and Java class that develop added or changed is still written for the former
escaping. Look for it on the whole artifact:

- templates that no longer parse with the HTML output format (`tools/check-template-parse.sh`, TM09): `?html` and its
  siblings;
- `?js_string` without `?no_esc`, a `params` string, an `attrs=` call, an inline `on*=` handler, a `javascript:` URL
  (`params_codemod.py --check-guards`, TD63, the guard test);
- a block capture compared or transformed as a string (`x == 'a'`, `x?trim`, `x + '…'`): it fails only when rendered;
- a fix that escapes by hand on develop (`<#outputformat 'HTML'>${x}</#outputformat>`, `?html`): once migrated it is
  a plain `${x}`, and the guard test refuses the directive;
- new Java values that put HTML in a model: `HtmlMarkup.of` where the model is built;
- new tests that render templates with a bare `Configuration`: they need the HTML output format, the auto-escaping
  policy and the shared variables of the core (`rules/testing.md`, render test).

Fix them in a follow-up commit of the ticket of the migration, after the replayed commits: the history then shows
develop's change, the migration, and its extension to what develop added.

## SQL

- A Liquibase changeset develop already shipped is never extended: sites that ran it would never run the new
  statements. Give the migration's statements a changeset of their own.
- Ids are unique in a changelog. A collision with a develop id after the rebase: renumber the migration's changeset
  after develop's last id, and check the whole file for duplicates (`grep -o 'changeset [^ ]*' | sort | uniq -d`).
- A statement of develop that inserts into a table must come after the changeset that creates the table.

## Commits

- Resolve the markers, then check every replayed commit, not only the head:
  `for c in $(git rev-list refs/remotes/origin/develop..HEAD); do git grep -l '^<<<<<<< ' $c -- .; done`. A resolver that
  splits on `\n` misses the markers of a CRLF file.
- A message the rebase made untrue (the commit now holds less, or another id): reword it through an `edit` stop,
  keeping its ticket. A repository hook may refuse `fixup!` messages; an `edit` stop and `--amend` keep the message.
- Merge commits of the branch disappear: their content is replayed as plain commits.

## After

- Full suites of every repository the rebase changed, core first, then the consumers in dependency order. Install in
  the local repository only right before assembling a site.
- Note the new hashes on the tickets that cite the old ones.
- A branch already pushed needs `git push --force-with-lease=<branch>:<expected remote head>`; the user decides.
