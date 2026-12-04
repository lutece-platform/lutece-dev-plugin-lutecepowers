#!/usr/bin/env python3
"""Second pass after params_codemod.py: the macro definitions move from `params` (string) and `attrs` (hash) to a
`params` map written by `htmlAttributes`.

Derived from the macro_defs.py script of the lutece-core session that converted the core (LUT-33387, job a8df04b1).

- signatures: `params='' attrs={}` becomes `params={}`; `attrs={}` alone becomes `params={}`, or goes when the macro
  declares `params`; a sub-parameter (`titleParams=''`, `additionalParameters=''`) becomes a map;
- writes in the body: `<#if p?has_content> ${p?no_esc}</#if>` and ` ${p?no_esc}` become `${htmlAttributes(p)}`, for
  `params` and each sub-parameter; any other use of them as a string (concatenation, capture, builtin) is REFUSED and
  the parameter is left as it was, with a suggestion;
- calls inside a macro: `attrs=attrs` goes when the call passes `params`, else becomes `params=params`; a body that
  still reads `attrs` keeps it and is REFUSED;
- documentation headers: the `attrs` lines go, the `params` lines describe a map, a sub-parameter line says map.

Line endings are kept; a second run changes nothing.

    macro_defs.py [--apply] [--json] [--exclude GLOB]... PATH...
"""
import argparse
import fnmatch
import json
import os
import re
import sys

PARAMS_DOC = ("- params (map, optional): additional HTML attributes as name/value pairs, e.g. {'aria-label': label}. "
              "Names out of the allow list of htmlAttributes (event handlers, URLs, styles...) are refused and every value "
              "is escaped. Default: {}.")
PARAMS_JAVADOC = ("@param - params - map - optional - additional HTML attributes as name/value pairs, "
                  "e.g. {'aria-label': label}; default {}")
MACRO = re.compile(r"<#macro\s+([A-Za-z_][A-Za-z0-9_]*)")
MACRO_END = re.compile(r"</#macro\s*>")
SUB = re.compile(r"params$|[A-Za-z_][A-Za-z0-9_]*Params$|additionalParameters$")
CALL = re.compile(r"<@[\w.]+(?:[^>\"']|\"[^\"]*\"|'[^']*')*/?>")
FM_COMMENT = re.compile(r"<#--.*?-->", re.S)
FM_TAG = re.compile(r"</?[#@][^>]*>|\$\{[^}]*\}")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
SUGGEST = ("{name} is a map now: build it with {{…}} (or `+` between maps) and write it with "
           "${{htmlAttributes({name})}}; markup written as content stays a string parameter")


def header_end(t, i):
    """Index of the `>` that closes the directive whose arguments start at t[i], or -1."""
    q = None
    depth = 0
    j = i
    while j < len(t):
        c = t[j]
        if q:
            if c == "\\":
                j += 1
            elif c == q:
                q = None
        elif c in "\"'":
            q = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c == ">" and depth <= 0:
            return j
        j += 1
    return -1


def defaults(header):
    """{name: default text} of the parameters a `<#macro …>` header declares with a default."""
    out = {}
    for m in re.finditer(r"(?<![\w.])([A-Za-z_][A-Za-z0-9_]*)\s*=\s*('[^']*'|\"[^\"]*\"|\{[^{}]*\}|[^\s>]+)", header):
        out.setdefault(m.group(1), m.group(2))
    return out


def in_tag(body, pos):
    """True when pos is inside an HTML start tag, FreeMarker tags and interpolations aside."""
    masked = FM_TAG.sub(lambda m: " " * len(m.group(0)), body[:pos])
    return masked.rfind("<") > masked.rfind(">")


def string_writes(body, name):
    """body with the attribute writes of name turned into ${htmlAttributes(name)}, its string defaults into {}."""
    n = re.escape(name)
    val = r"\$\{\s*" + n + r"\s*(?:!\s*(?:''|\"\")?)?\s*(?:\?\s*no_esc\s*)?\}"
    call = "${htmlAttributes(" + name + ")}"
    body = re.sub(r"<#if\s+" + n + r"\s*\?\s*has_content\s*>\s*" + val + r"\s*</#if\s*>",
                  lambda m: call if in_tag(body, m.start()) else m.group(0), body)
    body = re.sub(r"[ \t]+" + val, lambda m: call if in_tag(body, m.start()) else m.group(0), body)
    return re.sub(r"(?<![\w.])(" + n + r")\s*!\s*(?:''|\"\")", r"\1!{}", body)


