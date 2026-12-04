"""Shared helpers of the auto-escaping scanners (tools/autoescape/*.py).

The scanners walk FreeMarker templates (`.html`, `.ftl`), find positions on a copy whose FreeMarker comments and
`<#noparse>` blocks are blanked (same length, line breaks kept), and print one line per finding:
`FILE:LINE CODE message`, then `SCAN <scanner> files=N findings=N [changed=N]`. `--json` prints the same as one JSON
object. Scanners that rewrite take `--apply`; without it they write nothing.
"""
import argparse
import fnmatch
import json
import os
import re

INTERP = re.compile(r"\$\{((?:[^{}]|\{[^{}]*\})*)\}")
FTL_TAG = re.compile(r"<[@#](?:[^>\"']|\"[^\"]*\"|'[^']*')*>")
SCRIPT = re.compile(r"(<script\b[^>]*>)(.*?)(</script>)", re.S | re.I)
TEMPLATE_EXT = (".html", ".ftl")


def parse_args(doc, apply=False):
    """Command line of a scanner: directories or files, --json, --exclude GLOB..., and --apply when it rewrites."""
    parser = argparse.ArgumentParser(description=doc.strip().splitlines()[0])
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    parser.add_argument("--exclude", action="append", default=[], metavar="GLOB", help="leave out matching paths")
    if apply:
        parser.add_argument("--apply", action="store_true", help="rewrite the files (default: report only)")
    return parser.parse_args()


def files(paths, excludes=(), ext=TEMPLATE_EXT):
    """Sorted files under paths with one of the extensions, minus the paths an --exclude glob matches."""
    out = []
    for base in paths:
        if os.path.isfile(base):
            found = [base]
        else:
            found = [os.path.join(root, f) for root, _, names in os.walk(base) for f in names]
        out += [p for p in found if p.endswith(ext) and not any(fnmatch.fnmatch(p, g) for g in excludes)]
    return sorted(set(out))


def read(path):
    """Text of a file, line endings kept."""
    with open(path, encoding="utf-8", errors="replace", newline="") as stream:
        return stream.read()


def write(path, text):
    """Writes text to path, line endings kept."""
    with open(path, "w", encoding="utf-8", newline="") as stream:
        stream.write(text)


def blank(text):
    """text with every character but the line breaks turned into a space."""
    return re.sub(r"[^\r\n]", " ", text)


def masked(src, html_comments=False):
    """src with FreeMarker comments and <#noparse> blocks blanked (HTML comments too when asked), offsets unchanged."""
    out = re.sub(r"<#--.*?-->", lambda m: blank(m.group(0)), src, flags=re.S)
    out = re.sub(r"<#noparse>.*?</#noparse>", lambda m: blank(m.group(0)), out, flags=re.S)
    if html_comments:
        out = re.sub(r"<!--.*?-->", lambda m: blank(m.group(0)), out, flags=re.S)
    return out


def without_ftl_tags(text):
    """text with every FreeMarker tag (<#…>, <@…>) replaced by \\x01 characters of the same length."""
    return FTL_TAG.sub(lambda m: re.sub(r"[^\r\n]", "\x01", m.group(0)), text)


def line_of(src, pos):
    """1-based line number of offset pos."""
    return src.count("\n", 0, pos) + 1


def apply_edits(src, edits):
    """src with each (start, end, replacement) applied, the edits not overlapping."""
    out, pos = [], 0
    for start, end, repl in sorted(edits):
        out.append(src[pos:start])
        out.append(repl)
        pos = end
    out.append(src[pos:])
    return "".join(out)


def one_line(text, width=150):
    """text on a single line, cut at width."""
    return re.sub(r"\s+", " ", text).strip()[:width]


class Report:
    """Findings of one scanner run, printed as text lines or JSON."""

    def __init__(self, scanner):
        """An empty report for the scanner named scanner."""
        self.scanner = scanner
        self.findings = []
        self.files = 0
        self.changed = None

    def add(self, path, line, code, message):
        """Records one finding."""
        self.findings.append({"path": path, "line": line, "code": code, "message": one_line(message, 240)})

    def emit(self, as_json):
        """Prints the findings, by file and line, and the SCAN summary line, or the JSON object."""
        self.findings.sort(key=lambda f: (f["path"], f["line"]))
        if as_json:
            data = {"scanner": self.scanner, "files": self.files, "findings": self.findings}
            if self.changed is not None:
                data["changed"] = self.changed
            print(json.dumps(data, indent=1))
            return
        for f in self.findings:
            print("%s:%d %s %s" % (f["path"], f["line"], f["code"], f["message"]))
        tail = "" if self.changed is None else " changed=%d" % self.changed
        print("SCAN %s files=%d findings=%d%s" % (self.scanner, self.files, len(self.findings), tail))
