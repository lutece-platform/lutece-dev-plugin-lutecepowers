#!/bin/bash
# render-bench.sh — offline FreeMarker render bench with the Configuration library-freemarker builds: exact counters
# per process (cache consultations, template loader lookups, #include, auto-includes, .get_optional_template) and
# timed forks, written as CSV lines.
# Usage: render-bench.sh counts|run [options] [workload ...]
#   counts   one operation per workload three times: cold (empty cache), warm, stale (update delay 0: every key is
#            rechecked on the loader, as when templateUpdateDelay has expired); takes seconds
#   run      timed forks (separate JVMs) per workload and variant, interleaved A/B/A/B; takes minutes: run it through
#            the machine's heavy-job lock when one exists
#   workload a name under tools/bench/workloads (prologue, forms-entry, forms-page) or a JSON file; default: all three.
#            A workload is a list of processes {"template", "model", "repeat", "lenient"}; one operation runs them all.
# Sources (REPO is a git checkout; REPO@REF reads that commit, REPO alone its working tree):
#   --from REPO[@REF]        a project whose webapp/WEB-INF/templates joins the templates tree, later ones winning on a
#                            clash, the first one being the core (repeat). Their core_datastore INSERT lines
#                            (src/sql/**/init*.sql) feed dskey. Default: the core, forms and asynchronousupload clones
#                            of ~/.lutece-references.
#   --templates DIR          a templates directory instead of --from
#   --libfm JAR|REPO[@REF]   library-freemarker, subclassed as the core does (default: its ~/.lutece-references clone)
#   --freemarker VERSION|JAR default: the version the library-freemarker POM names, else the newest in ~/.m2
# Configuration (default: the production one, FileTemplateLoader instead of WebappTemplateLoader):
#   --ici VERSION            incompatible_improvements set once the library has built the Configuration (library-freemarker 2.2 builds 2.3.35)
#   --wrapper VERSION        a DefaultObjectWrapper of that incompatible_improvements
#   --update-delay SECONDS   templateUpdateDelay (default 5, as config.properties)
#   --autoescape true|false  HTML auto-escaping (default true, as the core turns it on; false for a core that does not)
#   --plugin-includes LIST   auto-includes of core.xml and the plugins (default: commons_site.html,
#                            skin/themes/global_theme_commons.ftl, admin/plugins/forms/forms_commons.html)
#   --commons-includes LIST  auto-includes of the commons (default: commons_bs5_tabler.html, commons_backport.html,
#                            admin/util/calendar/macro_datetimepicker.html)
#   --datastore FILES        more dskey values (.sql INSERT lines or .properties, comma-separated)
#   --lenient                every name the model lacks is an empty value (a workload step can ask it alone)
#   --shared NAME=CLASS[:ARG] another shared variable, built from the classpath (with --classpath CP); htmlAttributes
#                            is compiled from the core sources when the core has it
# Measure (run): --fork N (3) --warmup N (5) --iterations N (10) --time-ms N (1000 per iteration)
#   --taskset CPUS (pins every fork) --jvm-args "ARGS" (default "-Xms1g -Xmx1g")
#   --variant 'NAME:key=value,...' (repeat) one variant per value set; keys: from (REPO[@REF] joined by +),
#   templates, libfm, freemarker, ici, wrapper, update-delay. Without --variant, one variant "base".
# Output: --csv FILE appends one line per measure (perf/resultats.csv header): counts lines carry the cache
#   consultations and includes per process (warm), run lines the median us/op, the half range of the fork medians
#   as error, the median allocated bytes/op, and the warm counters. --lot NAME (C1) --raw FILE (keeps the raw
#   per-iteration lines) --dump DIR (counts: the HTML of each process of the warm operation).
# Needs a JDK 17+ and, in ~/.m2, the freemarker and jakarta.servlet-api jars. Compiled classes and assembled
# templates are cached under ~/.cache/lutecepowers/render-bench.
set -euo pipefail
. "$(dirname "$0")/portable.sh"

HERE="$(cd "$(dirname "$0")" && pwd)"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/lutecepowers/render-bench"
REFS="$HOME/.lutece-references"
MODE="${1:-}"
case "$MODE" in counts|run) shift ;; *) sed -n '2,/^set -euo/p' "$0" | sed '$d' | cut -c3-; exit 2 ;; esac

