#!/usr/bin/env python3
"""Renders the snapshot cases of an artefact and compares them, raw, with their references (render-snapshots.sh).

The attribute sorting and the normalisations follow compare-snapshots.py and compare-macros.py of lutece-core
(src/test/e2e, ac922f3d0), without their html.unescape: an entity and its character stay different here.
"""
import argparse
import difflib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
M2 = os.path.expanduser("~/.m2/repository")
COMMONS = ["commons_bs5_tabler.html", "commons_backport.html", "admin/util/calendar/macro_datetimepicker.html"]
TAG = re.compile(r"<([a-zA-Z][\w:-]*)((?:\s+[^\s=<>\"'/]+(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s\"'<>]+))?)*)\s*(/?)>")
ATTR = re.compile(r"([^\s=<>\"'/]+)(?:\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s\"'<>]+))?")
DATASTORE = re.compile(r"INSERT\s+INTO\s+core_datastore\s*(?:\([^)]*\))?\s*VALUES\s*\(\s*'((?:[^']|'')*)'\s*,\s*'((?:[^']|'')*)'\s*\)", re.I)
ACCEPT = re.compile(r"^(\S+)\s+(?:\[([^\]]+)\]\s+)?(.*)$")
SKELETON = '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8"><title>snapshot</title></head><body>\n%s\n</body></html>\n'


def version_key(path):
    """Sort key of a path by the numbers of its version directory."""
    return [int(n) for n in re.findall(r"\d+", os.path.basename(os.path.dirname(path)))]


def freemarker_jar():
    """The freemarker jar: FREEMARKER_JAR, else the newest 2.3.x of the local Maven repository."""
    if os.environ.get("FREEMARKER_JAR"):
        return os.environ["FREEMARKER_JAR"]
    jars = [j for j in glob.glob(M2 + "/org/freemarker/freemarker/2.3.*/freemarker-2.3.*.jar") if "sources" not in j]
    return sorted(jars, key=version_key)[-1] if jars else None


def find_core(root):
    """The core templates, looked up as render-template.sh does."""
    if os.environ.get("LUTECE_CORE_TEMPLATES"):
        return os.environ["LUTECE_CORE_TEMPLATES"]
    if os.path.isdir(os.path.join(root, "webapp/WEB-INF/templates/admin/themes/tabler")):
        return os.path.join(root, "webapp/WEB-INF/templates")
    for d in [os.path.join(root, "target/lutece")] + sorted(glob.glob(os.path.join(root, "target/*"))):
        if os.path.isdir(os.path.join(d, "WEB-INF/templates/skin/themes/macros")):
            return os.path.join(d, "WEB-INF/templates")
    return os.path.expanduser("~/.lutece-references/lutece-core/webapp/WEB-INF/templates")


def root_based(path):
    """A template path without its leading slashes, as the FreeMarker template loader reads it."""
    return path.lstrip("/")


def descriptors(core, templates):
    """The auto-includes and auto-imports in the order the core registers them: core.xml, plugin descriptors, commons."""
    files = [os.path.join(core, "../conf/core.xml")] + sorted(glob.glob(os.path.join(core, "../plugins/*.xml")))
    files += sorted(glob.glob(os.path.join(templates, "../plugins/*.xml")))
    includes, imports, seen = [], [], set()
    for f in files:
        real = os.path.realpath(f)
        if real in seen or not os.path.isfile(real):
            continue
        seen.add(real)
        text = open(real, encoding="utf-8", errors="replace").read()
        includes += [root_based(p) for p in re.findall(r"<freemarker-(?:macro-file|auto-include)>\s*([^<\s]+)\s*<", text)]
        for block in re.findall(r"<freemarker-auto-import>(.*?)</freemarker-auto-import>", text, re.S):
            ns, path = re.search(r"<namespace>\s*([^<\s]+)", block), re.search(r"<file-path>\s*([^<\s]+)", block)
            if ns and path:
                imports.append("%s=%s" % (ns.group(1), root_based(path.group(1))))
    exists = lambda p: os.path.isfile(os.path.join(templates, p)) or os.path.isfile(os.path.join(core, p))
    ordered = []
    for p in includes + COMMONS:
        if p not in ordered and exists(p):
            ordered.append(p)
    return ordered, imports


