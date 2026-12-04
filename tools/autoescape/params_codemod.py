#!/usr/bin/env python3
"""Rewrites the HTML attributes passed to FreeMarker macros as a `params` map.

Every `<@macro …>` call that carries `params=` or `attrs=` is read: an `attrs={…}` map, a `params='…'` string of HTML
attributes, or a `params=var` that names an `<#assign>`/`<#local>` capture or string of the same file becomes one
`params={"name": value, …}` map. A key the macro declares as a parameter (read from the `<#macro>` definitions under
`--macros` and the input files) moves to that named argument when the call does not set it already; `class` joins the
`class` argument. Names outside the allow list, event handlers, URL attributes, `style`, dynamic names, directives,
markup and string concatenations are refused: the call is left as it is and reported with a suggestion.
`params=params` and variables built elsewhere are left and reported as INFO. Text outside a converted call is never
touched; line endings are kept; a second run changes nothing. The allow list is the one of lutece-core's
HtmlAttributesMethod (NAMES_ALLOWED, NAME_ARIA, NAME_DATA, DATA_REFUSED; commit 8f529b4b1 of LUT-33387), where `class`
is refused: a `class` key always goes to the macro's class argument (`classExtra` when `class` is already given), or
is refused.
`--check-guards` also reports what the core guard test (FreeMarkerAutoEscapeTest, EVENT_HANDLER and JAVASCRIPT_URL)
would refuse once FreeMarker comments and `<#if>`/`<#elseif>` tags are removed.

    params_codemod.py [--dry-run | --apply] [--apply-style-classes] [--check-guards] [--json] [--macros DIR]...
                      [--exclude GLOB]... PATH...

Expressions that only combine maps (`params + {…}`, `c?then({…}, {})`, `(p!{}) + {…}`) are valid and reported as
INFO. Sub-parameters a macro declares as maps (`titleParams={}`) get the same conversion at the call, without moves.
`addons` and `tab`, macro options and no HTML attribute, are removed with a WARN. A map kept on a macro that declares
no `params` (`@code`) is a WARN: `deprecated...` swallows it.
"""
import bisect
import argparse
import difflib
import fnmatch
import html
import json
import os
import re
import sys

ALLOWED = {
    "title", "name", "value", "id", "role", "tabindex", "hidden", "accesskey", "lang", "dir", "translate",
    "spellcheck", "draggable", "autocomplete", "autofocus", "autocapitalize", "inputmode", "enterkeyhint",
    "placeholder", "pattern", "required", "readonly", "disabled", "multiple", "min", "max", "step", "minlength",
    "maxlength", "size", "list", "accept", "accept-charset", "enctype", "method", "novalidate", "formnovalidate",
    "target", "rel", "download", "alt", "width", "height", "loading", "decoding", "colspan", "rowspan", "scope",
    "headers", "form", "open", "wrap", "rows", "cols", "selected", "checked", "alpha", "colorspace", "datetime",
    "contenteditable",
}
MISPLACED_OPTIONS = {"addons", "tab"}
ALTERNATES = {"title": "tooltip"}
NUMBER = re.compile(r"-?[0-9]+(\.[0-9]+)?$")
SUB_PARAMS = re.compile(r"[A-Za-z_][A-Za-z0-9_]*Params$|additionalParameters$")
NAME_SYNTAX = re.compile(r"[A-Za-z_][-A-Za-z0-9_.]*$")
ARIA = re.compile(r"aria-[a-z]+$")
DATA = re.compile(r"data-[a-z0-9]+(-[a-z0-9]+)*$")
DATA_DENIED = {"data-bs-sanitize", "data-bs-allow-list"}
URL_ATTRS = {"href", "src", "srcset", "action", "formaction", "poster", "background", "xlink:href", "ping", "srcdoc"}
STYLE_CLASSES = {
    "margin-top:1rem": "mt-3",
    "display:none": "d-none",
    "display:flex": "d-flex",
    "justify-content:space-between": "justify-content-between",
    "justify-content:flex-end": "justify-content-end",
    "align-items:start": "align-items-start",
    "align-items:center": "align-items-center",
    "text-align:right": "text-end",
    "display:inline-block": "d-inline-block",
    "margin-right:0.2rem": "me-1",
    "gap:8px": "gap-2",
}
SUGGEST = {
    "event-handler": "plugin JS with addEventListener",
    "url": "use the macro dedicated parameter (safeUrl)",
    "style": "theme or plugin CSS class",
    "style-dynamic": "dedicated macro parameter (cssUrl or validated value)",
    "not-allowed": "macro option misplaced in params, or typo",
    "dynamic-name": "write the attribute name literally, one key per attribute",
    "directive": "build the map with a conditional value instead of a directive",
    "markup": "params holds attributes only; move the markup out of the call",
    "unclosed-quote": "close the quote",
    "concatenation": "build a map; put the data in the values, not in an attribute string",
    "no-esc": "drop ?no_esc; the map values are escaped",
    "expression": "build a map; put the data in the values, not in an attribute string",
    "duplicate-key": "keep one value per attribute",
    "assigned-twice": "assign the attributes once, or write the map in the call",
    "dynamic-key": "write the key literally",
    "raw-string": "write a normal string or a map",
    "no-class-param": "wrap the call or add a class parameter to the macro",
    "conditional": "the attributes are set under a condition or after the call; write the map with conditional values",
    "duplicate-param": "duplicate of a macro parameter: keep one, the macro writes this attribute itself",
}
BLOCKS = {"if", "list", "items", "switch", "attempt", "compress", "escape", "noescape", "autoesc", "noautoesc",
          "outputformat", "macro", "function"}