FROM=() VARIANTS=() WORKLOADS=() PASS=()
TEMPLATES="" DS_EXTRA="" SHARED="" EXTRA_CP="" LIBFM="$REFS/lutece-tech-library-freemarker" FMSPEC="" CSV="" LOT="C1" RAW="" DUMP=""
FORKS=3 WARMUP=5 ITERATIONS=10 TIME_MS=1000 TASKSET="" JVM_ARGS="-Xms1g -Xmx1g"
while [ $# -gt 0 ]; do
    case "$1" in
        --from) FROM+=("$2"); shift 2 ;;
        --templates) TEMPLATES="$2"; shift 2 ;;
        --libfm) LIBFM="$2"; shift 2 ;;
        --freemarker) FMSPEC="$2"; shift 2 ;;
        --ici|--wrapper|--update-delay|--plugin-includes|--commons-includes|--locale|--date-pattern|--autoescape) PASS+=("$1" "$2"); shift 2 ;;
        --shared) SHARED="${SHARED:+$SHARED,}$2"; shift 2 ;;
        --classpath) EXTRA_CP="$2"; shift 2 ;;
        --datastore) DS_EXTRA="$2"; shift 2 ;;
        --lenient) PASS+=("$1"); shift ;;
        --csv) CSV="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"; shift 2 ;;
        --lot) LOT="$2"; shift 2 ;;
        --raw) RAW="$2"; shift 2 ;;
        --dump) DUMP="$2"; shift 2 ;;
        --fork) FORKS="$2"; shift 2 ;;
        --warmup) WARMUP="$2"; shift 2 ;;
        --iterations) ITERATIONS="$2"; shift 2 ;;
        --time-ms) TIME_MS="$2"; shift 2 ;;
        --taskset) TASKSET="$2"; shift 2 ;;
        --jvm-args) JVM_ARGS="$2"; shift 2 ;;
        --variant) VARIANTS+=("$2"); shift 2 ;;
        --*) echo "unknown option $1" >&2; exit 2 ;;
        *) WORKLOADS+=("$1"); shift ;;
    esac