def string_uses(body, name):
    """[(offset, context)] of the uses of name that a map cannot answer."""
    n = re.escape(name)
    ok = [
        r"\$\{htmlAttributes\(" + n + r"\)\}",
        r"htmlAttributes\(\s*(?:[^()]*,\s*)?" + n + r"\s*\)",
        r"(?<![\w.])" + n + r"\s*\?\?",
        r"(?<![\w.])" + n + r"\s*\?\s*(?:has_content|size|keys|values)\b",
        r"(?<=\w)=\s*" + n + r"(?:\s*!\s*(?:\{\s*\})?)?(?=[\s/>)])(?!\s*\+\s*['\"])",
        r"(?<=\s)(?<!local )(?<!assign )(?<!global )" + n + r"\s*=(?!=)",
        r"(?<![\w.])" + n + r"\s*\+\s*\{",
        r"\}\s*\+\s*" + n + r"(?![\w])",
        r"\(\s*" + n + r"\s*!\s*\{\s*\}\s*\)",
        r"<#list\s+" + n + r"\s+as\s+\w+\s*,",
    ]
    allowed = [(m.start(), m.end()) for m in HTML_COMMENT.finditer(body)]
    for rx in ok:
        allowed += [(m.start(), m.end()) for m in re.finditer(rx, body)]
    out = []
    for m in re.finditer(r"(?<![\w.$])" + n + r"(?![\w])", body):
        if any(s <= m.start() < e for s, e in allowed):
            continue
        out.append((m.start(), body[max(0, m.start() - 30):m.end() + 30].replace("\n", " ").strip()))
    return out


def fix_calls(body, warns):
    """body with `attrs=attrs` removed from the calls that pass params, renamed `params=params` in the others."""
    def one(match):
        call = match.group(0)
        lit = re.search(r"\s+attrs\s*=\s*(\{[^{}]*\})(?=\s*(?:/?>|[A-Za-z_][A-Za-z0-9_]*\s*=))", call)
        if lit:
            p = re.search(r"\bparams\s*=\s*(\([^()]*\)|[\w.]+!?(?:\{\s*\})?)", call)
            if not p and re.search(r"\bparams\s*=", call):
                warns.append("a call passes attrs=" + lit.group(1) + " with a params the codemod cannot extend")
                return call
            if not p:
                return call[:lit.start()] + " params=" + lit.group(1) + call[lit.end():]
            call = call[:lit.start()] + call[lit.end():]
            return call[:p.start(1)] + p.group(1) + " + " + lit.group(1) + call[p.end(1):]
        if not re.search(r"\battrs\s*=\s*attrs\b", call):
            return call
        p = re.search(r"\bparams\s*=\s*(\S+)", call)
        if p:
            if not p.group(1).startswith("params"):
                warns.append("a call passes params=" + p.group(1).rstrip("/>") + " and attrs=attrs: what attrs carried "
                             "is now in the macro's params, which this call does not pass")
            return re.sub(r"\s+attrs\s*=\s*attrs\b", "", call)
        return re.sub(r"\battrs\s*=\s*attrs\b", "params=params", call)
    def checked(match):
        call = one(match)
        if re.search(r"(?<![\w.])attrs\s*=", call):
            warns.append("attrs left in a call: " + re.sub(r"\s+", " ", call)[:120])
        return call
    return CALL.sub(checked, body)


def fix_signature(header, maps, drop_attrs):
    """The header with the given parameters defaulting to {} and attrs dropped or renamed."""
    for name in maps:
        header = re.sub(r"(?<![\w.])(" + re.escape(name) + r")\s*=\s*(''|\"\")", r"\1={}", header)
    if drop_attrs:
        if re.search(r"(?<![\w.])params\s*=", header):
            header = re.sub(r"\s+attrs\s*=\s*\{\s*\}", "", header)
        else:
            header = re.sub(r"(?<![\w.])attrs\s*=\s*\{\s*\}", "params={}", header)
    return header


def fix_doc(text, nl):
    """text with the attrs documentation lines removed and the params ones describing a map."""
    out = []
    for line in text.split(nl):
        stripped = line.lstrip()
        indent = line[:len(line) - len(stripped)]
        if stripped.startswith("- attrs (") or re.match(r"(?:@param\s*)?-\s*attrs\s*-", stripped):
            continue
        if stripped.startswith("- params (string"):
            out.append(indent + PARAMS_DOC)
            continue
        if re.match(r"@param\s*-\s*params\s*-\s*string", stripped):
            out.append(indent + PARAMS_JAVADOC)
            continue
        if re.match(r"-\s*params\s*-\s*string\b", stripped):
            out.append(indent + PARAMS_JAVADOC[len("@param "):])
            continue
        m = re.match(r"(- (?:[A-Za-z_][A-Za-z0-9_]*Params|additionalParameters) \()string\b", stripped)
        if m:
            out.append(indent + m.group(1) + "map" + stripped[m.end():])
            continue
        out.append(line)
    return nl.join(out)


