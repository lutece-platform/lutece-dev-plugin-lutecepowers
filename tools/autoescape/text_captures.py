#!/usr/bin/env python3
"""Lists, and with --apply rewrites, the block captures that compute a plain string.

Ported from lutece-core `tools/autoescape/text-captures.py` (branch LUT-33387-macro-design, commit 763a26a18).

`<#assign x>…</#assign>` produces a markup value, not a string: right for a capture holding HTML, refused wherever a
string is expected (#include, ?boolean, ?trim, comparisons) for a capture computing a flag, a code or a path. A
capture whose body only computes text becomes one expression assignment:

    literal text (#i18n{...} included)       ->  'text'
    ${expr}                                  ->  ( expr )?string
    <#if c>A<#elseif d>B<#else>C</#if>       ->  ( c )?then( A, ( d )?then( B, C ) )
    <#list xs as x>A</#list>                 ->  ( xs )?map( x -> A )?join( '' )

joined with + when there are several. ?then and the lambda of ?map are evaluated lazily, as the directives were.

    text-capture         a capture computing text: --apply writes <#assign x = … />
    text-capture-review  a capture without markup that the script cannot convert (a loop variable, <#sep>, a nested
                         directive): convert it by hand

Left alone: a capture holding a tag, an entity or attributes (name="…"), and a capture passed as params (directly or
through a copy): it is markup, its values stay escaped (params_codemod.py turns it into a map).

    text_captures.py [--apply] [--json] [--exclude GLOB]... PATH...
"""
import re
import sys

from ftl_scan import Report, files, line_of, one_line, parse_args, read, write

CAPTURE = re.compile(r"<#(assign|local|global)\s+(\w+)\s*>(.*?)</#\1>", re.S)
TAG = re.compile(r"<(/?)#(\w+)\b((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>")
ENTITY = re.compile(r"&(\w+|#\d+);")
STOP_TAGS = ("sep", "items", "break", "continue", "return", "assign", "local", "global", "include", "import", "nested")


def literal(text):
    """text as a single-quoted FreeMarker string literal."""
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'").replace("\r", "\\r").replace("\n", "\\n") + "'"


def interp_end(body, i):
    """End of the ${...} starting at i, braces balanced, or -1."""
    depth = 0
    for j in range(i + 1, len(body)):
        if body[j] == "{":
            depth += 1
        elif body[j] == "}":
            depth -= 1
            if depth == 0:
                return j + 1
    return -1


def block(body, i, name):
    """For the <#name ...> at i: (end of its closing tag, [(header, content), ...]) split on <#else>/<#elseif> at its
    own depth, or None."""
    depth, parts, head = 0, [], TAG.match(body, i)
    pos, cur_head = head.end(), head.group(3).strip()
    for m in TAG.finditer(body, head.end()):
        closing, tag = m.group(1) == "/", m.group(2)
        if tag in ("if", "list") and not closing:
            depth += 1
        elif tag in ("if", "list") and closing:
            if depth == 0:
                if tag != name:
                    return None
                parts.append((cur_head, body[pos:m.start()]))
                return m.end(), parts
            depth -= 1
        elif depth == 0 and name == "if" and tag in ("else", "elseif"):
            parts.append((cur_head, body[pos:m.start()]))
            cur_head, pos = ("else" if tag == "else" else m.group(3).strip()), m.end()
        elif depth == 0 and tag in STOP_TAGS:
            return None
    return None


def if_expr(parts):
    """The ?then chain of the (condition, content) parts of an <#if>, or None."""
    expr, tail = "''", parts[::-1]
    if tail[0][0] == "else":
        e = expr_of(tail[0][1])
        if e is None:
            return None
        expr, tail = e, tail[1:]
    for cond, content in tail:
        e = expr_of(content)
        if e is None:
            return None
        expr = "( %s )?then( %s, %s )" % (cond, e, expr)
    return expr


