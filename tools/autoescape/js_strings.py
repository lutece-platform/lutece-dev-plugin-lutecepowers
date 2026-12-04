#!/usr/bin/env python3
"""Lists, and with --apply rewrites, the values a <script> element writes inside a JavaScript string literal.

Ported from lutece-core `tools/autoescape/js-strings.py` (branch LUT-33387-macro-design, commit ea6757767).

Inside <script> the browser does not decode HTML entities: auto-escaping corrupts the value (an apostrophe becomes
&#39;) and does not protect it (a backslash or a line break still ends the string). The value of that context is
`${x?js_string?no_esc}`.

    js-string     a value in a quoted JavaScript string: --apply writes ${x?js_string?no_esc}
    js-backtick   a value in a backtick template literal: ?js_string escapes neither ` nor ${, quote the string by hand
    js-code       a value outside any string literal (JavaScript built by the template): ${n?c}, or a quoted string

Left alone: values ending with ?no_esc (owasp_contexts.py reads them), ?c or ?iso…, `navigator.…`, scripts typed
text/template, text/html or text/x-…, FreeMarker tags and <#noparse> blocks.

    js_strings.py [--apply] [--json] [--exclude GLOB]... PATH...
"""
import re
import sys

from ftl_scan import INTERP, SCRIPT, Report, apply_edits, files, line_of, masked, one_line, parse_args, read, \
    without_ftl_tags, write

SAFE_END = re.compile(r"\?(no_esc|c|iso\w*)\s*$")
NOT_JS_TYPE = re.compile(r"type\s*=\s*[\"'](text/template|text/html|text/x-)", re.I)


def quote_state(code):
    """The string delimiter open at the end of code, or None; JavaScript comments are skipped."""
    state, i = None, 0
    while i < len(code):
        c = code[i]
        if state:
            if c == "\\":
                i += 2
                continue
            if c == state:
                state = None
        elif code.startswith("//", i) and (i == 0 or code[i - 1] != ":"):
            end = code.find("\n", i)
            i = len(code) if end < 0 else end
            continue
        elif code.startswith("/*", i):
            end = code.find("*/", i + 2)
            i = len(code) if end < 0 else end + 2
            continue
        elif c in "'\"`":
            state = c
        i += 1
    return state


def escaped(expr):
    """The interpolation body of expr written for a JavaScript string."""
    if expr.endswith("?js_string"):
        return expr + "?no_esc"
    if re.fullmatch(r"[\w.\[\]'\"()]+", expr):
        return expr + "?js_string?no_esc"
    return "( %s )?js_string?no_esc" % expr


def scan_file(report, path, apply):
    """Findings of one template; returns True when --apply rewrote it."""
    src = read(path)
    view = masked(src)
    edits = []
    for s in SCRIPT.finditer(view):
        if NOT_JS_TYPE.search(s.group(1)):
            continue
        body = without_ftl_tags(s.group(2))
        for i in INTERP.finditer(body):
            expr = i.group(1).strip()
            if SAFE_END.search(expr) or expr.startswith("navigator."):
                continue
            pos = s.start(2) + i.start()
            state = quote_state(body[:i.start()])
            if state == "`":
                report.add(path, line_of(src, pos), "js-backtick",
                           "${%s} in a template literal: a quoted string with ?js_string?no_esc" % one_line(expr, 90))
            elif state is None:
                report.add(path, line_of(src, pos), "js-code",
                           "${%s} is JavaScript code: ${n?c} for a number, else a quoted string" % one_line(expr, 90))
            else:
                new = "${%s}" % escaped(expr)
                report.add(path, line_of(src, pos), "js-string", "${%s} -> %s" % (one_line(expr, 90), new))
                edits.append((pos, s.start(2) + i.end(), new))
    if apply and edits:
        write(path, apply_edits(src, edits))
        return True
    return False


def main():
    """Scans the paths, rewrites them with --apply, prints the findings."""
    args = parse_args(__doc__, apply=True)
    report = Report("js-strings")
    paths = files(args.paths, args.exclude)
    report.files = len(paths)
    report.changed = sum(scan_file(report, p, args.apply) for p in paths)
    report.emit(args.json)


if __name__ == "__main__":
    sys.exit(main())