def mask(t):
    """t with its FreeMarker comments blanked, offsets kept."""
    return FM_COMMENT.sub(lambda m: re.sub(r"[^\r\n]", " ", m.group(0)), t)


def process_text(t, path):
    """(new text, records) for one template."""
    masked = mask(t)
    records = []
    edits = []
    for m in MACRO.finditer(masked):
        he = header_end(masked, m.end())
        close = MACRO_END.search(masked, he)
        if he < 0 or not close:
            continue
        header = t[m.start():he + 1]
        body = t[he + 1:close.start()]
        line = t.count("\n", 0, m.start()) + 1
        warns = []
        new_body = fix_calls(body, warns)
        defs = defaults(header)
        maps = []
        for name, default in defs.items():
            if not SUB.match(name) or default not in ("''", '""', "{}"):
                continue
            written = string_writes(new_body, name)
            uses = string_uses(mask(written), name)
            if uses:
                for _, ctx in uses[:3]:
                    records.append({"file": path, "line": line, "macro": m.group(1), "name": name,
                                    "status": "refused", "context": ctx, "suggestion": SUGGEST.format(name=name)})
                continue
            if written != new_body or default != "{}":
                maps.append(name)
            new_body = written
        drop_attrs = False
        if "attrs" in defs:
            left = [ctx for _, ctx in string_uses_any(mask(new_body), "attrs")]
            if left:
                records.append({"file": path, "line": line, "macro": m.group(1), "name": "attrs", "status": "refused",
                                "context": left[0], "suggestion": "merge attrs into params where the macro reads it, "
                                                                  "then drop attrs"})
            else:
                drop_attrs = True
        new_header = fix_signature(header, maps, drop_attrs)
        for w in warns:
            records.append({"file": path, "line": line, "macro": m.group(1), "name": "attrs", "status": "warn",
                            "context": w, "suggestion": ""})
        if new_header != header or new_body != body:
            records.append({"file": path, "line": line, "macro": m.group(1), "name": ", ".join(
                maps + (["attrs"] if drop_attrs else [])) or "attrs=attrs", "status": "converted", "context": "",
                "suggestion": ""})
            edits.append((m.start(), close.start(), new_header + new_body))
    for s, e, txt in sorted(edits, reverse=True):
        t = t[:s] + txt + t[e:]
    nl = "\r\n" if "\r\n" in t else "\n"
    return fix_doc(t, nl), records


def string_uses_any(body, name):
    """[(offset, context)] of every use of name in body."""
    return [(m.start(), body[max(0, m.start() - 30):m.end() + 30].replace("\n", " ").strip())
            for m in re.finditer(r"(?<![\w.$])" + re.escape(name) + r"(?![\w])", body)]


def list_templates(paths, excludes):
    """Every .html and .ftl file under the given files and directories, sorted, minus the excluded globs."""
    out = []
    for p in paths:
        if os.path.isfile(p):
            out.append(p)
            continue
        for root, _, files in os.walk(p):
            out.extend(os.path.join(root, f) for f in files if f.endswith((".html", ".ftl")))
    return sorted(f for f in set(out) if not any(fnmatch.fnmatch(f.replace(os.sep, "/"), g) for g in excludes))


def read_text(path):
    """(text, encoding) of a file, its line endings untouched."""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        return raw.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return raw.decode("latin-1"), "latin-1"


def main(argv):
    """Entry point."""
    ap = argparse.ArgumentParser(description="Convert macro definitions to a params map.")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--exclude", action="append", default=[])
    ap.add_argument("paths", nargs="+")
    opts = ap.parse_args(argv)
    records = []
    changed = 0
    files = list_templates(opts.paths, opts.exclude)
    for f in files:
        t, enc = read_text(f)
        new, recs = process_text(t, f)
        records += recs
        if new != t:
            changed += 1
            if opts.apply:
                with open(f, "w", encoding=enc, newline="") as out:
                    out.write(new)
    counts = {}
    for r in records:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    if opts.json:
        json.dump({"files": len(files), "files_changed": changed, "counts": counts, "records": records}, sys.stdout,
                  indent=1)
        print()
        return 0
    for r in records:
        where = "%s:%d @%s %s" % (r["file"], r["line"], r["macro"], r["name"])
        if r["status"] == "converted":
            print("CONVERTED " + where)
        elif r["status"] == "refused":
            print("REFUSED   %s: %s -> %s" % (where, r["context"], r["suggestion"]))
        else:
            print("WARN      %s: %s" % (where, r["context"]))
    print("MACRO_DEFS files=%d files-%s=%d converted=%d refused=%d warn=%d" % (
        len(files), "written" if opts.apply else "to-change", changed, counts.get("converted", 0),
        counts.get("refused", 0), counts.get("warn", 0)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