def datastore(core, templates):
    """The core_datastore values the init scripts of the core and of the artefact insert (src/sql, or WEB-INF/sql when assembled)."""
    values = {}
    for base in (core, templates):
        for sql in ("../../../src/sql", "../sql"):
            for f in sorted(glob.glob(os.path.join(base, sql, "**/init_*.sql"), recursive=True)):
                for k, v in DATASTORE.findall(open(f, encoding="utf-8", errors="replace").read()):
                    values[k.replace("''", "'")] = v.replace("''", "'")
    return values


def messages(snap, out, core, templates):
    """Writes the table of i18n and dskey values: messages.json over the datastore of the init scripts."""
    table = {"i18n": {}, "dskey": datastore(core, templates)}
    path = os.path.join(snap, "messages.json")
    if os.path.isfile(path):
        given = json.load(open(path, encoding="utf-8"))
        table["i18n"].update(given.get("i18n", {}))
        table["dskey"].update(given.get("dskey", {}))
    target = os.path.join(out, "messages.json")
    json.dump(table, open(target, "w", encoding="utf-8"), indent=1, sort_keys=True)
    return target


def template_of(case):
    """The template path of a case: the case without its @variant."""
    return re.sub(r"@[^/]*?(?=\.[^./]*$|$)", "", case)


def relative(arg):
    """A template argument as a path relative to WEB-INF/templates."""
    arg = arg.replace("\\", "/")
    return arg.split("WEB-INF/templates/", 1)[1] if "WEB-INF/templates/" in arg else arg.lstrip("./")


def cases(snap, selected):
    """The (case, model file) pairs: every model, or those of the selected templates (a template without a model renders with an empty one)."""
    models = os.path.join(snap, "models")
    found = {}
    for path in glob.glob(os.path.join(models, "**/*.json"), recursive=True):
        found[os.path.relpath(path, models)[:-5].replace(os.sep, "/")] = path
    if not selected:
        return sorted(found.items())
    wanted = {relative(s) for s in selected}
    chosen = {c: m for c, m in found.items() if template_of(c) in wanted}
    for t in wanted:
        if not any(template_of(c) == t for c in chosen):
            chosen[t] = "-"
    return sorted(chosen.items())


def compile_classes(jar):
    """Compiles Render, Bundles and Snapshot when a class is older than its source."""
    fm, sn = os.path.join(TOOLS, "fmparse"), HERE
    stale = lambda d, n: not os.path.isfile(os.path.join(d, n + ".class")) or os.path.getmtime(os.path.join(d, n + ".class")) < os.path.getmtime(os.path.join(d, n + ".java"))
    if stale(fm, "Render") or stale(fm, "Bundles"):
        subprocess.run(["javac", "-cp", jar, "-d", fm, os.path.join(fm, "Bundles.java"), os.path.join(fm, "Render.java")], check=True)
    if stale(sn, "Snapshot") or stale(fm, "Render"):
        subprocess.run(["javac", "-cp", jar + os.pathsep + fm, "-d", sn, os.path.join(sn, "Snapshot.java")], check=True)


def core_classpath():
    """The compiled core and its commons jars (LUTECE_CORE_CLASSES), which share the htmlAttributes function."""
    classes = os.environ.get("LUTECE_CORE_CLASSES")
    if not classes:
        return []
    jars = {}
    for j in sorted(glob.glob(M2 + "/org/apache/commons/commons-text/*/commons-text-*.jar") + glob.glob(M2 + "/org/apache/commons/commons-lang3/*/commons-lang3-*.jar"), key=version_key):
        if "sources" not in j and "javadoc" not in j:
            jars[os.path.basename(os.path.dirname(os.path.dirname(j)))] = j
    return [classes] + list(jars.values())