def list_expr(parts):
    """The ?map(…)?join('') of the parts of a <#list>, or None when it uses its loop variables."""
    m = re.fullmatch(r"(.+?)\s+as\s+(\w+)", parts[0][0], re.S)
    if not m or len(parts) != 1 or re.search(r"\b%s\?(index|counter|has_next|is_last|is_first|item_)" % m.group(2),
                                             parts[0][1]):
        return None
    e = expr_of(parts[0][1])
    return None if e is None else "( %s )?map( %s -> %s )?join( '' )" % (m.group(1).strip(), m.group(2), e)


def expr_of(body):
    """An expression computing the text of a capture body, or None when the body holds markup."""
    out, i = [], 0
    while i < len(body):
        if body.startswith("${", i):
            j = interp_end(body, i)
            if j < 0:
                return None
            e = body[i + 2:j - 1].strip()
            out.append("( %s )?string" % (e + "''" if e.endswith("!") else e))
            i = j
        elif body.startswith("<#if", i) or body.startswith("<#list", i):
            name = "if" if body.startswith("<#if", i) else "list"
            b = block(body, i, name)
            if b is None:
                return None
            e = if_expr(b[1]) if name == "if" else list_expr(b[1])
            if e is None:
                return None
            out.append(e)
            i = b[0]
        elif body[i] == "<" or ENTITY.match(body, i):
            return None
        else:
            j = i + 1
            while j < len(body) and not body.startswith("${", j) and body[j] != "<" and not ENTITY.match(body, j):
                j += 1
            if re.search(r"#\{", body[i:j]):
                return None
            out.append(literal(body[i:j]))
            i = j
    if not out:
        return "''"
    return out[0] if len(out) == 1 else " + ".join(out)


def convert(body):
    """The expression of a capture body, or None when it holds markup or attributes (it stays a capture)."""
    if re.search(r"</?[a-zA-Z][^>]*>|&\w+;|&#\d+;", re.sub(r"</?#[^>]*>", "", body)):
        return None
    if re.search(r"[\w-]\s*=\s*[\"']", re.sub(r"<#[^>]*>|\$\{[^}]*\}", "", body)):
        return None
    return expr_of(body)


def passed_as_params(src, name):
    """True when the capture name is given to params, directly or through a copy."""
    n = re.escape(name)
    return re.search(r"\bparams\s*=\s*\(?\s*%s\b|<#(assign|local|global)\s+\w+\s*=\s*%s\s*/?>" % (n, n), src) is not None


def scan_file(report, path, apply):
    """Findings of one template; returns True when --apply rewrote it."""
    src = read(path)
    edits = []

    def repl(m):
        """The assignment replacing the capture m, or the capture itself."""
        expr = convert(m.group(3))
        if expr is not None and passed_as_params(src, m.group(2)):
            expr = None
        line = line_of(src, m.start())
        if expr is None:
            if not re.search(r"</?[a-zA-Z][^>]*>|&\w+;", re.sub(r"</?#[^>]*>|\$\{[^}]*\}", "", m.group(3))):
                report.add(path, line, "text-capture-review", one_line(m.group(0), 160))
            return m.group(0)
        new = "<#%s %s = %s />" % (m.group(1), m.group(2), expr)
        report.add(path, line, "text-capture", "%s -> %s" % (one_line(m.group(0), 80), one_line(new, 120)))
        edits.append(m)
        return new

    out = CAPTURE.sub(repl, src)
    if apply and edits:
        write(path, out)
        return True
    return False


def main():
    """Scans the paths, rewrites them with --apply, prints the findings."""
    args = parse_args(__doc__, apply=True)
    report = Report("text-captures")
    paths = files(args.paths, args.exclude)
    report.files = len(paths)
    report.changed = sum(scan_file(report, p, args.apply) for p in paths)
    report.emit(args.json)
    if not args.apply and not args.json and any(f["code"] == "text-capture" for f in report.findings):
        print("nothing written (--apply writes them)")


if __name__ == "__main__":
    sys.exit(main())