BRANCHES = {"else", "elseif", "recover", "case", "default"}
DIRECTIVE = re.compile(r"<(/?)#([A-Za-z]+)")
ENTITY = re.compile(r"&(#[0-9]+|#[xX][0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")
URL_DATA = re.compile(r"data-.*(url|href|src|action)$")
HANDLER_ACTIONS = [
    (re.compile(r"history\.(back|go)\b"), 'data-lutece-action="back"'),
    (re.compile(r"window\.close\b|\bself\.close\b"), 'data-lutece-action="close"'),
    (re.compile(r"parentElement\.style\.display\s*=\s*['\"]?none"), 'data-lutece-action="hide-parent"'),
    (re.compile(r"\.form\.submit\s*\(|\bsubmit\s*\(\s*\)"), 'data-lutece-action="submit"'),
    (re.compile(r"\bconfirm\s*\("), 'data-lutece-confirm="<message>"'),
]
GUARDS = [
    ("EVENT_HANDLER", re.compile(r"""(?i)(?<![\w.-])on[a-z]+\s*=\s*["'\\]|['"]on[a-z]+['"]\s*:\s*['"]""")),
    ("JAVASCRIPT_URL", re.compile(r"(?i)javascript\s*:")),
]
NOT_WRITTEN = re.compile(r"(?s)<#--.*?-->|<#(?:if|elseif)\b[^>]*>")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ARG_START = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)")
CALL = re.compile(r"<@([A-Za-z_][A-Za-z0-9_.]*)")
MACRO_DEF = re.compile(r"<#macro\s+([A-Za-z_][A-Za-z0-9_]*)")
FM_COMMENT = re.compile(r"<#--.*?-->", re.S)
SIMPLE_EXPR = re.compile(r"[A-Za-z_][A-Za-z0-9_.]*$")
VAR_LIKE = re.compile(r"""\(?\s*([A-Za-z_][A-Za-z0-9_.]*)\s*(!\s*(''|"")?)?\s*\)?$""")
FM_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "b": "\b", "f": "\f", "l": "<", "g": ">", "a": "&"}


class Refusal(Exception):
    """A reason the call cannot be converted: code, attribute name and optional suggestion."""

    def __init__(self, code, name="-", suggestion=None):
        super().__init__(code)
        self.code = code
        self.name = name
        self.suggestion = suggestion or SUGGEST.get(code, "")


class MultiRefusal(Exception):
    """Several refusals for one call."""

    def __init__(self, items):
        super().__init__("refused")
        self.items = items


def decode_entities(text):
    """text with its HTML character references that end with a semicolon decoded."""
    return ENTITY.sub(lambda m: html.unescape(m.group(0)), text)


def skip_string(t, i):
    """Index just past the FreeMarker string literal opening at t[i], or -1 when it is not closed."""
    q = t[i]
    j = i + 1
    while j < len(t):
        c = t[j]
        if c == "\\":
            j += 2
            continue
        if c == q:
            return j + 1
        j += 1
    return -1


def match_close(t, i, stop):
    """Index of the first character of `stop` found at depth 0 from t[i], skipping strings and brackets, or -1."""
    depth = 0
    j = i
    while j < len(t):
        c = t[j]
        if c in "\"'":
            j = skip_string(t, j)
            if j < 0:
                return -1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0 and c in stop:
                return j
            depth -= 1
        elif depth == 0 and c in stop:
            return j
        j += 1
    return -1


def interp_end(s, i):
    """Index just past the `${…}` interpolation opening at s[i], or -1."""
    j = match_close(s, i + 2, "}")
    return -1 if j < 0 else j + 1


def fm_unescape(body):
    """The text of a FreeMarker string literal body, escapes resolved, `${…}` interpolations kept verbatim."""
    out = []
    i = 0
    while i < len(body):
        c = body[i]
        if body.startswith("${", i):
            e = interp_end(body, i)
            if e < 0:
                raise Refusal("unclosed-quote")
            out.append(body[i:e])
            i = e
            continue
        if c == "\\" and i + 1 < len(body):
            n = body[i + 1]
            if n == "x":
                m = re.match(r"[0-9A-Fa-f]{1,4}", body[i + 2:])
                out.append(chr(int(m.group(0), 16)) if m else "x")
                i += 2 + (len(m.group(0)) if m else 0)
                continue
            out.append(FM_ESCAPES.get(n, n))
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def split_parts(s):
    """[('t', text) | ('e', expression)] for a value with `${…}` interpolations."""
    parts = []
    i = 0
    while i < len(s):
        k = s.find("${", i)
        if k < 0:
            parts.append(("t", s[i:]))
            break
        if k > i:
            parts.append(("t", s[i:k]))
        e = interp_end(s, k)
        if e < 0:
            raise Refusal("unclosed-quote")
        parts.append(("e", s[k + 2:e - 1].strip()))
        i = e
    return [p for p in parts if p[0] == "e" or p[1]]


def fm_literal(parts):
    """A FreeMarker string literal for text and interpolation parts, entities in the text decoded."""
    exprs = [p[1] for p in parts if p[0] == "e"]
    dq = any('"' in e for e in exprs)
    if dq and any("'" in e for e in exprs):
        raise Refusal("expression")
    q = "'" if dq else '"'
    out = []
    for kind, v in parts:
        if kind == "e":
            out.append("${" + v + "}")
        else:
            text = decode_entities(v).replace("\\", "\\\\").replace(q, "\\" + q).replace("#{", "#\\{")
            out.append(text)
    return q + "".join(out) + q


def entry_from_parts(name, parts):
    """An entry {name, expr, static, boolean} built from an HTML attribute value."""
    if parts is True:
        return {"name": name, "expr": "true", "static": None, "boolean": True}
    for kind, v in parts:
        if kind == "e" and "?no_esc" in v.replace(" ", ""):
            raise Refusal("no-esc", name)
    exprs = [p for p in parts if p[0] == "e"]
    if not exprs:
        text = decode_entities("".join(v for _, v in parts))
        return {"name": name, "expr": fm_literal(parts), "static": text, "boolean": False}
    if len(parts) == 1:
        e = exprs[0][1]
        return {"name": name, "expr": e if SIMPLE_EXPR.match(e) else "(" + e + ")", "static": None, "boolean": False}
    return {"name": name, "expr": fm_literal(parts), "static": None, "boolean": False}


