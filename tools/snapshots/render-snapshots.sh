#!/bin/bash
# render-snapshots.sh — renders an artefact's templates offline and compares the output, raw, with reference HTML.
# Usage: render-snapshots.sh <artefact> <snapshots> [options] [template ...]
#   artefact   a checkout holding webapp/WEB-INF/templates (its webapp/WEB-INF/plugins/*.xml declare its macro files)
#   snapshots  the reference directory of the artefact:
#                models/<template path>[@variant].json   one case: the template and its model (variants: @clean, @hostile…)
#                ref/<template path>[@variant]            the reference HTML of the case
#                accepted-diffs.txt                       one line per intended difference: <case> [<changed text>] <reason>;
#                                                         without [<changed text>] the whole case is accepted
#                messages.json                            optional {"i18n": {key: value}, "dskey": {key: value}}
#                vnu-baseline.txt                         the known vnu errors (written by --update --vnu)
#   template   paths relative to WEB-INF/templates, or files of the artefact: only their cases render (default: every model)
# Options:
#   --core DIR    core templates: the macros and auto-includes (default: LUTECE_CORE_TEMPLATES, then as render-template.sh)
#   --update      writes the renderings as the references (and, with --vnu, their errors as the vnu baseline)
#   --no-escape   renders without HTML auto-escaping, a $markup value as a plain string: the reference of an artefact
#                 before its auto-escaping migration
#   --ii VERSION  incompatible_improvements (default 2.3.0, production; 2.3.28 when acceptIncompatibleImprovements)
#   --locale TAG  locale of the rendering, of i18n and of the date format (default fr)
#   --vnu         validates each HTML rendering with the Nu Html Checker of ~/.m2 (or VNU_JAR), a fragment wrapped in a
#                 page skeleton; fails only on an error the baseline does not hold
#   --loose-js    drops the \" \' \/ escapes and reads a backtick as a quote before comparing, as the lutece-core
#                 comparators do (a ?js_string change is then invisible); off by default
#   --out DIR     working directory (default <snapshots>/out, git-ignored): render/, diffs/<case>.diff, vnu/, timings.tsv
# A macro file or auto-include path with a leading slash is read from the template root, as the FreeMarker loader does.
# Rendering: the configuration of AbstractFreeMarkerTemplateService (HTML output format, auto-escaping, .js/.json/.css
# formats, incompatible_improvements, number and date formats), the auto-includes of core.xml, of the plugin descriptors
# and of the default commons, then #i18n{} resolved as AppTemplateService does. A JSON model value {"$markup": "<b>x</b>"}
# is HTML markup printed as is, {"$date": "yyyy-MM-dd[THH:mm:ss]"} a date; a name the model lacks is missing, as in
# production (x?? is false, ${x} fails and the error is the rendering).
# i18n() reads messages.json, then the bundles, else returns the key; dskey() reads messages.json, then the core_datastore
# rows the init scripts of the core and of the artefact insert (src/sql/**/init_*.sql), else returns "DS Value Missing"
# as DatastoreService does; richText() returns its content unsanitized. A rendering error is recorded as "!! <exception>: <message>" with positions and paths removed.
# Comparison: attributes sorted, white space collapsed, runs of 8+ digits and CSRF tokens neutralised; entities and
# JavaScript escapes are kept, so &lt;p&gt; and <p> differ, and so do it's and it\'s (unless --loose-js).
# Exit 1 on a difference accepted-diffs.txt does not cover or a new vnu error, 2 on a usage or rendering failure.
# Prints one line per case when few are rendered, else one per difference, and a summary with the slowest renderings.
# Needs a JDK, Python and the freemarker jar in ~/.m2; the compiled core (LUTECE_CORE_CLASSES) shares htmlAttributes.
set -euo pipefail
. "$(dirname "$0")/../python.sh"
python3 "$(dirname "$0")/snapshots.py" "$@"
