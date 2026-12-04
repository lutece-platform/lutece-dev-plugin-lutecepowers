---
name: lutece-freemarker-performance
description: "Use when a Lutece FreeMarker template or macro library renders slowly or repeats work (repeated lookups, nested includes, macro re-computation) and must be optimized without changing its output. Counts template lookups, includes and processes with the offline render bench, fixes one anti-pattern at a time, proves the output identical and the gain out of the noise, and logs every measure. Triggers on 'FreeMarker performance', 'performance FreeMarker', 'slow template', 'template lent', 'rendu lent', 'render bench', 'banc de rendu', 'too many includes', 'get_optional_template', 'getTemplate per item'."
metadata:
  summary: "Optimize FreeMarker rendering, output unchanged."
---

# Optimizing FreeMarker rendering, output unchanged

A Lutece page is many FreeMarker processes: every `AppTemplateService.getTemplate` call is one `Template.process`,
and every process first runs all the auto-includes (the macro files of `core.xml`, of each plugin's
`<freemarker-macro-files>`, and of the active commons). That prologue costs hundreds of template-cache consultations
per process; the template itself is often the small part. Optimizing means fewer processes, fewer lookups, less work
repeated per item, with the same HTML out. Measure first, change one thing, prove both.

## 1. Count before timing

The offline render bench builds the Configuration library-freemarker builds (auto-escaping, auto-includes,
`setLocalizedLookup( false )`, update delay 5 s) and counts exactly. Counters have no noise: they say what a change
removes before any timing.

```bash
R=${LUTECEPOWERS_ROOT}/tools/render-bench.sh CORE=$HOME/.lutece-references/lutece-core
mkdir -p perf
bash $R counts --from "$CORE" --from "$PWD" \
     --plugin-includes commons_site.html,skin/themes/global_theme_commons.ftl,<plugin macro file> \
     --csv perf/resultats.csv --lot <ticket> --dump target/bench-dump prologue my-screen.json
```

- A workload (`tools/bench/workloads/*.json`, or your own file) lists the processes of one screen: `template`,
  `model` (the controller's keys and types, read from the JspBean or XPage), `repeat` (one process per list item when
  the Java renders per item). `prologue` is an empty template: the fixed cost of one process.
- Read the `COUNTS … phase=warm` line: `process`, `getTemplate` (cache consultations), `include`, `autoInclude`,
  `optional` / `optionalMissing` (`.get_optional_template`), `negative` (cached misses), `dskey`, `i18n`, `chars`,
  `sha256` (of the whole output). `loaderFind` and `lastModified` are 0 when warm; the `phase=stale` line shows the
  loader work each time the update delay expires.
- On a running site, the per-screen view (server timings, SQL digests, `E2E_JFR=1` hot methods) is the `lutece-e2e`
  skill. A hot frame under `AppTemplateService.getTemplate` called from a loop is the usual find.

## 2. Find the anti-pattern

`reference/anti-patterns.md` gives, per pattern, where Lutece has it, the counter that shows it, the fix and its
output trap. The patterns:

| Pattern | Counter that grows |
|---|---|
| a small template rendered once per list item from Java (`LinksInclude` one per CSS/JS file, forms one per entry) | `process`, and the whole prologue each time |
| `.get_optional_template( x )` then `#include y` on a miss | `optional`, `optionalMissing`, `include` per call |
| `#include` inside `#list` or inside a macro called per item | `include`, `getTemplate` per item |
| a macro recomputing the same value at every call (`dskey`, `#i18n`, a sort, a filter, a built string) | `dskey`, `i18n`, time per call |
| `?eval` on a built expression (`("item." + name)?eval`) | time: a new parser per evaluation |
| a big model copied into each per-item process | allocation (`alloc_B_op` of a `run`) |

Settings are not plugin fixes: `templateUpdateDelay` (`service.freemarker.templateUpdateDelay`), localized lookup
(already off), the object wrapper and `incompatible_improvements` belong to the core or library-freemarker and change
behaviour for every plugin. Report them with the `stale` counters; do not change them from a plugin.

## 3. Fix one pattern, keep the output

One anti-pattern per change, one change per commit. Prefer, in order: fewer processes (one template with `#list`
instead of one process per item), then fewer lookups (`#import` or `#include` once outside the loop, `<@opt.include />`
instead of a second `#include`), then less recomputation (`#local` or a model value computed once in Java).

The output must not move:

- Whitespace: a macro call and an `#include` do not emit the same newlines; `<#t>`, `<#rt>`, `<#lt>` and
  `<#compress>` keep them as they were.
- Scope: an included file sees the loop variables; a macro does not. Pass them as parameters, never through `#global`.
- Escaping: a value moved from a template to Java is a `String` (escaped) or a `HtmlMarkup`; it follows
  `rules/freemarker-escaping.md`. Never move HTML building to Java only to save a process.

## 4. Prove it

1. **Identical output.** Snapshots of the touched templates (`tools/snapshots/render-snapshots.sh <artefact>
   <snapshots>`): references written with `--update` on the base commit, then the changed tree compared with no new
   line in `accepted-diffs.txt`. The snapshot comparison collapses white space and sorts attributes, so also compare
   the bench `sha256` of the warm phase, before and after: equal means byte for byte. When it differs, diff the
   `--dump` files and fix the change; an accepted difference is a behaviour change, not an optimization.
2. **Counters down.** `counts` with two variants: the targeted counter falls, the others stay. A counter that does not
   move means the change missed its target: stop there.
3. **Time down, offline.** Timed forks, interleaved A/B/A/B, pinned, through the machine's heavy-job lock when one
   exists:

   ```bash
   bash $R run --variant "before:from=$CORE+$PWD@HEAD" --variant "after:from=$CORE+$PWD" \
        --fork 3 --warmup 5 --iterations 10 --taskset 6,7 --csv perf/resultats.csv --lot <ticket> my-screen.json
   ```

   Keep the change when the `COMPARE` line shows `after/before` at or below 0.90 **and** `(fork intervals disjoint)`.
   `(fork intervals overlap: no conclusion)` is no gain: say so, do not round it up.
4. **Confirm on a server.** Only a change kept offline: CPU time per request on a warm site (sequential requests to
   the screen), then a load test if the gain must be shown under concurrency. Load-test noise is tens of percent: it
   confirms an offline gain, it never establishes one.

## 5. Log every measure

`--csv perf/resultats.csv` appends one line per measure (the header is written once): date, lot, scenario, commits of
the core, library-freemarker and plugins, JDK, mode (`counts` or `avgt`), score and error in µs/op, allocation,
lookups and includes per process, and a note with the counters and settings. Add one line by hand for a server
confirmation (`mode` = `server`, the URL in `scenario`). A result without its line did not happen. The report of
the change quotes the counts before and after, the `COMPARE` line and the snapshot result.

## Not in this skill

- Escaping and `?no_esc`: `lutece-template-xss`, `lutece-update-autoescape`.
- Converting HTML to the core macros: `lutece-update-template-bo`, `lutece-update-template-fo`.
- Reviewing a change: `lutece-v8-review`. Readability cleanups that are not measured: not here either.
- SQL, cache and Java bottlenecks: `lutece-e2e` (volume and JFR), `lutece-cache`.