done
[ ${#FROM[@]} -gt 0 ] || [ -n "$TEMPLATES" ] || FROM=("$REFS/lutece-core" "$REFS/lutece-form-plugin-forms" "$REFS/lutece-tech-plugin-asynchronousupload")
[ ${#WORKLOADS[@]} -gt 0 ] || WORKLOADS=(prologue forms-entry forms-page)
[ ${#VARIANTS[@]} -gt 0 ] || VARIANTS=("base:")
command -v javac >/dev/null || { echo "RENDER-BENCH skipped: no javac"; exit 0; }
for d in "${LIBFM%@*}" "${FROM[@]+"${FROM[@]%@*}"}"; do
    [ -e "$d" ] || { echo "RENDER-BENCH skipped: $d not found (clone it, or name another checkout)"; exit 0; }
done
SERVLET=$(ls "$HOME"/.m2/repository/jakarta/servlet/jakarta.servlet-api/*/jakarta.servlet-api-*.jar 2>/dev/null | grep -v sources | lp_version_sort | tail -1 || true)
[ -n "$SERVLET" ] || { echo "RENDER-BENCH skipped: no jakarta.servlet-api jar under ~/.m2"; exit 0; }
mkdir -p "$CACHE"
WT_DIRS=()
CORE_SHARED_SOURCES="src/java/fr/paris/lutece/portal/service/template/HtmlAttributesMethod.java src/java/fr/paris/lutece/portal/service/util/AppLogService.java"
trap 'rm -rf "${WT_DIRS[@]:-/nonexistent}"' EXIT

# Prints a short content hash of stdin.
digest() {
    if command -v sha256sum >/dev/null; then sha256sum | cut -c1-16; else shasum -a 256 | cut -c1-16; fi
}

# Splits REPO[@REF] into SPEC_REPO, SPEC_REF (empty for the working tree) and SPEC_COMMIT (short commit, +wt when the working tree differs).
split_spec() {
    SPEC_REPO="${1%@*}" SPEC_REF=""
    [ "$SPEC_REPO" = "$1" ] || SPEC_REF="${1##*@}"
    [ -d "$SPEC_REPO/.git" ] || [ -f "$SPEC_REPO/.git" ] || { echo "not a git checkout: $SPEC_REPO" >&2; exit 2; }
    if [ -n "$SPEC_REF" ]; then
        SPEC_COMMIT=$(git -C "$SPEC_REPO" rev-parse --short=9 --verify "$SPEC_REF^{commit}")
    else
        SPEC_COMMIT=$(git -C "$SPEC_REPO" rev-parse --short=9 HEAD)
        [ -z "$(git -C "$SPEC_REPO" status --porcelain -- ${2:-.} 2>/dev/null)" ] || SPEC_COMMIT="$SPEC_COMMIT+wt"
    fi
}

# Copies the path of a checkout (commit or working tree) under a directory.
extract() {
    local repo=$1 ref=$2 path=$3 dest=$4
    if [ -n "$ref" ]; then
        git -C "$repo" archive "$ref" "$path" 2>/dev/null | tar -x -C "$dest" 2>/dev/null || true
    elif [ -e "$repo/$path" ]; then
        mkdir -p "$dest/$(dirname "$path")" && cp -R "$repo/$path" "$dest/$(dirname "$path")/"
    fi
}

# Builds the templates tree and the datastore file of a list of REPO[@REF]; sets V_TPL, V_DS, V_CORE, V_PLUGINS.
assemble() {
    local specs=("$@") key="tree-2" s dir
    V_CORE="" V_PLUGINS=""
    for s in "${specs[@]}"; do
        split_spec "$s" "webapp/WEB-INF/templates src/sql"
        key="$key $(cd "$SPEC_REPO" && pwd)@$SPEC_COMMIT"
        if [ -z "$V_CORE" ]; then V_CORE="$SPEC_COMMIT"; else V_PLUGINS="${V_PLUGINS:+$V_PLUGINS+}$(basename "$SPEC_REPO"):$SPEC_COMMIT"; fi
    done
    dir="$CACHE/templates/$(echo "$key" | digest)"
    case "$key" in *+wt*) dir="$dir-$$"; WT_DIRS+=("$dir"); rm -rf "$dir" ;; esac
    if [ ! -f "$dir/done" ]; then
        rm -rf "$dir" && mkdir -p "$dir/tree"
        : > "$dir/datastore.sql"
        for s in "${specs[@]}"; do
            split_spec "$s"
            extract "$SPEC_REPO" "$SPEC_REF" webapp/WEB-INF/templates "$dir/tree"
            mkdir -p "$dir/sql" && extract "$SPEC_REPO" "$SPEC_REF" src/sql "$dir/sql"
            [ -d "$dir/core" ] || { mkdir -p "$dir/core"; for f in $CORE_SHARED_SOURCES; do extract "$SPEC_REPO" "$SPEC_REF" "$f" "$dir/core"; done; }
            find "$dir/sql" -name 'init*.sql' -exec grep -hi "INSERT INTO core_datastore" {} + >> "$dir/datastore.sql" 2>/dev/null || true
            rm -rf "$dir/sql"
        done
        touch "$dir/done"
    fi
    V_TPL="$dir/tree/webapp/WEB-INF/templates" V_DS="$dir/datastore.sql"
}

# Prints the newest jar of an artifact under ~/.m2 (path of its group, artifact id).
m2_jar() {
    ls "$HOME/.m2/repository/$1/$2"/*/"$2"-*.jar 2>/dev/null | grep -v -e sources -e javadoc | lp_version_sort | tail -1 || true
}

# Compiles the shared variables of the core that templates call and the bench cannot stand in for (htmlAttributes),
# from the core sources of the templates tree; adds them to V_CP and V_SHARED.
core_shared() {
    local src="$1" dir deps
    V_SHARED=""
    [ -f "$src/src/java/fr/paris/lutece/portal/service/template/HtmlAttributesMethod.java" ] || return 0
    deps="$V_FM:$(m2_jar org/apache/commons commons-text):$(m2_jar org/apache/commons commons-lang3):$(m2_jar org/apache/logging/log4j log4j-api)"
    dir="$src/classes-$(echo "$V_FM" | digest)"
    if [ ! -f "$dir/done" ]; then
        rm -rf "$dir" && mkdir -p "$dir"
        javac -nowarn -d "$dir" -cp "$deps" $(find "$src/src/java" -name '*.java') 2>&1 | grep -v '^Note:' >&2 || true
        touch "$dir/done"
    fi
    V_CP="$V_CP:$deps:$dir"
    V_SHARED="htmlAttributes=fr.paris.lutece.portal.service.template.HtmlAttributesMethod:false"
}

# Resolves the freemarker jar of a spec (version or jar path), else of a POM, else the newest; sets V_FM.
freemarker_jar() {
    local spec=$1 pom=$2 version=""
    if [ -f "$spec" ]; then V_FM="$spec"; return; fi
    version="$spec"
    [ -n "$version" ] || [ ! -f "$pom" ] || version=$(grep -A2 '<artifactId>freemarker</artifactId>' "$pom" | grep -o '<version>[^<]*' | head -1 | sed 's/<version>//')
    V_FM="$HOME/.m2/repository/org/freemarker/freemarker/$version/freemarker-$version.jar"
    if [ -z "$version" ] || [ ! -f "$V_FM" ]; then
        [ -z "$spec" ] || { echo "freemarker $spec not under ~/.m2" >&2; exit 2; }
        V_FM=$(ls "$HOME"/.m2/repository/org/freemarker/freemarker/2.3.*/freemarker-2.3.*.jar 2>/dev/null | grep -v sources | lp_version_sort | tail -1 || true)
        [ -n "$V_FM" ] || { echo "RENDER-BENCH skipped: no freemarker jar under ~/.m2"; exit 0; }
    fi
}

# Resolves library-freemarker (a jar, or the sources of a checkout compiled once per commit); sets V_LIB, V_LIBFM, V_FM.
libfm() {
    local spec=$1 fmspec=$2 dir src
    if [ -f "$spec" ]; then
        freemarker_jar "$fmspec" ""
        V_LIB="$spec" V_LIBFM="jar:$(basename "$spec")"
        return
    fi
    split_spec "$spec" "src/java pom.xml"
    src=$(mktemp -d) && WT_DIRS+=("$src")
    extract "$SPEC_REPO" "$SPEC_REF" src/java "$src"
    extract "$SPEC_REPO" "$SPEC_REF" pom.xml "$src"
    freemarker_jar "$fmspec" "$src/pom.xml"
    dir="$CACHE/libfm/$( (cd "$src" && find src -name '*.java' -exec cat {} +; echo "$V_FM") | digest)"
    if [ ! -f "$dir/done" ]; then
        rm -rf "$dir" && mkdir -p "$dir"
        javac -nowarn -d "$dir" -cp "$V_FM:$SERVLET" $(find "$src/src/java" -name '*.java') 2>&1 | grep -v '^Note:' >&2 || true
        touch "$dir/done"
    fi
    V_LIB="$dir" V_LIBFM="$SPEC_COMMIT"
}

# Compiles the bench against a freemarker and library-freemarker pair; sets V_CP.
bench_classes() {
    local dir="$CACHE/bench/$( (cat "$HERE/bench/RenderBench.java"; echo "$V_FM $V_LIB") | digest)"
    if [ ! -f "$dir/done" ]; then
        rm -rf "$dir" && mkdir -p "$dir"
        javac -nowarn -d "$dir" -cp "$V_FM:$SERVLET:$V_LIB" "$HERE/bench/RenderBench.java" 2>&1 | grep -v '^Note:' >&2 || true
        touch "$dir/done"
    fi
    V_CP="$V_FM:$SERVLET:$V_LIB:$dir"
}

# Sets up one variant from its spec NAME:key=value,...: classpath, templates, datastore, options and commits (V_*).
setup_variant() {
    local name="${1%%:*}" rest="${1#*:}" kv k v from=() templates="$TEMPLATES" lib="$LIBFM" fm="$FMSPEC" extra=()
    [ "$rest" != "$1" ] || rest=""
    from=("${FROM[@]+"${FROM[@]}"}")
    IFS=',' read -r -a kvs <<< "$rest"
    for kv in "${kvs[@]+"${kvs[@]}"}"; do
        k="${kv%%=*}" v="${kv#*=}"
        case "$k" in
            from) IFS='+' read -r -a from <<< "$v"; templates="" ;;
            templates) templates="$v"; from=() ;;
            libfm) lib="$v" ;;
            freemarker) fm="$v" ;;
            ici|wrapper|update-delay) extra+=("--$k" "$v") ;;
            *) echo "unknown variant key $k" >&2; exit 2 ;;
        esac
    done
    libfm "$lib" "$fm"
    bench_classes
    if [ -n "$templates" ]; then
        V_TPL="$templates" V_DS="" V_CORE="" V_PLUGINS="" V_SHARED=""
    else
        assemble "${from[@]}"
        core_shared "$(dirname "$V_DS")/core"
    fi
    [ -z "$EXTRA_CP" ] || V_CP="$V_CP:$EXTRA_CP"
    V_NAME="$name"
    V_OPTS=(--templates "$V_TPL" --variant "$name" "${PASS[@]+"${PASS[@]}"}" "${extra[@]+"${extra[@]}"}")
    v="${V_SHARED}${SHARED:+,$SHARED}"
    [ -z "${v#,}" ] || V_OPTS+=(--shared "${v#,}")
    v="$V_DS${DS_EXTRA:+,$DS_EXTRA}"
    [ -z "${v#,}" ] || V_OPTS+=(--datastore "${v#,}")
    V_SETTINGS=$(echo "fm=$(basename "$V_FM" .jar | sed 's/freemarker-//') ${PASS[*]+"${PASS[*]}"} ${extra[*]+"${extra[*]}"}" | sed 's/--\([a-z-]*\) \([^ -][^ ]*\)/\1=\2/g; s/--\([a-z-]*\)/\1/g; s/  */ /g; s/ *$//')
}