def parse_attrs(s):
    """Entries for an HTML attribute string; Refusal for directives, markup, dynamic names or unclosed quotes."""
    if re.search(r"</?[#@]", s):
        raise Refusal("directive")
    entries = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c.isspace():
            i += 1
            continue
        if c in "<>":
            raise Refusal("markup")
        if c in "\"'=/":
            raise Refusal("unclosed-quote" if c in "\"'" else "markup")
        j = i
        while j < n and not s[j].isspace() and s[j] not in "=<>\"'/":
            if s.startswith("${", j):
                e = interp_end(s, j)
                if e < 0:
                    raise Refusal("unclosed-quote")
                j = e
                continue
            j += 1
        name = s[i:j]
        if "${" in name or "#{" in name:
            raise Refusal("dynamic-name", name)
        k = j
        while k < n and s[k].isspace():
            k += 1
        if k < n and s[k] == "=":
            k += 1
            while k < n and s[k].isspace():
                k += 1
            if k >= n:
                raise Refusal("unclosed-quote", name)
            if s[k] in "\"'":
                q = s[k]
                m = k + 1
                while m < n and s[m] != q:
                    if s.startswith("${", m):
                        e = interp_end(s, m)
                        if e < 0:
                            raise Refusal("unclosed-quote", name)
                        m = e
                        continue
                    m += 1
                if m >= n:
                    raise Refusal("unclosed-quote", name)
                value = s[k + 1:m]
                i = m + 1
            else:
                m = k
                while m < n and not s[m].isspace():
                    if s[m] in "<>\"'":
                        raise Refusal("markup", name)
                    if s.startswith("${", m):
                        e = interp_end(s, m)
                        if e < 0:
                            raise Refusal("unclosed-quote", name)
                        m = e
                        continue
                    m += 1
                value = s[k:m]
                i = m
            entries.append(entry_from_parts(name, split_parts(value)))
        else:
            entries.append(entry_from_parts(name, True))
            i = j
    return entries


def parse_hash(text):
    """Entries for a FreeMarker hash literal `{…}`; Refusal for a dynamic key."""
    entries = []
    i = 1
    end = len(text) - 1
    while i < end:
        while i < end and (text[i].isspace() or text[i] == ","):
            i += 1
        if i >= end:
            break
        if text[i] not in "\"'":
            raise Refusal("dynamic-key", text[i:i + 20].split(":")[0].strip())
        k = skip_string(text, i)
        if k < 0:
            raise Refusal("unclosed-quote")
        key = fm_unescape(text[i + 1:k - 1])
        if "${" in key:
            raise Refusal("dynamic-name", key)
        colon = text.find(":", k)
        if colon < 0:
            raise Refusal("expression", key)
        v_end = match_close(text, colon + 1, ",}")
        if v_end < 0:
            v_end = end
        expr = text[colon + 1:v_end].strip()
        if "?no_esc" in expr.replace(" ", ""):
            raise Refusal("no-esc", key)
        static = None
        if expr[:1] in "\"'" and skip_string(expr, 0) == len(expr):
            body = fm_unescape(expr[1:-1])
            if "${" not in body:
                static = body
        entries.append({"name": key, "expr": expr, "static": static, "boolean": expr == "true"})
        i = v_end
    return entries


def tag_end(t, i):
    """Index of the `>` that closes the macro call whose arguments start at t[i], or -1."""
    return match_close(t, i, ">")


def split_args(t, start, end):
    """[{name, start, vstart, vend}] for the named arguments of a call between start and end."""
    starts = []
    depth = 0
    j = start
    while j < end:
        c = t[j]
        if c in "\"'":
            k = skip_string(t, j)
            j = end if k < 0 or k > end else k
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == ";" and depth == 0:
            end = j
            break
        elif depth == 0 and (t[j - 1].isspace() or t[j - 1] == ",") and (c.isalpha() or c == "_"):
            m = ARG_START.match(t, j)
            if m and m.end() <= end:
                starts.append((m.group(1), j, m.end()))
                j = m.end()
                continue
        j += 1
    args = []
    for n, (name, s, v) in enumerate(starts):
        stop = starts[n + 1][1] if n + 1 < len(starts) else end
        vs = v
        while vs < stop and t[vs].isspace():
            vs += 1
        ve = stop
        while ve > vs and (t[ve - 1].isspace() or t[ve - 1] == ","):
            ve -= 1
        if n + 1 == len(starts) and ve > vs and t[ve - 1] == "/" and ve == end:
            ve -= 1
            while ve > vs and t[ve - 1].isspace():
                ve -= 1
        args.append({"name": name, "start": s, "vstart": vs, "vend": ve})
    return args


def macro_params(header):
    """{lower name: (name, kind)} for a `<#macro name …>` header; kind is bool, str, num, map or other."""
    m = MACRO_DEF.match(header)
    body = header[m.end():]
    args = split_args(" " + body, 0, len(body) + 1)
    out = {}
    first = args[0]["start"] if args else len(body) + 1
    for name in IDENT.findall((" " + body)[:first]):
        out[name.lower()] = (name, "str")
    for a in args:
        v = (" " + body)[a["vstart"]:a["vend"]].strip()
        kind = ("bool" if v in ("true", "false") else "str" if v[:1] in "\"'" else "num" if NUMBER.match(v)
                else "map" if v.startswith("{") else "other")
        out[a["name"].lower()] = (a["name"], kind)
    return out


def scope_of(path):
    """admin, skin or None from a template path."""
    p = path.replace("\\", "/")
    if "/admin/" in p:
        return "admin"
    if "/skin/" in p:
        return "skin"
    return None


def read_text(path):
    """(text, encoding) of a file, its line endings untouched."""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


PARAMS_WRITE = re.compile(r"htmlAttributes\([^)]*\bparams\b|(?<![\w.])params\s*=\s*params\b|\$\{\s*params\b")
CLASS_USE = re.compile(r"(?:=\s*|\$\{\s*|\+\s*|\(\s*)class(?![\w-])")
MARKUP_MASK = re.compile(r"</?[#@][^>]*>|\$\{[^}]*\}")


def class_with_params(body):
    """True when every element that receives params also gets the class argument, None without a params write."""
    masked = MARKUP_MASK.sub(lambda x: " " * len(x.group(0)), body)
    names = {"class"}
    for _ in range(3):
        for d in re.finditer(r"<#(?:local|assign)\s+([A-Za-z_]\w*)\s*(=[^>]*>|>(.*?)</#(?:local|assign)\s*>)", body, re.S):
            if any(re.search(r"(?<![\w.-])" + re.escape(n) + r"(?![\w-])", d.group(2)) for n in names):
                names.add(d.group(1))
    use = re.compile(r"(?:=\s*|\$\{\s*|\+\s*|\(\s*)(?:" + "|".join(re.escape(n) for n in names) + r")(?![\w-])")
    found = None
    for m in PARAMS_WRITE.finditer(body):
        pos = m.start()
        call = None
        for c in re.finditer(r"<@[A-Za-z_][\w.]*", body[:pos]):
            e = tag_end(body, c.end())
            if e >= pos:
                call = (c.start(), e + 1)
        if call and not (masked.rfind("<", 0, call[0]) > masked.rfind(">", 0, call[0])):
            tag = body[call[0]:call[1]]
        else:
            at = call[0] if call else pos
            start = masked.rfind("<", 0, at)
            if start < 0 or masked.rfind(">", 0, at) > start:
                continue
            end = masked.find(">", at)
            tag = body[start:end + 1 if end >= 0 else len(body)]
        if not use.search(tag):
            return False
        found = True
    return found


