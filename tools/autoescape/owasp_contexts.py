#!/usr/bin/env python3
"""Lists the values a template writes where HTML auto-escaping is not enough, by output context.

Ported from lutece-core `tools/autoescape/owasp-contexts.py` (branch LUT-33387-macro-design, commit a7ee0be17), after
the OWASP XSS Prevention and DOM based XSS Prevention cheat sheets. The contract is `rules/freemarker-escaping.md`.

    escape-hatch  <#noautoesc>, <#outputformat>, <#escape>, <#noescape>, auto_esc, ?html and its siblings
    no-esc        ?no_esc other than ?js_string?no_esc / ?json_string?no_esc inside a <script>: guard test whitelist
                  with a reason, HtmlMarkup or richText()
    unquoted      an attribute value without quotes: a space or = in the data adds an attribute
    handler       a value in an on* attribute or a javascript: URL, other than a quoted ?js_string
    url-start     a URL attribute (href, src, action, formaction…) starting with a value: safeUrl()
    css           a value in a style attribute or a <style> element, other than cssUrl() in url()
    comment       a value in an HTML comment
    dom-sink      a script (inline or in a .js file) writing a value, a variable, a data-* value or an #i18n message
                  through innerHTML, outerHTML, insertAdjacentHTML, document.write, eval, a string setTimeout, or
                  jQuery html()/append()/prepend()/before()/after()/replaceWith() with markup
    js-url        a script sending the browser to a URL that starts with a template value or a data-* value

safeUrl(), cssUrl() and richText(), and the variables of the same file assigned from them, are the safe forms of their
context. Values that cannot carry markup (?c, ?iso…, ?size, ?has_content, ?then of two literals) are skipped.
`.js` files are read too (not `*.min.js`, not `node_modules`).

    owasp_contexts.py [--json] [--exclude GLOB]... PATH...
"""
import re
import sys

from ftl_scan import INTERP, SCRIPT, Report, files, line_of, masked, one_line, parse_args, read, without_ftl_tags

SAFE_END = re.compile(
    r"\?(c|then\(\s*'[^']*'\s*,\s*'[^']*'\s*\)|string\.computer|iso\w*|size|index|counter|has_content|url|url_path)\s*$")
URL_ATTRS = "href|src|action|formaction|data|poster|background|cite|srcset|xlink:href|ping"
TRUSTED = ("safeUrl", "cssUrl", "richText")
HATCH = re.compile(r"<#(noautoesc|outputformat|escape|noescape)\b|<#ftl\b[^>]*\bauto_esc|"
                   r"\?(html|xhtml|xml|rtf|web_safe)\b(?!\s*\()")
NO_ESC = re.compile(r"\?\s*no_esc\b")
SCRIPT_RAW = re.compile(r"\?(js_string|json_string)\s*\?\s*no_esc\s*$")
NOT_JS_TYPE = re.compile(r"type\s*=\s*[\"'](text/template|text/html|text/x-)", re.I)
SINK = re.compile(r"(\.innerHTML\s*\+?=(?!=)|\.outerHTML\s*=(?!=)|\.insertAdjacentHTML\s*\([^,]*,|"
                  r"document\.write(?:ln)?\s*\(|\beval\s*\(|\bnew\s+Function\s*\(|\bset(?:Timeout|Interval)\s*\(|"
                  r"\.(?:html|append|prepend|before|after|replaceWith)\s*\()([^;\n]*)")
NAV = re.compile(r"(\blocation(?:\.href)?\s*=(?!=)|\blocation\.(?:assign|replace)\s*\(|\bwindow\.open\s*\(|"
                 r"\.(?:href|src|action|formAction)\s*=(?!=)|"
                 r"setAttribute\s*\(\s*[\"'](?:href|src|action|formaction)[\"']\s*,)([^;\n]*)")
