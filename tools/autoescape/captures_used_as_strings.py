#!/usr/bin/env python3
"""Lists the block captures a template then uses as a string.

Ported from lutece-core `tools/autoescape/captures-used-as-strings.py` (branch LUT-33387-macro-design, commit
ea6757767).

A capture `<#assign x>…</#assign>` is a markup value: printing it is fine; comparing it (`x == 'a'`) or applying a
string built-in to it (`x?trim`, `x?split`, `x?boolean`…) fails at render time.

    capture-string  a capture compared in an <#if>, given a string built-in, or included by name: assign an expression
                    (`<#assign x = …>`, text_captures.py --apply) or compare x?markup_string

    captures_used_as_strings.py [--json] [--exclude GLOB]... PATH...
"""
import re
import sys

from ftl_scan import Report, files, line_of, parse_args, read

CAPTURE = re.compile(r"<#(assign|local|global)\s+(\w+)\s*>")
STRING_BUILTINS = ("trim|length|split|contains|starts_with|ends_with|replace|index_of|last_index_of|matches|"
                   "lower_case|upper_case|cap_first|uncap_first|capitalize|substring|keep_after|keep_before|"
                   "keep_after_last|keep_before_last|remove_beginning|remove_ending|boolean|number|url|js_string|"
                   "json_string|word_list|left_pad|right_pad|chop_linebreaks|truncate")


def patterns(name):
    """(regex, kind) pairs of the string uses of the capture name; kind is 'if', 'any' or 'include'."""
    n = re.escape(name)
    return [
        (r"(?<![\w.?])%s\s*(?:==|!=|=(?!=)|gt\b|lt\b|gte\b|lte\b)\s*[\"'\w]" % n, "if"),
        (r"[\"']\s*(?:==|!=)\s*%s(?![\w?(])" % n, "if"),
        (r"(?<![\w.?])\(?\s*%s\s*(?:!(?:''|\"\")?)?\s*\)?\?(?:%s)\b" % (n, STRING_BUILTINS), "any"),
        (r"<#include\s+[^>]*\$\{%s\}" % n, "include"),
    ]


def enclosing(src, pos):
    """(offset, inside) of the FreeMarker tag or interpolation opened last before pos; inside tells whether pos is
    still within it."""
    tag = max(src.rfind("<#", 0, pos), src.rfind("<@", 0, pos), src.rfind("${", 0, pos))
    if tag < 0:
        return tag, False
    if src.startswith("${", tag):
        return tag, "}" not in src[tag:pos]
    return tag, ">" not in src[tag:pos].replace("->", "").replace("gt", "")


def scan_file(report, path):
    """Findings of one template."""
    src = re.sub(r"<#--.*?-->", lambda m: " " * len(m.group(0)), read(path), flags=re.S)
    for name in sorted({m.group(2) for m in CAPTURE.finditer(src)}):
        for rx, kind in patterns(name):
            for m in re.finditer(rx, src):
                tag, inside = enclosing(src, m.start())
                if kind == "if" and not (inside and re.match(r"<#(if|elseif)\b", src[tag:])):
                    continue
                if kind == "any" and not inside:
                    continue
                report.add(path, line_of(src, m.start()), "capture-string",
                           "capture %s used as a string: %s" % (name, m.group(0)))


def main():
    """Scans the paths and prints the findings."""
    args = parse_args(__doc__)
    report = Report("captures-used-as-strings")
    paths = files(args.paths, args.exclude)
    report.files = len(paths)
    for p in paths:
        scan_file(report, p)
    report.emit(args.json)


if __name__ == "__main__":
    sys.exit(main())