def index_macros(paths):
    """{macro name: [(path, params, class with params)]} for every `<#macro>` in the given files."""
    idx = {}
    for p in paths:
        t, _ = read_text(p)
        t = mask_comments(t)
        for m in MACRO_DEF.finditer(t):
            e = tag_end(t, m.end())
            if e < 0:
                continue
            close = t.find("</#macro>", e)
            body = t[e + 1:close if close >= 0 else len(t)]
            idx.setdefault(m.group(1), []).append((p, macro_params(t[m.start():e]), class_with_params(body)))
    return idx


def chosen_defs(idx, macro, path):
    """The definitions of a macro that apply to a call in path: those of its scope (admin, skin), else all."""
    defs = idx.get(macro.split(".")[-1]) or []
    sc = scope_of(path)
    return [d for d in defs if sc and scope_of(d[0]) == sc] or defs


def dedicated(idx, macro, path):
    """{lower name: (name, kind)} the macro surely declares for a call in path, or None when it is unknown."""
    chosen = chosen_defs(idx, macro, path)
    if not chosen:
        return None
    keys = set(chosen[0][1])
    for d in chosen[1:]:
        keys &= set(d[1])
    return {k: chosen[0][1][k] for k in keys if k not in ("params", "attrs", "deprecated")}


def class_on_params(idx, macro, path):
    """True when every definition writes its class argument on the element that receives params."""
    chosen = chosen_defs(idx, macro, path)
    return bool(chosen) and all(d[2] for d in chosen)


def without_params(idx, macro, path):
    """True when the macro is known and none of its definitions declares params or attrs."""
    chosen = chosen_defs(idx, macro, path)
    return bool(chosen) and not any("params" in d[1] or "attrs" in d[1] for d in chosen)


def list_templates(paths, excludes=()):
    """Every .html and .ftl file under the given files and directories, sorted, minus the excluded globs."""
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
            continue
        for root, _, files in os.walk(p):
            out.extend(os.path.join(root, f) for f in files if f.endswith((".html", ".ftl")))
    return sorted(f for f in set(out) if not any(fnmatch.fnmatch(f.replace(os.sep, "/"), g) for g in excludes))


def macro_spans(t):
    """[(start, end, params)] of the `<#macro>` bodies of a template."""
    spans = []
    for m in MACRO_DEF.finditer(t):
        e = tag_end(t, m.end())
        if e < 0:
            continue
        close = t.find("</#macro>", e)
        spans.append((m.start(), close if close >= 0 else len(t), macro_params(t[m.start():e])))
    return spans


def definitions(t, var):
    """[(kind, start, end, content)] of the assignments of var: capture, string or expression."""
    out = []
    for m in re.finditer(r"<#(assign|local|global)\s+" + re.escape(var) + r"\s*>", t):
        close = re.compile(r"</#" + m.group(1) + r"\s*>").search(t, m.end())
        if close:
            out.append(("capture", m.start(), close.end(), t[m.end():close.start()]))
    for m in re.finditer(r"<#(?:assign|local|global)\b", t):
        e = tag_end(t, m.end())
        if e < 0:
            continue
        for a in split_args(t, m.end(), e):
            if a["name"] != var:
                continue
            v = t[a["vstart"]:a["vend"]]
            if v[:1] in "\"'" and skip_string(v, 0) == len(v):
                out.append(("string", m.start(), e + 1, v))
            else:
                out.append(("expression", m.start(), e + 1, v))
    return out


def stack_at(t, pos):
    """[(start, directive, branch)] of the FreeMarker blocks open at pos."""
    stack = []
    for m in DIRECTIVE.finditer(t, 0, pos):
        name = m.group(2)
        if m.group(1):
            for k in range(len(stack) - 1, -1, -1):
                if stack[k][1] == name:
                    del stack[k:]
                    break
        elif name in BLOCKS:
            stack.append([m.start(), name, 0])
        elif name in BRANCHES and stack:
            stack[-1][2] += 1
    return [tuple(x) for x in stack]


def scoped_defs(t, var, pos, spans):
    """The definitions of var in the scope of pos, or parameter or external."""
    inside = [s for s in spans if s[0] <= pos < s[1]]
    defs = definitions(t, var)
    if inside:
        s = inside[0]
        local = [d for d in defs if s[0] <= d[1] < s[1]]
        glob = [d for d in defs if not any(x[0] <= d[1] < x[1] for x in spans)]
        if not local and var.lower() in s[2]:
            return "parameter"
        defs = local or glob
    else:
        defs = [d for d in defs if not any(x[0] <= d[1] < x[1] for x in spans)]
    if not defs:
        return "external"
    return defs


def resolve_var(t, var, pos, spans):
    """('capture'|'string'|'expression', start, end, content) for var in the scope of pos, or a kind string."""
    defs = scoped_defs(t, var, pos, spans)
    if isinstance(defs, str):
        return defs
    inside = [s for s in spans if s[0] <= pos < s[1]]
    if all(d[0] == "expression" and is_map_expr(d[3]) for d in defs):
        return "map"
    if len(defs) > 1:
        return "assigned-twice"
    d = defs[0]
    ds = stack_at(t, d[1])
    if ds != stack_at(t, pos)[:len(ds)] or (d[1] > pos and (ds or not inside)):
        return "conditional"
    return d