READ_BACK = re.compile(r"\.dataset\b|getAttribute\s*\(|\.data\s*\(")
STRINGS = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`[^`$]*`")


def trusted_names(src):
    """Names the file assigns from safeUrl(), cssUrl() or richText(), mapped to that function."""
    rx = r"<#(?:assign|local|global)\s+(\w+)\s*=\s*\(?\s*(%s)\s*\(" % "|".join(TRUSTED)
    return {m.group(1): m.group(2) for m in re.finditer(rx, src)}


def trusted(expr, functions, names):
    """True when expr is a call of one of functions, or a variable assigned from one of them."""
    e = expr.strip().lstrip("( ")
    head = re.match(r"(\w+)", e)
    if not head:
        return False
    name = head.group(1)
    if name in functions and e[len(name):].lstrip().startswith("("):
        return True
    return names.get(name) in functions and re.fullmatch(r"\w+\s*\)*\s*(!\s*(''|\"\")?)?", e) is not None


def html_tags(src):
    """HTML start tags (not FreeMarker ones) of src, as matches: group 1 the name, group 2 the attributes."""
    return re.finditer(r"<([a-zA-Z][\w:-]*)((?:[^<>\"']|\"[^\"]*\"|'[^']*'|<#[^>]*>|</#[^>]*>|\$\{[^}]*\})*)>", src)


def script_spans(src):
    """(start, end) of the JavaScript bodies of the <script> elements of src."""
    return [(m.start(2), m.end(2)) for m in SCRIPT.finditer(src) if not NOT_JS_TYPE.search(m.group(1))]


def check_hatches(report, path, src, scripts):
    """escape-hatch and no-esc findings of a template."""
    for m in HATCH.finditer(src):
        report.add(path, line_of(src, m.start()), "escape-hatch",
                   "%s: auto-escaping cannot be turned off; write ${x}, HtmlMarkup in Java or richText()" % m.group(0))
    for i in INTERP.finditer(src):
        expr = i.group(1)
        if not NO_ESC.search(expr):
            continue
        in_script = any(s <= i.start() < e for s, e in scripts)
        if in_script and SCRIPT_RAW.search(expr):
            continue
        if in_script:
            msg = "raw value in a script (JSON?): '${x?js_string?no_esc}', or JSON in data-x read with JSON.parse"
        elif SCRIPT_RAW.search(expr):
            msg = "?js_string?no_esc outside a <script>: the HTML layer is lost; ?js_string alone in a handler"
        else:
            msg = "unescaped value: an entry of the guard test whitelist with its reason, else HtmlMarkup or richText()"
        report.add(path, line_of(src, i.start()), "no-esc", "${%s} %s" % (one_line(expr, 90), msg))


def check_tag(report, path, src, tag, names):
    """unquoted, handler, url-start and css findings of one HTML start tag."""
    attrs, base = tag.group(2), tag.start(2)
    top = re.sub(r"\"[^\"]*\"|'[^']*'", lambda q: " " * len(q.group(0)), attrs)
    for a in re.finditer(r"(?<![\w:-])([\w:-]+)=(\$\{(?:[^{}]|\{[^{}]*\})*\})", top):
        if not SAFE_END.search(a.group(2)[2:-1]):
            report.add(path, line_of(src, base + a.start()), "unquoted",
                       "%s: quote the value, a space or = in the data adds an attribute" % a.group(0))
    for a in re.finditer(r"(?<![\w:-])([\w:-]+)\s*=\s*(\"([^\"]*)\"|'([^']*)')", attrs):
        name = a.group(1).lower()
        value = a.group(3) if a.group(3) is not None else a.group(4)
        start = base + a.start()
        js = name.startswith("on") or (re.fullmatch(URL_ATTRS, name) and value.lstrip().lower().startswith("javascript:"))
        for i in INTERP.finditer(value):
            e = i.group(1).strip()
            if js and not (SAFE_END.search(e) or e.endswith("?js_string")):
                report.add(path, line_of(src, start), "handler",
                           "%s: ${%s}: HTML escaping does not protect JavaScript; data-lutece-action or a listener "
                           "in the plugin's JS file (else '${x?js_string}')" % (name, one_line(e, 90)))
            if name == "style" and not SAFE_END.search(e) and not trusted(e, ("cssUrl",), names):
                in_url = re.search(r"url\(\s*['\"]?$", value[:i.start()]) is not None
                report.add(path, line_of(src, start), "css", "style: ${%s}: %s" % (
                    one_line(e, 90), "cssUrl()" if in_url else "a class; no data in CSS outside url( cssUrl() )"))
        if re.fullmatch(URL_ATTRS, name):
            head = INTERP.match(value.lstrip())
            if head and not trusted(head.group(1), ("safeUrl",), names):
                e = head.group(1).strip()
                why = ("?url encodes the whole URL (safe, but broken)" if e.endswith(("?url", "?url_path"))
                       else "javascript: survives HTML escaping")
                report.add(path, line_of(src, start), "url-start",
                           "%s=\"${%s}…\": %s; safeUrl()" % (name, one_line(e, 90), why))


def check_blocks(report, path, src, raw, names):
    """css findings of <style> elements and comment findings of HTML comments."""
    for m in re.finditer(r"<style\b[^>]*>(.*?)</style>", src, re.S | re.I):
        for i in INTERP.finditer(m.group(1)):
            e = i.group(1)
            if not SAFE_END.search(e) and not trusted(e, ("cssUrl",), names):
                report.add(path, line_of(src, m.start(1) + i.start()), "css",
                           "<style>: ${%s}: a class, or cssUrl() in url()" % one_line(e, 90))
    for m in re.finditer(r"<!--(.*?)-->", raw, re.S):
        for i in INTERP.finditer(m.group(1)):
            report.add(path, line_of(raw, m.start(1) + i.start()), "comment",
                       "${%s}: no data in an HTML comment" % one_line(i.group(1), 90))


def carries_data(arg, names, ftl):
    """Why the JavaScript expression arg carries data ('template', 'read-back', 'i18n', 'variable'), or None; ftl
    tells whether ${…} is a FreeMarker value or a JavaScript template literal placeholder."""
    if not ftl and INTERP.search(arg):
        return "variable"
    for i in INTERP.finditer(arg):
        e = i.group(1)
        if not (SAFE_END.search(e) or trusted(e, ("richText",), names)):
            return "template"
    if READ_BACK.search(arg):
        return "read-back"
    if "#i18n{" in arg:
        return "i18n"
    rest = STRINGS.sub(" ", INTERP.sub("0", arg)).replace("\x01", " ")
    if re.search(r"[A-Za-z_$]", re.sub(r"\b(true|false|null|undefined)\b", " ", rest)):
        return "variable"
    return None


def check_script(report, path, src, start, body, names, ftl=True):
    """dom-sink and js-url findings of a script body found at offset start of src (a template when ftl)."""
    messages = {
        "template": "template value written as HTML: textContent, or a data-* attribute read into textContent",
        "read-back": "a data-* value read back is data again: textContent, value or setAttribute",
        "i18n": "#i18n message written as HTML: textContent with '${i18n('key')?js_string?no_esc}'",
        "variable": "variable written as HTML: textContent, value, setAttribute or createElement",
    }
    for m in SINK.finditer(body):
        sink, arg = m.group(1), m.group(2)
        if sink.startswith(".") and re.match(r"\.(append|prepend|before|after|replaceWith)", sink) and "<" not in arg:
            continue
        if re.match(r"set(Timeout|Interval)", sink) and not re.match(r"\s*['\"`]", arg):
            continue
        if sink.startswith(".html") and not arg.strip(" )"):
            continue
        why = carries_data(arg, names, ftl)
        if why:
            report.add(path, line_of(src, start + m.start()), "dom-sink",
                       "%s: %s" % (one_line(sink + arg, 90), messages[why]))
    for m in NAV.finditer(body):
        arg = m.group(2).lstrip(" (\"'`")
        head = INTERP.match(arg) if ftl else None
        if (head and not (trusted(head.group(1), ("safeUrl",), names) or SAFE_END.search(head.group(1)))) \
                or re.match(r"[\w.$]*(\.dataset\b|getAttribute\s*\()", arg):
            report.add(path, line_of(src, start + m.start()), "js-url",
                       "%s: a URL from data: safeUrl() in the template, the same check in JavaScript"
                       % one_line(m.group(0), 90))