# The workload files of the command line, comma-separated.
workload_files() {
    local w out=""
    for w in "${WORKLOADS[@]}"; do
        if [ -f "$w" ]; then out="$out,$(cd "$(dirname "$w")" && pwd)/$(basename "$w")"
        elif [ -f "$HERE/bench/workloads/$w.json" ]; then out="$out,$HERE/bench/workloads/$w.json"
        else echo "no workload $w" >&2; exit 2; fi
    done
    echo "${out#,}"
}

WL=$(workload_files)
if [ "$MODE" = counts ]; then
    status=0
    for spec in "${VARIANTS[@]}"; do
        setup_variant "$spec"
        java -cp "$V_CP" RenderBench counts "${V_OPTS[@]}" --workload "$WL" --lot "$LOT" \
            --commit-core "$V_CORE" --commit-libfm "$V_LIBFM" --commit-plugin "$V_PLUGINS" --settings "$V_SETTINGS" \
            ${CSV:+--csv "$CSV"} ${DUMP:+--dump "$DUMP"} || status=1
    done
    exit $status
fi

[ -n "$RAW" ] || { RAW=$(mktemp); WT_DIRS+=("$RAW"); }
: > "$RAW"
PIN=()
[ -z "$TASKSET" ] || { command -v taskset >/dev/null && PIN=(taskset -c "$TASKSET") || echo "taskset not found: forks are not pinned" >&2; }
CPS=() OPTS=()
for i in "${!VARIANTS[@]}"; do
    setup_variant "${VARIANTS[$i]}"
    CPS[$i]="$V_CP"
    OPTS[$i]=$(printf '%q ' "${V_OPTS[@]}")
    echo "META variant=$V_NAME commit_core=$V_CORE commit_libfm=$V_LIBFM commit_plugin=$V_PLUGINS settings=$V_SETTINGS jvm=$JVM_ARGS${TASKSET:+ taskset=$TASKSET}" >> "$RAW"
    java -cp "$V_CP" RenderBench counts "${V_OPTS[@]}" --workload "$WL" >> "$RAW" || { echo "counts failed for variant $V_NAME (see $RAW)" >&2; exit 1; }
done
IFS=',' read -r -a FILES <<< "$WL"
for f in $(seq 1 "$FORKS"); do
    for w in "${FILES[@]}"; do
        for i in "${!VARIANTS[@]}"; do
            eval "opts=(${OPTS[$i]})"
            echo "fork $f/$FORKS $(basename "$w" .json) ${VARIANTS[$i]%%:*}" >&2
            "${PIN[@]+"${PIN[@]}"}" java $JVM_ARGS -cp "${CPS[$i]}" RenderBench run "${opts[@]}" --workload "$w" --fork "$f" \
                --warmup "$WARMUP" --iterations "$ITERATIONS" --time-ms "$TIME_MS" >> "$RAW"
        done
    done
done
java -cp "${CPS[0]}" RenderBench report --raw "$RAW" --lot "$LOT" ${CSV:+--csv "$CSV"}