def literal_entries(value):
    """Entries for a `params='…'` string literal value, or Refusal."""
    if value[:1] == "r":
        raise Refusal("raw-string")
    k = skip_string(value, 0)
    if k < 0:
        raise Refusal("unclosed-quote")
    rest = value[k:].strip()
    if rest:
        if rest.replace(" ", "").startswith("?no_esc"):
            raise Refusal("no-esc")
        raise Refusal("concatenation" if "+" in rest else "expression")
    return parse_attrs(fm_unescape(value[1:k - 1]))


def top_level(v, chars):
    """[(index, char)] of the given characters found in v outside strings and brackets."""
    out = []
    depth = 0
    i = 0
    while i < len(v):
        c = v[i]
        if c in "\"'":
            k = skip_string(v, i)
            if k < 0:
                return out
            i = k
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif depth == 0 and c in chars:
            out.append((i, c))
        i += 1
    return out


def map_operand(p):
    """map, var or None for one operand of a `+` expression."""
    p = p.strip()
    if p.startswith("(") and match_close(p, 1, ")") == len(p) - 1:
        inner = p[1:-1].strip()
        return "map" if is_map_expr(inner) else "var" if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*!?", inner) else None
    if p.startswith("{") and match_close(p, 1, "}") == len(p) - 1:
        return "map"
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*\s*!\s*\{\s*\}", p):
        return "map"
    m = re.search(r"\?then\s*\(", p)
    if m and p.endswith(")") and match_close(p, m.end(), ")") == len(p) - 1:
        cuts = [i for i, _ in top_level(p[m.end():-1], ",")]
        if len(cuts) == 1:
            body = p[m.end():-1]
            if all(is_map_expr(x) for x in (body[:cuts[0]], body[cuts[0] + 1:])):
                return "map"
        return None
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*!?", p):
        return "var"
    return None


def is_map_expr(v):
    """True when v only combines maps: literals, `?then` of maps, `x!{}`, `+` between maps and variables."""
    v = v.strip()
    if not v:
        return False
    cuts = [i for i, _ in top_level(v, "+")]
    bounds = [-1] + cuts + [len(v)]
    kinds = [map_operand(v[bounds[k] + 1:bounds[k + 1]]) for k in range(len(bounds) - 1)]
    return None not in kinds and "map" in kinds


def value_kind(value):
    """map, string, var, passed, map-expr or expression for an argument value."""
    if value.startswith("{") and match_close(value, 1, "}") == len(value) - 1:
        return "map"
    if value[:1] in "\"'" or (value[:1] == "r" and value[1:2] in "\"'"):
        return "string"
    if IDENT.fullmatch(value):
        return "var"
    if VAR_LIKE.match(value):
        return "passed"
    if is_map_expr(value):
        return "map-expr"
    return "expression"


def style_classes(entry):
    """(classes, unmapped declarations) for a static style value."""
    classes = []
    missing = []
    for decl in entry["static"].split(";"):
        d = re.sub(r"\s+", "", decl).lower()
        if not d:
            continue
        if d in STYLE_CLASSES:
            classes.append(STYLE_CLASSES[d])
        else:
            missing.append(d)
    return classes, missing


def handler_suggestion(name, entry):
    """The lutece-actions.js replacement of an event handler, or the plugin JS."""
    code = entry["static"] if entry["static"] is not None else entry["expr"]
    for pattern, action in HANDLER_ACTIONS:
        if pattern.search(code):
            return "use " + action
    if name == "onerror":
        return 'use data-lutece-fallback-src="<url>" for an image fallback'
    return SUGGEST["event-handler"]


def classify(entries, macro_args, call_args, apply_style, class_same=True):
    """(kept entries, moved [(arg, expr)], extra classes, warnings) or Refusal for the first refused entry."""
    seen = set()
    kept, moved, classes, warns, refusals = [], [], [], [], []
    for e in entries:
        low = e["name"].lower()
        if low in seen:
            refusals.append(Refusal("duplicate-key", e["name"]))
            continue
        seen.add(low)
        if low in MISPLACED_OPTIONS:
            warns.append(e["name"] + ": macro option misplaced in params, not an HTML attribute, removed")
            continue
        if low.startswith("on"):
            refusals.append(Refusal("event-handler", e["name"], handler_suggestion(low, e)))
            continue
        if low in URL_ATTRS:
            refusals.append(Refusal("url", e["name"]))
            continue
        if low == "style":
            if e["static"] is None:
                refusals.append(Refusal("style-dynamic", e["name"]))
                continue
            cls, missing = style_classes(e)
            if apply_style and not missing and cls:
                if macro_args is None or "class" not in macro_args:
                    refusals.append(Refusal("no-class-param", e["name"]))
                elif not class_same:
                    others = sorted(v[0] for k, v in macro_args.items() if k.endswith("class") and k != "class")
                    refusals.append(Refusal("style", e["name"], "class " + " ".join(cls) + " goes on another element"
                                            " than params: " + ("use " + " or ".join(others) + "='" + " ".join(cls)
                                                                + "' if it styles that element" if others else
                                                                "wrap the call in an element that takes the class")))
                else:
                    classes.extend(cls)
                continue
            hint = (["class " + " ".join(cls) + ("" if missing else " (--apply-style-classes)")] if cls else []) + (
                ["theme or plugin CSS class for " + ", ".join(missing)] if missing else [])
            refusals.append(Refusal("style", e["name"], "; ".join(hint) or SUGGEST["style"]))
            continue
        if low == "class":
            others = sorted(v[0] for k, v in (macro_args or {}).items() if k.endswith("class") and k != "class"
                            and k != "classextra")
            if macro_args is not None and "class" in macro_args and class_same:
                classes.append(e["static"] if e["static"] is not None else ("e", e["expr"]))
            elif macro_args and "class" in macro_args:
                refusals.append(Refusal("class-elsewhere", e["name"], "the macro writes class on another element than "
                                        "params: " + ("use " + " or ".join(others) + " if it styles that element"
                                                      if others else "wrap the call in an element that takes it")))
            elif others:
                refusals.append(Refusal("class-elsewhere", e["name"], "use " + " or ".join(others)
                                        + " if it styles that element"))
            else:
                refusals.append(Refusal("no-class-param", e["name"]))
            continue
        allowed = NAME_SYNTAX.match(e["name"]) and (
            low in ALLOWED or ARIA.match(low) or DATA.match(low) and low not in DATA_DENIED)
        if not allowed:
            if macro_args and low in macro_args:
                s = "use the macro parameter " + macro_args[low][0] + "=…"
            else:
                close = difflib.get_close_matches(low, sorted(ALLOWED) + ["aria-hidden", "aria-label"], 1, 0.8)
                s = SUGGEST["not-allowed"] + ("; did you mean " + close[0] + "?" if close else "")
            refusals.append(Refusal("not-allowed", e["name"], s))
            continue
        if URL_DATA.match(low):
            warns.append(e["name"] + ": URL in a data attribute, validate it where the script reads it")
        if macro_args and low in macro_args:
            pname, kind = macro_args[low]
            if pname.lower() in call_args:
                alt = ALTERNATES.get(low)
                if alt and alt in macro_args and alt not in call_args:
                    sug = "use " + macro_args[alt][0] + "=… for the attribute, or keep one"
                else:
                    sug = SUGGEST["duplicate-param"]
                refusals.append(Refusal("duplicate-param", e["name"], sug))
                continue
            expr = e["expr"]
            if kind == "bool":
                if e["boolean"] or e["static"] is not None:
                    expr = "true"
                elif expr != "false":
                    warns.append(e["name"] + ": dynamic value for a boolean parameter, kept in params")
                    kept.append(e)
                    continue
            elif kind == "num":
                text = (e["static"] if e["static"] is not None else e["expr"]).strip()
                if not NUMBER.match(text):
                    warns.append(e["name"] + ": not a number for the numeric parameter " + pname + ", kept in params")
                    kept.append(e)
                    continue
                expr = text
            elif kind == "map" or kind == "str" and e["boolean"]:
                kept.append(e)
                continue
            moved.append((pname, expr))
            continue
        kept.append(e)
    if refusals:
        raise MultiRefusal(refusals)
    return kept, moved, classes, warns


