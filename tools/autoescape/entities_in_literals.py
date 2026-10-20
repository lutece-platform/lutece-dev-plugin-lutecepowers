#!/usr/bin/env python3
"""Lists, and with --apply rewrites, the HTML entities written inside FreeMarker string literals.

Ported from lutece-core `tools/autoescape/entities-in-literals.py` (branch LUT-33387-macro-design, commit ea6757767).

A value printed by ${…} is escaped: a literal 'a&amp;b' passed to a macro comes out as a&amp;amp;b and the browser
shows "&amp;". The literal holds the character, the escaping writes the entity.

    entity-literal  an entity in a literal of a FreeMarker tag: --apply writes the character
                    href='Page.jsp?a=1&amp;b=2' -> href='Page.jsp?a=1&b=2', label='&#8722;' -> label='−'

Left alone: literals outside FreeMarker tags (the HTML text of the template keeps its entities), literals holding a
tag or a directive (template fragments), and literals whose decoded text would hold their own quote.

    entities_in_literals.py [--apply] [--json] [--exclude GLOB]... PATH...
"""
import html
import re
import sys

from ftl_scan import FTL_TAG, Report, apply_edits, files, line_of, masked, parse_args, read, write

LITERAL = re.compile(r"'([^'\\]*)'|\"([^\"\\]*)\"")
ENTITY = re.compile(r"&(#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);")


def decoded(text, quote):
    """text with its entities decoded, or None when it is left alone."""
    if not ENTITY.search(text) or re.search(r"<[#@/a-zA-Z]", text):
        return None
    out = ENTITY.sub(lambda e: html.unescape(e.group(0)), text)
    return None if quote in out else out


def scan_file(report, path, apply):
    """Findings of one template; returns True when --apply rewrote it."""
    src = read(path)
    edits = []
    for tag in FTL_TAG.finditer(masked(src)):
        for lit in LITERAL.finditer(tag.group(0)):
            quote = "'" if lit.group(1) is not None else '"'
            text = lit.group(1) if lit.group(1) is not None else lit.group(2)
            new = decoded(text, quote)
            if new is None:
                continue
            start = tag.start() + lit.start()
            found = sorted(set(e.group(0) for e in ENTITY.finditer(text)))
            report.add(path, line_of(src, start), "entity-literal", "%s in %s%s%s: write the character" % (
                " ".join(found), quote, text[:70], quote))
            edits.append((start, tag.start() + lit.end(), quote + new + quote))
    if apply and edits:
        write(path, apply_edits(src, edits))
        return True
    return False


def main():
    """Scans the paths, rewrites them with --apply, prints the findings."""
    args = parse_args(__doc__, apply=True)
    report = Report("entities-in-literals")
    paths = files(args.paths, args.exclude)
    report.files = len(paths)
    report.changed = sum(scan_file(report, p, args.apply) for p in paths)
    report.emit(args.json)


if __name__ == "__main__":
    sys.exit(main())
