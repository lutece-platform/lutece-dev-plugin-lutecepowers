# Bench — the macro tests of lutece-e2e a change can break (`lpe2e macro`)

The bench proves that the artefact starts, renders and answers its own scenarios. The
[lutece-e2e](https://github.com/lutece-platform/lutece-e2e) repository holds the business tests of the platform
(Java, Playwright, bricks `*MacroTest` composed into suites): a change green on the bench can be red there. `lpe2e
macro` finds the tests of that repository the change can break and plays them on the bench, before the pull request.

```bash
KEEP=1 lpe2e          # or lpe2e up: the bench of the current sources, kept running
lpe2e macro           # artifacts/macro/summary.md
```

## What it plays

1. **The change**: the diff of the project against its base (`E2E_MACRO_BASE`, else the merge-base with the upstream
   develop branch), uncommitted changes included. Tests, documentation and dotfiles are ignored.
2. **The screens it reaches** (`tools/macro-impact.py`): a changed method annotated `@View`/`@Action` gives its view or
   action; any other method goes up to the methods calling it, then to the classes using it (by name, through a field,
   an interface or a parent of the project, or by building it with `new`), until a controller is reached; a template,
   an i18n key or a static file goes to the classes and templates citing it; an action also gives the view whose form
   posts it. A change no screen can be traced to (pom, plugin.xml, SQL, a class nothing reaches) gives every screen of
   the plugin: a wide run, never a silent zero.
3. **The tests through those screens**: the coverage index of lutece-e2e (`lutece-e2e-tests/scripts/coverage-index.py`)
   lists, for each runnable test, the screens its bricks open. A screen of the change no test goes through is listed
   as a coverage gap, never as a proof.
4. **The run**: the selected tests, with Maven, against the bench (`-Dlutece.base.url`). A pending hot batch of
   `lpe2e watch` is packaged first, and the bench is rebuilt when the sources changed since it was laid out.
5. **The sort**, only when a test is red: the base is checked out in a git worktree, packaged, laid over the bench site
   in place of the artefact, the JVM restarted, the red tests played again; the current build is then put back.

Both passes start from the same state: the bench seed is replayed before the first one (a failed seed stops the run:
on an admin account left with a forced password change, the tests of lutece-e2e rotate its password), and the admin
account is put back as it was, its failed logins forgotten, before each pass. Without that, three failed logins of the
first pass lock the account for ten minutes and every test of the base reads red.

| Verdict | Meaning | What to do |
|---|---|---|
| red with the change only | green on the base, red on the change: the change broke it (exit 13) | ask the user: the behaviour changed on purpose (update the test in lutece-e2e, a pull request tied to the artefact's) or it regressed (fix the artefact) |
| red on the base too | already broken before the change | not this change; report it, do not fix it here |
| skipped | the test assumed something the bench did not offer: it proved nothing | read its message in the Maven log |
| green | | |

**Never update a test of lutece-e2e to accept what the change does without the user's decision**: a test rewritten to
expect a regression hides it for every later change. A test updated on purpose is prepared in a worktree of
lutece-e2e, played green on the bench, and handed to the user with the artefact's change; the user commits both.

## Configuration

| Variable | Default |
|---|---|
| `E2E_MACRO_REPO` | `~/.lutecepowers-e2e/macro/lutece-e2e`, cloned from `E2E_MACRO_URL` (the upstream repository) and kept on its default branch at each run; a given clone is used as it is |
| `E2E_MACRO_BASE` | the merge-base of HEAD with `upstream/develop`, `origin/develop`, `develop`, then the main branches |
| `MVN` | `mvn`: the clone resolves its parent and Playwright through Maven, the browsers it needs at the first run |

## Limits

- The analysis is lexical on both sides. A screen reached only through a url built at run time, a class called only by
  reflection or by the core, or a test that submits a form by its label is traced by the conventions written in the two
  tools; what escapes them falls back to the whole plugin or shows as a coverage gap.
- The base and the change run on the same database: a change whose Liquibase scripts alter the schema can make the base
  fail where it would pass on its own schema. Read the message of a red on the base before calling it pre-existing.
- The tests of lutece-e2e run one after the other: a wide selection takes long. `--json` of `tools/macro-impact.py`
  shows the selection before playing it.