def render_map(entries):
    """The `{"name": expr, …}` text of a params map."""
    return "{" + ", ".join('"' + e["name"].replace("\\", "\\\\").replace('"', '\\"') + '": ' + e["expr"]
                           for e in entries) + "}"


def class_edit(t, arg, classes):
    """(start, end, text) that adds classes to an existing class argument."""
    static = " ".join(c for c in classes if isinstance(c, str))
    exprs = [c[1] for c in classes if not isinstance(c, str)]
    v = t[arg["vstart"]:arg["vend"]]
    if v[:1] in "\"'" and skip_string(v, 0) == len(v) and not exprs:
        q = v[0]
        body = v[1:-1]
        add = static.replace("\\", "\\\\").replace(q, "\\" + q)
        return arg["vstart"], arg["vend"], q + body + (" " if body.strip() else "") + add + q
    parts = [("t", " " + static)] if static else []
    for e in exprs:
        parts += [("t", " "), ("e", e)]
    base = v if SIMPLE_EXPR.match(v) or v[:1] in "\"'" else "(" + v + ")"
    return arg["vstart"], arg["vend"], base + " + " + fm_literal(parts)


def new_class_value(classes):
    """The value of a new class argument made of classes."""
    static = " ".join(c for c in classes if isinstance(c, str))
    exprs = [c[1] for c in classes if not isinstance(c, str)]
    if not exprs:
        return '"' + static.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if not static and len(exprs) == 1:
        return exprs[0]
    parts = ([("t", static)] if static else [])
    for e in exprs:
        parts += ([("t", " ")] if parts else []) + [("e", e)]
    return fm_literal(parts)


def removal_start(t, s):
    """Start of an argument with the whitespace before it."""
    while s > 0 and t[s - 1] in " \t\r\n":
        s -= 1
    return s


def line_of(t, pos):
    """1-based line number of pos."""
    return t.count("\n", 0, pos) + 1


def expression_reason(v):
    """The refusal code of an argument value that is neither a map nor a string of attributes."""
    return "no-esc" if "?no_esc" in v.replace(" ", "") else "concatenation" if "+" in v else "expression"


def rewrite_defs(t, var, pos, spans):
    """[(start, end, text)] that turn every assignment of var into a map, or None when var is read another way."""
    defs = scoped_defs(t, var, pos, spans)
    if isinstance(defs, str):
        return None
    for m in re.finditer(r"(?<![\w.$\"'-])" + re.escape(var) + r"(?![\w-])(?!\s*=(?!=))", t):
        if any(d[1] <= m.start() < d[2] for d in defs):
            continue
        if not re.search(r"(?<![\w.])(?:params|[A-Za-z_][A-Za-z0-9_]*Params|additionalParameters)\s*=\s*$",
                         t[max(0, m.start() - 80):m.start()]):
            return None
    out = []
    for kind, ds, de, content in defs:
        directive = re.match(r"<#(assign|local|global)", t[ds:]).group(1)
        if kind == "expression":
            if content.strip() in ("''", '""'):
                entries = []
            elif is_map_expr(content):
                continue
            else:
                return None
        elif kind == "string":
            e = tag_end(t, ds + 2)
            if len(split_args(t, ds + 2 + len(directive), e)) != 1:
                return None
            entries = literal_entries(content)
        else:
            try:
                entries = parse_attrs(content)
            except Refusal as err:
                err.name = var if err.name == "-" else err.name
                raise
        kept, _, _, _ = classify(entries, None, set(), False)
        out.append((ds, de, "<#" + directive + " " + var + " = " + render_map(kept) + " />"))
    return out


def value_entries(t, v, pos, spans):
    """('info', reason) or ('entries', entries, capture, is_map) for an attributes value; Refusal when unreadable."""
    k = value_kind(v)
    if k == "map":
        return "entries", parse_hash(v), None, True
    if k == "string":
        return "entries", literal_entries(v), None, False
    if k == "passed":
        return "info", "passed through"
    if k == "map-expr":
        return "info", "is a map expression"
    if k != "var":
        raise Refusal(expression_reason(v))
    r = resolve_var(t, v, pos, spans)
    if r in ("assigned-twice", "conditional"):
        rewritten = rewrite_defs(t, v, pos, spans)
        if rewritten is None:
            raise Refusal(r, v)
        return "defs", rewritten
    if r == "map":
        return "info", "is a map"
    if isinstance(r, str):
        return "info", "passed through" if v == "params" or r == "parameter" else "built elsewhere"
    kind, ds, de, content = r
    if kind == "expression":
        raise Refusal(expression_reason(content), v)
    try:
        found = parse_attrs(content) if kind == "capture" else literal_entries(content)
    except Refusal as err:
        err.name = v if err.name == "-" else err.name
        raise
    return "entries", found, (v, ds, de), False