def scan_template(report, path):
    """All the checks of one template."""
    raw = masked(read(path))
    src = masked(raw, html_comments=True)
    names = trusted_names(src)
    scripts = script_spans(src)
    check_hatches(report, path, src, scripts)
    for tag in html_tags(src):
        check_tag(report, path, src, tag, names)
    check_blocks(report, path, src, raw, names)
    for s, e in scripts:
        check_script(report, path, src, s, without_ftl_tags(src[s:e]), names)


def scan_js(report, path):
    """dom-sink and js-url checks of a plugin JavaScript file."""
    src = read(path)
    code = re.sub(r"/\*.*?\*/|(?<![:\\])//[^\n]*", lambda m: re.sub(r"[^\n]", " ", m.group(0)), src, flags=re.S)
    check_script(report, path, src, 0, code, {}, ftl=False)


def main():
    """Scans the paths and prints the findings."""
    args = parse_args(__doc__)
    report = Report("owasp-contexts")
    templates = files(args.paths, args.exclude)
    scripts = [p for p in files(args.paths, args.exclude, (".js",))
               if not p.endswith(".min.js") and "/node_modules/" not in p]
    for path in templates:
        scan_template(report, path)
    for path in scripts:
        scan_js(report, path)
    report.files = len(templates) + len(scripts)
    report.emit(args.json)


if __name__ == "__main__":
    sys.exit(main())