def render(args, jar, core, templates, pairs):
    """Runs Snapshot on the cases; returns {case: (cold ms, warm ms, status, i18n keys resolving to nothing)}."""
    includes, imports = descriptors(core, templates)
    cp = os.pathsep.join([HERE, os.path.join(TOOLS, "fmparse"), jar] + core_classpath())
    cmd = ["java", "-Duser.timezone=Europe/Paris", "-cp", cp,
           "-Dsnap.core=" + core, "-Dsnap.templates=" + templates, "-Dsnap.out=" + args.out,
           "-Dsnap.escape=" + str(not args.no_escape).lower(), "-Dsnap.ii=" + args.ii, "-Dsnap.locale=" + args.locale,
           "-Dsnap.includes=" + ",".join(includes), "-Dsnap.imports=" + ",".join(imports),
           "-Dsnap.messages=" + messages(args.snapshots, args.out, core, templates), "Snapshot"]
    for case, model in pairs:
        cmd += [case, model]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode != 0:
        sys.stderr.write(run.stdout + run.stderr)
        sys.exit(2)
    result = {}
    for line in run.stdout.splitlines():
        part = line.split("\t")
        if part[0] == "CASE":
            result[part[1]] = (float(part[2]), float(part[3]), part[5], part[6])
    return result


def sort_attributes(text):
    """Writes the attributes of every tag sorted and double-quoted, white space of values collapsed, class="" dropped."""
    def tag(m):
        attrs = []
        for a in ATTR.finditer(m.group(2)):
            value = a.group(2)
            if value is None:
                attrs.append(a.group(1))
                continue
            if value[:1] in "\"'":
                value = value[1:-1]
            value = re.sub(r"\s+", " ", value).strip()
            if a.group(1) == "class" and not value:
                continue
            attrs.append('%s="%s"' % (a.group(1), value))
        return "<%s%s%s>" % (m.group(1), "".join(" " + a for a in sorted(attrs)), m.group(3))
    text = re.sub(r"(=\"[^\"<>]*\"|='[^'<>]*')(?=[A-Za-z_:][-\w:.]*=)", r"\1 ", text)
    return TAG.sub(tag, text)


def canonical(text, loose_js=False):
    """The rendering with its insignificant differences removed; entities and JavaScript escapes are kept as written.

    loose_js drops the \\" \\' \\/ escapes and reads a backtick as a quote, as the lutece-core comparators do: a ?js_string
    change is then invisible.
    """
    if loose_js:
        text = text.replace('\\"', '"').replace("\\'", "'").replace("\\/", "/").replace("`", "'")
    text = re.sub(r"\d{8,}", "N", text)
    text = re.sub(r"\s+", " ", text)
    text = sort_attributes(text)
    text = re.sub(r'(<input\b[^>]*\bname="token"[^>]*\bvalue=")[^"]*"', r'\1TOKEN"', text)
    text = re.sub(r"([?&](?:amp;)?token=)[^&\"'\s<>]+", r"\1TOKEN", text)
    text = re.sub(r">\s+", ">", text)
    text = re.sub(r"\s+<", "<", text)
    return text.strip()


def accepted(snap):
    """The accepted differences: {case: [fragment or None for the whole case]}; a line without a reason is an error."""
    rules, path = {}, os.path.join(snap, "accepted-diffs.txt")
    if os.path.isfile(path):
        for n, line in enumerate(open(path, encoding="utf-8"), 1):
            if not line.strip() or line.startswith("#"):
                continue
            m = ACCEPT.match(line.strip())
            if not m or not m.group(3).strip():
                sys.stderr.write("accepted-diffs.txt:%d: write the case, an optional [changed text] and the reason\n" % n)
                sys.exit(2)
            rules.setdefault(m.group(1), []).append(m.group(2))
    return rules


