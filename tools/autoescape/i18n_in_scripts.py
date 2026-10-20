#!/usr/bin/env python3
"""Lists, and with --apply rewrites, the #i18n{key} messages written inside a <script> element.

Ported from lutece-core `tools/autoescape/i18n-in-scripts.py` (branch LUT-33387-macro-design, commit ea6757767).

`#i18n{key}` is replaced after rendering, as is: neither auto-escaping nor ?js_string reaches it, and a French
apostrophe ends the JavaScript string it sits in. The `i18n()` method is evaluated by the template, with the same
locale.

    i18n-script   #i18n{key} in a script: --apply writes ${i18n('key')?js_string?no_esc}

Left alone: FreeMarker tags (their parameters are FreeMarker strings), <#noparse> blocks, scripts typed text/template,
text/html or text/x-….

    i18n_in_scripts.py [--apply] [--json] [--exclude GLOB]... PATH...
"""
import re
import sys

from ftl_scan import SCRIPT, Report, apply_edits, files, line_of, masked, parse_args, read, without_ftl_tags, write

I18N = re.compile(r"#i18n\{([\w.]+)\}")
NOT_JS_TYPE = re.compile(r"type\s*=\s*[\"'](text/template|text/html|text/x-)", re.I)


def scan_file(report, path, apply):
    """Findings of one template; returns True when --apply rewrote it."""
    src = read(path)
    view = masked(src)
    edits = []
    for s in SCRIPT.finditer(view):
        if NOT_JS_TYPE.search(s.group(1)):
            continue
        for i in I18N.finditer(without_ftl_tags(s.group(2))):
            pos = s.start(2) + i.start()
            new = "${i18n('%s')?js_string?no_esc}" % i.group(1)
            report.add(path, line_of(src, pos), "i18n-script", "%s -> %s" % (i.group(0), new))
            edits.append((pos, s.start(2) + i.end(), new))
    if apply and edits:
        write(path, apply_edits(src, edits))
        return True
    return False


def main():
    """Scans the paths, rewrites them with --apply, prints the findings."""
    args = parse_args(__doc__, apply=True)
    report = Report("i18n-in-scripts")
    paths = files(args.paths, args.exclude)
    report.files = len(paths)
    report.changed = sum(scan_file(report, p, args.apply) for p in paths)
    report.emit(args.json)


if __name__ == "__main__":
    sys.exit(main())