def process_call(t, m, path, idx, spans, opts):
    """(record, edits, capture use) for one macro call, or None when it carries neither params nor attrs."""
    macro = m.group(1)
    end = tag_end(t, m.end())
    if end < 0:
        return None
    args = split_args(t, m.end(), end)
    by = {}
    for a in args:
        by.setdefault(a["name"], a)
    p, a = by.get("params"), by.get("attrs")
    if not p and not a:
        return None
    rec = {"file": path, "line": line_of(t, m.start()), "macro": macro, "status": "", "before": t[m.start():end + 1]}
    entries = []
    capture = None
    only_map = False
    try:
        if a:
            av = t[a["vstart"]:a["vend"]]
            k = value_kind(av)
            if k == "map-expr" and not p:
                edits = [(a["start"], a["start"] + len("attrs"), "params")]
                after = apply_edits(t, edits)[m.start():]
                rec.update(status="converted", moved=[], after=after[:tag_end(after, len(m.group(0))) + 1])
                return rec, edits, None
            if k in ("var", "passed", "map-expr"):
                rec.update(status="info", reason="attrs=" + av + (" is a map expression" if k == "map-expr"
                                                                  else " passed through"))
                return rec, [], None
            if k != "map":
                raise Refusal(expression_reason(av))
            entries += parse_hash(av)
        if p:
            pv = t[p["vstart"]:p["vend"]]
            got = value_entries(t, pv, m.start(), spans)
            if got[0] == "defs":
                rec.update(status="converted", moved=[], reason="assignments of " + pv + " rewritten as maps",
                           after=rec["before"])
                return rec, got[1], None
            if got[0] == "info":
                rec.update(status="info", reason="params=" + pv + " " + got[1])
                return rec, [], None
            _, found, capture, is_map = got
            entries = found + entries
            only_map = is_map and not a
        macro_args = dedicated(idx, macro, path)
        call_args = {x["name"].lower() for x in args}
        kept, moved, classes, warns = classify(entries, macro_args, call_args, opts.apply_style_classes,
                                               class_on_params(idx, macro, path))
    except Refusal as r:
        rec.update(status="refused", refusals=[{"code": r.code, "name": r.name, "suggestion": r.suggestion}])
        return rec, [], None
    except MultiRefusal as mr:
        rec.update(status="refused", refusals=[{"code": r.code, "name": r.name, "suggestion": r.suggestion}
                                               for r in mr.items])
        return rec, [], None
    if kept and without_params(idx, macro, path):
        warns.append("the macro declares no params: " + ", ".join(e["name"] for e in kept)
                     + " written nowhere (deprecated... swallows it)")
    if warns:
        rec["warnings"] = warns
    if only_map and not moved and not classes and len(kept) == len(entries):
        rec["status"] = "ok"
        return rec, [], None
    edits = []
    cls_arg = by.get("class")
    extra = (macro_args or {}).get("classextra")
    if classes:
        if cls_arg and extra and extra[0].lower() not in {x["name"].lower() for x in args}:
            moved.append((extra[0], new_class_value(classes)))
        elif cls_arg:
            edits.append(class_edit(t, cls_arg, classes))
        else:
            name = macro_args["class"][0]
            moved.append((name, new_class_value(classes)))
    order = sorted([x for x in (p, a) if x], key=lambda x: x["start"])
    anchor, other = order[0], (order[1] if len(order) > 1 else None)
    pieces = [n + "=" + v for n, v in moved] + (["params=" + render_map(kept)] if kept else [])
    if pieces:
        edits.append((anchor["start"], anchor["vend"], " ".join(pieces)))
    else:
        edits.append((removal_start(t, anchor["start"]), anchor["vend"], ""))
    if other:
        edits.append((removal_start(t, other["start"]), other["vend"], ""))
    rec.update(status="converted", moved=[n for n, _ in moved], after=apply_edits(t, edits)[m.start():])
    rec["after"] = rec["after"][:tag_end(rec["after"], len(m.group(0))) + 1]
    use = (capture[0], capture[1], capture[2], p["vstart"], p["vend"]) if capture else None
    return rec, edits, use


def process_subparams(t, m, path, idx, spans, opts):
    """[(record, edits, capture use)] for the sub-parameters (`titleParams`…) a macro declares as maps."""
    macro_args = dedicated(idx, m.group(1), path) or {}
    end = tag_end(t, m.end())
    if end < 0:
        return []
    out = []
    for a in split_args(t, m.end(), end):
        decl = macro_args.get(a["name"].lower())
        if not SUB_PARAMS.match(a["name"]) or not decl or decl[1] != "map":
            continue
        v = t[a["vstart"]:a["vend"]]
        rec = {"file": path, "line": line_of(t, m.start()), "macro": m.group(1), "arg": a["name"], "status": "",
               "before": t[m.start():end + 1]}
        try:
            got = value_entries(t, v, m.start(), spans)
            if got[0] == "defs":
                rec.update(status="converted", moved=[], reason="assignments of " + v + " rewritten as maps",
                           after=rec["before"])
                out.append((rec, got[1], None))
                continue
            if got[0] == "info" or got[3]:
                continue
            _, entries, capture, _ = got
            kept, _, _, warns = classify(entries, None, set(), False)
        except Refusal as r:
            rec.update(status="refused", refusals=[{"code": r.code, "name": r.name, "suggestion": r.suggestion}])
            out.append((rec, [], None))
            continue
        except MultiRefusal as mr:
            rec.update(status="refused", refusals=[{"code": r.code, "name": r.name, "suggestion": r.suggestion}
                                                   for r in mr.items])
            out.append((rec, [], None))
            continue
        if warns:
            rec["warnings"] = warns
        edits = [(a["vstart"], a["vend"], render_map(kept))]
        after = apply_edits(t, edits)[m.start():]
        rec.update(status="converted", moved=[], after=after[:tag_end(after, len(m.group(0))) + 1])
        use = (capture[0], capture[1], capture[2], a["vstart"], a["vend"]) if capture else None
        out.append((rec, edits, use))
    return out


