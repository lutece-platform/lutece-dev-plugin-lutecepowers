# FreeMarker rendering anti-patterns in Lutece

Each row: where Lutece has it, the render-bench counter that shows it, the fix, and the trap that changes the output.
Counters are those of `render-bench.sh counts` (warm phase unless stated).

## 1. Patterns

| Pattern | Seen in | Measure | Fix | Output trap |
|---|---|---|---|---|
| One small template rendered per list item from Java | `LinksInclude.appendJavascriptFile` / `appendStyleSheet` (`skin/site/plugin_javascript_link.html`, `plugin_css_link.html`, one per file); forms `EntryTypeDefaultDisplayService` (one per entry) | `process` per operation × the `prologue` workload: each process pays every auto-include | one template that receives the list and iterates with `#list`; or a cache of the rendered result when its key is bounded | separators and newlines between items; the escaping of the item value (a `String` stays escaped) |
| `.get_optional_template( x )` then `#include y` on a miss | `cMacro` and `cTpl` in `skin/themes/global_theme_commons.ftl` (theme override, else default) | `optional`, `optionalMissing`, `include` per macro call | when the override exists, `<@opt.include />` (no second lookup); a name that does not depend on the macro arguments is looked up once, outside the macro; the per-call lookup of the core macros is a core matter: report it | an included file defines its macros again in the current namespace: a lookup moved out of the macro must leave the same macros visible |
| `#include` inside `#list`, or inside a macro called per item | plugin listings that include a row or cell fragment | `include`, `getTemplate` per item | `#import` (or `#include`) the fragment once before the loop, turn it into a macro, call the macro per item | the fragment saw the loop variables: pass them as macro parameters |
| A macro recomputing the same value at every call | `dskey`, `#i18n{}`, a `?sort_by`, a `?filter`, a string built from constants inside a macro called per item | `dskey`, `i18n`, time per call | compute once before the loop (`#assign`, or `#local` in the calling macro), or put the value in the model from Java | a value that depends on the item or the locale stays per call |
| `?eval` on a built expression | `commons_site.html`, `commons_backport.html`: `("item." + column.parameterName)?eval` per cell | time only (no counter) | `item[column.parameterName]` when the name is one property; keep `?eval` for a dotted path | a missing property fails at the `#assign` with both forms: same behaviour |
| A big model copied into every per-item process | a list or map put in each per-item model when the item template reads one element | `alloc_B_op` of a `run` | put only the keys the item template reads; prefer one process (row 1) | none if the template reads the same keys |

Not plugin fixes (core or library-freemarker, every plugin affected): the update delay, the template loader, the
object wrapper and `incompatible_improvements`, a template lookup strategy for theme overrides. Measure them with the
`stale` counters and the `--update-delay`, `--wrapper`, `--ici` options of the bench, and report.

## 2. What the manual says

FreeMarker 2.3.35 manual and javadoc, quoted.

**Update delay** ([Template caching](https://freemarker.apache.org/docs/pgui_config_templateloading.html#pgui_config_templateloading_caching)):
> there is a `Configuration` level setting called "update delay" (defaults is 5 seconds). Until this much time has
> elapsed since the last checking for a newer version, FreeMarker will not check again if the template was changed.

Lutece sets it from `service.freemarker.templateUpdateDelay` (5 in `config.properties`). Between two checks a lookup
is a cache consultation, not a loader call: the bench `warm` phase shows `loaderFind=0`, the `stale` phase the loader
work of an expired delay.

**Missing templates** ([`TemplateCache.getTemplate`](https://freemarker.apache.org/docs/api/freemarker/cache/TemplateCache.html#getTemplate(java.lang.String,java.util.Locale,java.lang.Object,java.lang.String,boolean))):
> The idea is that having a missing template is normal (not exceptional)

The 2.3.35 source caches a miss too (`TemplateCache.storeNegativeLookup`): a missing theme override costs a cache
consultation per call (`negative`), and the loader again once the delay expires.

**`.get_optional_template`** ([special variables](https://freemarker.apache.org/docs/ref_specvar.html#ref_specvar_get_optional_template)):
> Calling this directive is similar to calling the `include` directive, but of course with this you spare looking up
> the template again.

**Localized lookup** ([include](https://freemarker.apache.org/docs/ref_directive_include.html#ref_directive_include_localized)):
> You can disable localized lookup with the `localized_lookup` setting (`Configuration.setLocalizedLookup(boolean)`).

`AbstractFreeMarkerTemplateService` calls `setLocalizedLookup( false )`: one name is tried per lookup. A `_fr`
variant of a template file is never found.

**Object wrapping** ([object wrappers](https://freemarker.apache.org/docs/pgui_datamodel_objectWrapper.html)):
> Well behaving object wrappers bypass objects that already implement `TemplateModel` as is.

and ([`DefaultObjectWrapper.setUseAdaptersForContainers`](https://freemarker.apache.org/docs/api/freemarker/template/DefaultObjectWrapper.html#setUseAdaptersForContainers(boolean))):
> Copying approach: `SimpleHash`, `SimpleSequence`

library-freemarker builds its `Configuration` at `VERSION_2_3_35` (`AbstractFreeMarkerTemplateService`) and sets no
object wrapper: from 2.3.22 the default wrapper wraps `Map` and `List` through adapters, without copying them. A large
model costs a wrapper per value read; a smaller model is still the plugin-side fix.

**`?eval`**: the 2.3.35 source (`BuiltInsForStringsMisc.evalBI`) builds a new `FMParser` at each evaluation.