def compare(case, ref, cur, rules, diffs, loose_js=False):
    """SAME, ACCEPTED or DIFF for a case; writes the diff of a differing case under diffs/."""
    a, b = canonical(ref, loose_js), canonical(cur, loose_js)
    if a == b:
        return "SAME"
    lines = list(difflib.unified_diff(a.replace("><", ">\n<").split("\n"), b.replace("><", ">\n<").split("\n"),
                                      "ref/" + case, "out/" + case, lineterm="", n=2))
    target = os.path.join(diffs, case + ".diff")
    os.makedirs(os.path.dirname(target), exist_ok=True)
    open(target, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    changed = [l[1:] for l in lines[2:] if l[:1] in "+-"]
    allowed = rules.get(case, [])
    if None in allowed or (allowed and all(any(f in l for f in allowed) for l in changed)):
        return "ACCEPTED"
    return "DIFF"


def vnu_classpath():
    """How to run the Nu Html Checker: VNU_JAR, else the newest validator of the local Maven repository with its dependencies."""
    if os.environ.get("VNU_JAR"):
        return ["-jar", os.environ["VNU_JAR"]], None
    for pom in sorted(glob.glob(M2 + "/nu/validator/validator/*/validator-*.pom"), key=version_key, reverse=True):
        jar = pom[:-4] + ".jar"
        if not os.path.isfile(jar):
            continue
        deps = re.findall(r"<dependency>\s*<groupId>([^<]+)</groupId>\s*<artifactId>([^<]+)</artifactId>\s*<version>([^<]+)</version>", open(pom).read())
        cp = [jar] + ["%s/%s/%s/%s/%s-%s.jar" % (M2, g.replace(".", "/"), a, v, a, v) for g, a, v in deps]
        missing = [p for p in cp if not os.path.isfile(p)]
        if missing:
            return None, "%s lacks %s" % (os.path.basename(jar), os.path.basename(missing[0]))
        return ["-cp", os.pathsep.join(cp), "nu.validator.client.SimpleCommandLineValidator"], None
    return None, "no nu/validator/validator jar under ~/.m2"


def validate(out, renderings):
    """The vnu errors of each rendering, a fragment wrapped in a page skeleton: {case: [message]}; None when vnu is unavailable."""
    run, why = vnu_classpath()
    if not run:
        print("VNU skipped: " + why)
        return None
    root = os.path.join(out, "vnu")
    files = {}
    for case, html in renderings.items():
        # the variant may follow the extension (x.html@variant): the template path decides, and vnu reads .html files only
        if html.startswith("!! ") or not template_of(case).endswith(".html"):
            continue
        page = html if re.match(r"\s*(<!DOCTYPE|<html)", html, re.I) else SKELETON % html
        path = os.path.join(root, case if case.endswith(".html") else case + ".html")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(page)
        files[os.path.realpath(path)] = case
    if not files:
        return {}
    proc = subprocess.run(["java"] + run + ["--errors-only", "--exit-zero-always", "--format", "gnu"] + sorted(files), capture_output=True, text=True)
    found = {case: [] for case in files.values()}
    for line in (proc.stderr + proc.stdout).splitlines():
        m = re.match(r'"?file:(.+?)"?:[\d.\-]+: (?:error|fatal): (.*)$', line)
        if m and os.path.realpath(m.group(1)) in files:
            found[files[os.path.realpath(m.group(1))]].append(m.group(2).strip())
    return found


def baseline(snap):
    """The known vnu errors: {case: [message]}."""
    known, path = {}, os.path.join(snap, "vnu-baseline.txt")
    if os.path.isfile(path):
        for line in open(path, encoding="utf-8"):
            if "\t" in line:
                case, message = line.rstrip("\n").split("\t", 1)
                known.setdefault(case, []).append(message)
    return known


def write_baseline(snap, known):
    """Writes the known vnu errors, sorted."""
    with open(os.path.join(snap, "vnu-baseline.txt"), "w", encoding="utf-8") as f:
        for case in sorted(known):
            for message in sorted(known[case]):
                f.write("%s\t%s\n" % (case, message))


def new_errors(errors, known):
    """The errors beyond those the baseline counts."""
    left, new = list(known), []
    for e in errors:
        if e in left:
            left.remove(e)
        else:
            new.append(e)
    return new


def main():
    """Parses the arguments, renders, compares or updates, validates, prints the summary; exit 1 on an unaccepted diff or a new vnu error."""
    p = argparse.ArgumentParser(prog="render-snapshots.sh")
    p.add_argument("artefact")
    p.add_argument("snapshots")
    p.add_argument("templates", nargs="*")
    p.add_argument("--core")
    p.add_argument("--update", action="store_true")
    p.add_argument("--no-escape", action="store_true")
    p.add_argument("--ii", default="2.3.35")
    p.add_argument("--locale", default="fr")
    p.add_argument("--vnu", action="store_true")
    p.add_argument("--out")
    p.add_argument("--loose-js", action="store_true")
    args = p.parse_args()
    templates = os.path.abspath(os.path.join(args.artefact, "webapp/WEB-INF/templates"))
    core = os.path.abspath(args.core or find_core(args.artefact))
    args.snapshots = os.path.abspath(args.snapshots)
    args.out = os.path.abspath(args.out or os.path.join(args.snapshots, "out"))
    jar = freemarker_jar()
    for what, ok in (("no freemarker jar under ~/.m2", jar), ("no templates at " + templates, os.path.isdir(templates)),
                     ("no core templates at " + core, os.path.isdir(core)), ("no javac", shutil.which("javac"))):
        if not ok:
            sys.exit("SNAPSHOTS: " + what)
    pairs = cases(args.snapshots, args.templates)
    if not pairs:
        sys.exit("SNAPSHOTS: no case: write models/<template path>[@variant].json under " + args.snapshots)
    for d in ("render", "diffs", "vnu"):
        shutil.rmtree(os.path.join(args.out, d), ignore_errors=True)
    os.makedirs(args.out, exist_ok=True)
    open(os.path.join(args.out, ".gitignore"), "w").write("*\n")
    compile_classes(jar)
    start = time.time()
    timings = render(args, jar, core, templates, pairs)
    renderings = {c: open(os.path.join(args.out, "render", c), encoding="utf-8").read() for c, _ in pairs}
    with open(os.path.join(args.out, "timings.tsv"), "w") as f:
        f.write("case\tcold_ms\twarm_ms\n" + "".join("%s\t%.2f\t%.2f\n" % (c, t[0], t[1]) for c, t in sorted(timings.items())))
    rules, counts, failed = accepted(args.snapshots), {}, False
    verbose = len(pairs) <= 5
    for case, _ in pairs:
        ref = os.path.join(args.snapshots, "ref", case)
        if args.update:
            os.makedirs(os.path.dirname(ref), exist_ok=True)
            shutil.copyfile(os.path.join(args.out, "render", case), ref)
            state = "UPDATED"
        elif not os.path.isfile(ref):
            state = "NOREF"
        else:
            state = compare(case, open(ref, encoding="utf-8").read(), renderings[case], rules, os.path.join(args.out, "diffs"),
                            args.loose_js)
        failed |= state == "DIFF"
        counts[state] = counts.get(state, 0) + 1
        cold, warm, status, missing = timings[case]
        if verbose or state not in ("SAME", "UPDATED"):
            extra = (" render error" if status == "error" else "") + (" unresolved i18n: " + missing if missing else "")
            print("%-8s %s  %.1f ms%s%s" % (state, case, warm, extra, "  diff: " + os.path.join(args.out, "diffs", case + ".diff") if state in ("DIFF", "ACCEPTED") else ""))
    vnu_new = 0
    if args.vnu:
        found = validate(args.out, renderings)
        if found is not None:
            known = baseline(args.snapshots)
            if args.update:
                known.update(found)
                write_baseline(args.snapshots, known)
            for case in sorted(found):
                for e in new_errors(found[case], known.get(case, [])):
                    vnu_new += 1
                    print("VNU-NEW  %s  %s" % (case, e))
    slow = sorted(timings.items(), key=lambda t: -t[1][1])[:3]
    print("SNAPSHOTS cases=%d %s vnuNew=%d escape=%s ii=%s in %.1f s; slowest: %s; timings: %s" % (
        len(pairs), " ".join("%s=%d" % (k.lower(), v) for k, v in sorted(counts.items())), vnu_new,
        str(not args.no_escape).lower(), args.ii, time.time() - start,
        ", ".join("%s %.1f ms" % (c, t[1]) for c, t in slow), os.path.join(args.out, "timings.tsv")))
    return 1 if failed or vnu_new else 0


if __name__ == "__main__":
    sys.exit(main())