def apply_edits(t, edits):
    """t with the (start, end, text) edits applied."""
    for s, e, txt in sorted(edits, key=lambda x: x[0], reverse=True):
        t = t[:s] + txt + t[e:]
    return t


def capture_removals(t, uses):
    """Edits that remove the captures no longer referenced once the calls are converted."""
    out = []
    done = set()
    for var, ds, de, _, _ in uses:
        if (var, ds) in done:
            continue
        done.add((var, ds))
        replaced = [(u[3], u[4]) for u in uses if u[0] == var and u[1] == ds]
        refs = [m.start() for m in re.finditer(r"(?<![\w-])" + re.escape(var) + r"(?![\w-])", t)
                if not ds <= m.start() < de and not any(s <= m.start() < e for s, e in replaced)]
        if refs:
            continue
        s, e = ds, de
        ls = t.rfind("\n", 0, s) + 1
        le = t.find("\n", e)
        le = len(t) if le < 0 else le
        if not t[ls:s].strip() and not t[e:le].strip():
            s, e = ls, (le + 1 if le < len(t) else le)
        out.append((s, e, ""))
    return out


def mask_comments(t):
    """t with its FreeMarker comments blanked, line breaks and offsets kept."""
    return FM_COMMENT.sub(lambda m: re.sub(r"[^\r\n]", " ", m.group(0)), t)


def process_file(path, idx, opts):
    """(records, new text, encoding, changed) for one template."""
    t, enc = read_text(path)
    masked = mask_comments(t)
    spans = macro_spans(masked)
    records, edits, uses = [], [], []
    for m in CALL.finditer(masked):
        r = process_call(masked, m, path, idx, spans, opts)
        for rec, ed, use in ([r] if r else []) + process_subparams(masked, m, path, idx, spans, opts):
            records.append(rec)
            edits += ed
            if use:
                uses.append(use)
    edits += capture_removals(masked, uses)
    edits = list({(e[0], e[1]): e for e in edits}.values())
    new = apply_edits(t, edits)
    return records, new, enc, new != t


def guard_findings(path):
    """[{file, line, guard, text}] the core guard test would refuse in one template."""
    t, _ = read_text(path)
    offsets = [0]
    origins = [0]
    kept = []
    last = 0
    for m in NOT_WRITTEN.finditer(t):
        kept.append(t[last:m.start()])
        offsets.append(offsets[-1] + m.start() - last)
        origins.append(m.end())
        last = m.end()
    kept.append(t[last:])
    stripped = "".join(kept)
    out = []
    for name, rx in GUARDS:
        for m in rx.finditer(stripped):
            k = bisect.bisect_right(offsets, m.start()) - 1
            pos = origins[k] + m.start() - offsets[k]
            ls = t.rfind("\n", 0, pos) + 1
            le = t.find("\n", pos)
            out.append({"file": path, "line": line_of(t, pos), "guard": name,
                        "text": t[ls:le if le >= 0 else len(t)].strip()[:160]})
    return sorted(out, key=lambda g: g["line"])


def summary(records):
    """Counts by status, moves by name and refusals by reason."""
    s = {"calls": len(records), "converted": 0, "ok": 0, "refused": 0, "info": 0, "moved": {}, "reasons": {}}
    for r in records:
        s[r["status"]] += 1
        for n in r.get("moved", []):
            s["moved"][n] = s["moved"].get(n, 0) + 1
        for x in r.get("refusals", []):
            s["reasons"][x["code"]] = s["reasons"].get(x["code"], 0) + 1
    return s


def print_report(records, files, changed, apply):
    """Prints one line per converted, refused or passed-through call, then the totals."""
    for r in records:
        where = "%s:%d @%s" % (r["file"], r["line"], r["macro"]) + (" " + r["arg"] if r.get("arg") else "")
        if r["status"] == "converted":
            mv = " [moved: " + ", ".join(r["moved"]) + "]" if r["moved"] else ""
            print("CONVERTED " + where + mv)
            print("    - " + re.sub(r"\s+", " ", r["before"]))
            print("    + " + re.sub(r"\s+", " ", r["after"]))
        elif r["status"] == "refused":
            for x in r["refusals"]:
                print("REFUSED   %s %s: %s -> %s" % (where, x["name"], x["code"], x["suggestion"]))
        elif r["status"] == "info":
            print("INFO      %s %s" % (where, r["reason"]))
        for w in r.get("warnings", []):
            print("WARN      %s %s" % (where, w))
    s = summary(records)
    print("PARAMS files=%d calls=%d converted=%d already-map=%d refused=%d info=%d files-%s=%d" % (
        files, s["calls"], s["converted"], s["ok"], s["refused"], s["info"],
        "written" if apply else "to-change", changed))
    if s["moved"]:
        print("MOVED " + " ".join("%s=%d" % kv for kv in sorted(s["moved"].items(), key=lambda kv: -kv[1])))
    if s["reasons"]:
        print("REFUSALS " + " ".join("%s=%d" % kv for kv in sorted(s["reasons"].items(), key=lambda kv: -kv[1])))


def main(argv):
    """Entry point."""
    ap = argparse.ArgumentParser(description="Convert macro params/attrs to a params map.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--apply-style-classes", action="store_true")
    ap.add_argument("--check-guards", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--macros", action="append", default=[])
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("paths", nargs="+")
    opts = ap.parse_args(argv)
    files = list_templates(opts.paths, opts.exclude)
    idx = index_macros(sorted(set(list_templates(opts.macros) + files)))
    records = []
    changed = 0
    for f in files:
        recs, new, enc, diff = process_file(f, idx, opts)
        records += recs
        if diff:
            changed += 1
            if opts.apply:
                with open(f, "w", encoding=enc, newline="") as out:
                    out.write(new)
    guards = [g for f in files for g in guard_findings(f)] if opts.check_guards else []
    if opts.json:
        out = {"summary": summary(records), "files_changed": changed, "records": records}
        if opts.check_guards:
            out["guards"] = guards
        json.dump(out, sys.stdout, indent=1)
        print()
    else:
        print_report(records, len(files), changed, opts.apply)
        for g in guards:
            print("GUARD     %s:%d %s %s" % (g["file"], g["line"], g["guard"], g["text"]))
        if opts.check_guards:
            print("GUARDS %d" % len(guards))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
