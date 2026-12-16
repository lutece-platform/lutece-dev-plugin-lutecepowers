#!/usr/bin/env python3
"""Which macro tests of the lutece-e2e repository a change of a Lutece plugin can break.

Reads the diff of the project (a plugin or module) against a base, turns every changed line into the screens it can
change, and asks the coverage index of lutece-e2e (lutece-e2e-tests/scripts/coverage-index.py) which runnable tests go
through those screens.

A screen is a key `<plugin>:<element>`, the same in both repositories:
  forms:ManageControls.jsp            an admin JSP (plugin read in jsp/admin/plugins/<plugin>/)
  forms:view=modifyConditionControl   an MVC view of that JSP, or of the front-office XPage
  forms:action=modifyControl          an MVC action
  forms:page=forms                    a front-office XPage (Portal.jsp?page=<id>)
  forms:*                             every screen of the plugin: a change no screen can be traced to (SQL, pom,
                                      plugin.xml, a template no class names)

How a change reaches a screen:
  Java      the changed lines fall in methods; a method annotated @View/@Action (or called by a JSP of the
            inventory) gives its keys; any other method goes to the methods of its class that call it, then to the
            classes that use it (fields, parameters, calls), until a controller is reached
  template  the classes naming it, then their methods using that constant; a template included by another follows it
  i18n      the templates and classes citing the changed keys
  JSP       its own keys
  JS, CSS   the templates citing the file

Usage:
  macro-impact.py [<project>] [--macro-repo <lutece-e2e clone>] [--base <ref>] [--head <ref>] [--json | --key]

The clone is --macro-repo, else E2E_MACRO_REPO, else the one lpe2e macro keeps (~/.lutecepowers-e2e/macro/lutece-e2e).
--key prints the key of the change (base and diff of the shipped sources) without analysing it.

Without --head the working tree is compared with the base, uncommitted changes included. Without --base the base is
the merge-base of HEAD with upstream/develop, origin/develop or develop, the first that exists.
Stdlib only.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
KEYWORDS = {"if", "for", "while", "switch", "catch", "synchronized", "return", "new", "throw", "else", "do", "try",
            "super", "this", "case"}
HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
VIEW_ACTION = re.compile(r"@(View|Action)\s*\(([^)]*)\)")
TYPE_DECL = re.compile(r"\b(class|interface|enum|record)\s+(\w+)")
INCLUDE = re.compile(r"<#(?:include|import)\s+\"([^\"]+)\"")
PROPERTY = re.compile(r"^[-+]\s*([\w.-]+)\s*=")
MAX_DEPTH = 6


def load_inventory_module():
    """The inventory tool of this skill, imported from its path."""
    spec = importlib.util.spec_from_file_location("lpe2e_inventory", HERE / "inventory.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


INV = load_inventory_module()


def git(root, *args, check=True):
    """Output of a git command in root."""
    return subprocess.run(["git", "-C", str(root)] + list(args), capture_output=True, text=True, check=check).stdout


def default_base(root):
    """Merge-base of HEAD with the first upstream branch that exists."""
    for ref in ("upstream/develop", "origin/develop", "develop", "upstream/main", "origin/main", "main", "origin/master"):
        if git(root, "rev-parse", "--verify", "--quiet", ref, check=False).strip():
            return git(root, "merge-base", "HEAD", ref).strip()
    sys.exit("macro-impact: no base found, pass --base")


def default_macro_repo():
    """The clone lpe2e macro keeps, when it exists."""
    repo = pathlib.Path(os.environ.get("LUTECEPOWERS_E2E_HOME", pathlib.Path.home() / ".lutecepowers-e2e")) / "macro" / "lutece-e2e"
    return str(repo) if (repo / "lutece-e2e-tests").is_dir() else None


def diff_key(root, base, head):
    """Key of the change judged: the base, and the full diff of the shipped sources (src/java, webapp, pom.xml) against
    it, working tree included without --head; empty when nothing shipped changed. The same key means the same change."""
    args = ["diff", "--no-color", "--no-renames", base] + ([head] if head else []) + ["--", "src/java", "webapp", "pom.xml"]
    diff = git(root, *args)
    return hashlib.sha1((base + "\n" + diff).encode()).hexdigest()[:16] if diff.strip() else ""


def changed_files(root, base, head):
    """path -> {"status", "lines" (changed lines on the new side), "removed" (property lines removed or added)}."""
    args = ["diff", "--no-color", "--no-renames", "-U0", base] + ([head] if head else []) + ["--"]
    out, files, cur = git(root, *args), {}, None
    for line in out.splitlines():
        if line.startswith("diff --git "):
            cur = None
        elif line.startswith("+++ ") or line.startswith("--- "):
            path = line[4:].strip()
            if path != "/dev/null":
                cur = files.setdefault(path[2:], {"status": "M", "lines": set(), "diff": []})
            if line.startswith("+++ ") and path == "/dev/null" and cur is not None:
                cur["status"] = "D"
        elif cur is not None:
            m = HUNK.match(line)
            if m:
                start, count = int(m.group(3)), int(m.group(4) if m.group(4) is not None else 1)
                cur["lines"].update(range(start, start + count) if count else [start])
            elif line[:1] in "+-":
                cur["diff"].append(line)
    return files


def blank(text):
    """The source with comments and the content of string and char literals replaced by spaces, lines kept."""
    out, i, n = list(text), 0, len(text)
    while i < n:
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out[i:j] = " " * (j - i)
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out[i:j] = [c if c == "\n" else " " for c in text[i:j]]
            i = j
        elif text.startswith('"""', i):
            j = text.find('"""', i + 3)
            j = n if j < 0 else j
            out[i + 3:j] = [c if c == "\n" else " " for c in text[i + 3:j]]
            i = j + 3
        elif text[i] in "\"'":
            q, j = text[i], i + 1
            while j < n and text[j] != q and text[j] != "\n":
                j += 2 if text[j] == "\\" else 1
            out[i + 1:j] = " " * (j - i - 1)
            i = j + 1
        else:
            i += 1
    return "".join(out)


def match_brace(text, i):
    """Index of the brace closing the one opened at text[i]."""
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "{":
            depth += 1
        elif text[j] == "}":
            depth -= 1
            if depth == 0:
                return j
    return len(text) - 1


class JavaFile:
    """A Java source of the project: its type, parent, members with their lines, and the fields of each type."""

    def __init__(self, path, text):
        self.path, self.text = path, text
        self.code = blank(text)
        self.name = pathlib.Path(path).stem
        m = INV.EXTENDS.search(self.code)
        self.extends = m.group(1) if m else None
        m = re.search(r"\bclass\s+%s\b[^{]*?\bimplements\s+([\w\s,.<>]+?)\s*\{" % re.escape(self.name), self.code)
        self.implements = re.findall(r"\b([A-Z]\w*)\b(?![^<]*>)", m.group(1)) if m else []
        self.words = set(re.findall(r"[A-Za-z_]\w*", self.code))
        self.methods = {}
        self.annotations = {}
        self.parse()
        self.fields = {}
        rest = self.outside()
        for m in re.finditer(r"\b([A-Z]\w*)(?:\s*<[^;{}()]*>)?\s+(_?\w+)\s*[;=]", rest):
            self.fields.setdefault(m.group(1), set()).add(m.group(2))

    def line(self, pos):
        """1-based line of a character position."""
        return self.text.count("\n", 0, pos) + 1

    def parse(self):
        """Members of the first top-level type: methods by name (several overloads merged), with line ranges."""
        decl = next((m for m in TYPE_DECL.finditer(self.code) if m.group(2) == self.name), None)
        if not decl:
            self.body = (0, 0)
            return
        start = self.code.index("{", decl.end())
        end = match_brace(self.code, start)
        self.body = (start, end)
        i, last = start + 1, start + 1
        while i < end:
            c = self.code[i]
            if c in ";}":
                last = i + 1
            elif c == "{":
                close = match_brace(self.code, i)
                header = self.code[last:i]
                name = self.method_name(header)
                if name:
                    lines = (self.line(last + len(header) - len(header.lstrip())), self.line(close))
                    entry = self.methods.setdefault(name, {"ranges": [], "body": ""})
                    entry["ranges"].append(lines)
                    entry["body"] += self.code[i:close + 1]
                    entry["text"] = entry.get("text", "") + self.text[i:close + 1]
                    for a in VIEW_ACTION.finditer(self.text[last:i]):
                        self.annotations.setdefault(name, []).append((a.group(1).lower(), a.group(2)))
                i = close + 1
                last = i
                continue
            i += 1

    @staticmethod
    def method_name(header):
        """Name of the method whose header precedes a body, None for a nested type, a block or an initializer."""
        h = re.sub(r"@\w+(\s*\([^()]*(\([^()]*\)[^()]*)*\))?", " ", header).strip()
        if re.search(r"\b(class|interface|enum|record|new)\b|=", h):
            return None
        m = re.search(r"(\w+)\s*\([^()]*(?:\([^()]*\)[^()]*)*\)\s*(?:throws\s+[\w.,\s]+)?$", h)
        if m and m.group(1) not in KEYWORDS:
            return m.group(1)
        return None

    def outside(self):
        """The code of the type outside its method bodies: fields, constants, declarations."""
        code = self.code
        for entry in self.methods.values():
            code = code.replace(entry["body"], " " * len(entry["body"]), 1) if entry["body"] else code
        return code

    def methods_at(self, lines):
        """Methods a change reaches, and whether it reaches the whole class. A changed line inside a method is that
        method; a comment, a blank line or an import changes nothing; a field or constant reaches the methods using
        it; any other line outside the methods (type header, initializer) reaches the whole class."""
        code_lines = self.code.split("\n")
        hit, names, whole = set(), set(), False
        first, last = self.line(self.body[0]), self.line(self.body[1])
        for ln in lines:
            code = code_lines[ln - 1].strip() if 0 < ln <= len(code_lines) else ""
            if not code or code in "{}" or re.match(r"(import|package)\b", code):
                continue
            owner = next((n for n, e in self.methods.items() for a, b in e["ranges"] if a <= ln <= b), None)
            if owner:
                hit.add(owner)
                continue
            declared = re.findall(r"\b(\w+)\s*(?:=|;)", code)
            if first < ln < last and declared:
                names.update(declared)
            else:
                whole = True
        for n in names:
            pat = re.compile(r"\b%s\b" % re.escape(n))
            hit |= {m for m, e in self.methods.items() if pat.search(e["body"])}
        return hit, whole

    def callers(self, names):
        """The methods that call the given methods of this class, transitively, the given ones included."""
        out, todo = set(names), list(names)
        while todo:
            n = todo.pop()
            pat = re.compile(r"(?<![\w.])%s\s*\(|\bthis\s*\.\s*%s\s*\(" % (re.escape(n), re.escape(n)))
            for m, e in self.methods.items():
                if m not in out and pat.search(e["body"]):
                    out.add(m)
                    todo.append(m)
        return out

    def users_of(self, cls, method=None):
        """Methods of this type using cls (named, or through a field of that type), optionally calling `method`."""
        names = {cls} | self.fields.get(cls, set())
        pats = [re.compile(r"\b%s\b" % re.escape(n)) for n in names]
        call = re.compile(r"\b%s\s*\(" % re.escape(method)) if method else None
        out = set()
        for m, e in self.methods.items():
            if call and not call.search(e["body"]):
                continue
            if any(p.search(e["body"]) for p in pats) or (call and self.extends == cls):
                out.add(m)
        if not out and method:
            made = re.compile(r"\bnew\s+%s\s*[(<]|\b%s\s*::|\b%s\.class\b" % ((re.escape(cls),) * 3))
            out = {m for m, e in self.methods.items() if made.search(e["body"])}
        return out


class Project:
    """The sources of the project, its inventory, and the keys each entry method gives."""

    def __init__(self, root):
        self.root = root
        self.plugin = self.plugin_name()
        inv = json.loads(subprocess.run([sys.executable, "-I", str(HERE / "inventory.py"), str(root)],
                                        capture_output=True, text=True, check=True).stdout)
        self.entries = [e for e in inv["screens"] + inv["actions"] if e.get("origin") == "target"]
        self.java = {}
        for java, rel in INV.app_java(root):
            jf = JavaFile(str(rel), java.read_text(errors="replace"))
            self.java.setdefault(jf.name, jf)
        self.table = INV.constant_table(root)
        self.children = {}
        for jf in self.java.values():
            if jf.extends:
                self.children.setdefault(jf.extends, set()).add(jf.name)
        self.templates = {str(p.relative_to(root)): p for p in root.rglob("templates/**/*.html") if not INV.in_build(p, root)}

    def plugin_name(self):
        """Name of the plugin from its descriptor, else the directory name."""
        for xml in self.root.rglob("WEB-INF/plugins/*.xml"):
            if not INV.in_build(xml, self.root):
                m = re.search(r"<name>([^<]+)</name>", xml.read_text(errors="replace"))
                if m:
                    return m.group(1).strip()
        return self.root.name

    def lineage(self, cls):
        """cls and every class extending it, transitively."""
        out, todo = {cls}, [cls]
        while todo:
            for c in self.children.get(todo.pop(), ()):
                if c not in out:
                    out.add(c)
                    todo.append(c)
        return out

    def constants(self, jf):
        """String constants visible in a class: its own and its parents', resolved."""
        chain, cls, seen = [], jf, set()
        while cls and cls.name not in seen:
            seen.add(cls.name)
            chain.append(cls.text)
            cls = self.java.get(cls.extends)
        out = {}
        for text in reversed(chain):
            out.update(INV.string_constants(text, self.table))
        return out

    def entry_keys(self, cls, method):
        """Keys of a method that is an entry point: @View/@Action of a controller, or a JspBean method a JSP calls."""
        jf, keys = self.java[cls], set()
        beans = self.lineage(cls)
        consts = self.constants(jf)
        for kind, args in jf.annotations.get(method, []):
            name = INV.annotation_name(args)
            value = consts.get(name, self.table.get(name, name.strip('"')))
            for e in self.entries:
                if e.get("bean") in beans and e.get("method") == value and ("." + kind + ".") in e["id"]:
                    keys |= url_keys(e["url"], self.plugin, container=bool(e.get("default")))
        for e in self.entries:
            if e.get("kind") == "jsp" and e.get("bean") and e.get("method") == method \
                    and e["bean"][0].upper() + e["bean"][1:] in beans:
                keys |= url_keys(e["url"], self.plugin, container=True)
        return keys

    def class_keys(self, cls):
        """Every key of the entry points of a class and of its subclasses."""
        keys = set()
        for c in self.lineage(cls):
            for m in self.java[c].methods:
                keys |= self.entry_keys(c, m)
        return keys

    def reach(self, cls, methods, whole, why, depth=0, seen=None):
        """Keys reached from changed methods of a class (or the whole class), with one reason chain per key."""
        seen = set() if seen is None else seen
        out = {}
        jf = self.java.get(cls)
        if jf is None or depth > MAX_DEPTH:
            return out
        if whole:
            methods = set(jf.methods)
        closure = jf.callers(methods)
        for m in sorted(closure):
            for k in self.entry_keys(cls, m):
                out.setdefault(k, why + ["%s.%s" % (cls, m)])
        if whole:
            for k in self.class_keys(cls):
                out.setdefault(k, why + [cls])
        public = {m for m in closure if not out or m in methods}
        targets = [cls] + [t for t in [jf.extends] + jf.implements if t in self.java]
        for other in sorted(self.java):
            if other == cls or (other, cls) in seen:
                continue
            ojf = self.java[other]
            used = set()
            for target in targets:
                if target == other or target not in ojf.words:
                    continue
                for m in (public if not whole else [None]):
                    used |= ojf.users_of(target, m)
            if not used:
                continue
            seen.add((other, cls))
            sub = self.reach(other, used, False, why + ["%s.%s" % (cls, "/".join(sorted(methods))[:60]) if methods else cls],
                             depth + 1, seen)
            for k, v in sub.items():
                out.setdefault(k, v)
        return out

    def template_users(self, rel):
        """(class, methods) naming a template, by its path after templates/ or through a constant holding it."""
        tail = rel.split("templates/", 1)[-1]
        out = []
        for jf in self.java.values():
            if tail not in jf.text:
                continue
            names = {n for n, v in INV.string_constants(jf.text, self.table).items() if v.endswith(tail)}
            pats = [re.compile(r"\b%s\b" % re.escape(n)) for n in names]
            methods = {m for m, e in jf.methods.items()
                       if tail in e.get("text", "") or any(p.search(e["body"]) for p in pats)}
            out.append((jf.name, methods))
        return out

    def including(self, rel):
        """Templates that include or import this one."""
        tail = rel.split("templates/", 1)[-1]
        out = []
        for other, path in self.templates.items():
            if other != rel and any(i.lstrip("/").endswith(tail) for i in INCLUDE.findall(path.read_text(errors="replace"))):
                out.append(other)
        return out

    def from_template(self, rel, why, depth=0):
        """Keys reached from a changed template, through the classes naming it and the templates including it."""
        out = {}
        for cls, methods in self.template_users(rel):
            for k, v in self.reach(cls, methods, not methods, why + [cls]).items():
                out.setdefault(k, v)
        if depth < MAX_DEPTH:
            for other in self.including(rel):
                for k, v in self.from_template(other, why + [other.split("templates/", 1)[-1]], depth + 1).items():
                    out.setdefault(k, v)
        return out

    def form_views(self, action):
        """View keys of the screens whose template posts this action (a button action_<name>, an action=<name> url,
        a macro argument such as okAction='<name>'), kept when the view is about the same object as the action
        (createTransition -> view createTransition, not the steps screen that posts it from a script): a test that
        submits the form with a plain OK button names the view it opened, never the action."""
        a = re.escape(action)
        pat = re.compile(r"action_%s\b|action=%s\b|Action\s*=\s*['\"]%s['\"]" % (a, a, a))
        obj = re.sub(r"^(do)?(create|modify|update|save|remove|delete|add|confirm|validate|edit)", "", action,
                     flags=re.I).lower()
        keys = set()
        for rel, path in self.templates.items():
            if "/admin/" not in "/" + rel or not pat.search(path.read_text(errors="replace")):
                continue
            for cls, methods in self.template_users(rel):
                for m in methods:
                    keys |= {k for k in self.entry_keys(cls, m)
                             if ":view=" in k and (not obj or obj in k.split(":view=", 1)[1].lower())}
        return keys

    def with_forms(self, keys):
        """The keys, plus for each action the views whose form posts it, with their reason."""
        out = dict(keys)
        for k, why in keys.items():
            if ":action=" in k:
                for v in self.form_views(k.split(":action=", 1)[1]):
                    out.setdefault(v, why + ["form posting " + k])
        return out

    def fallback(self, rel):
        """Keys for a change no screen can be traced to: the front office for a skin file, the whole plugin else."""
        if "/skin/" in "/" + rel:
            keys = {k for e in self.entries if e.get("surface") == "fo" for k in url_keys(e["url"], self.plugin)
                    if ":page=" in k}
            if keys:
                return keys
        return {"%s:*" % self.plugin}

    def impact(self, path, change):
        """Keys of one changed file, each with its reason chain, and whether they come from the fallback."""
        rel = path
        if INV.TEST_DIR.search(rel) and rel.endswith(".java"):
            return {}, "test source, ignored"
        if rel.endswith(".java"):
            name = pathlib.Path(rel).stem
            jf = self.java.get(name)
            if jf is None:
                return {"%s:*" % self.plugin: [rel]}, "class not readable, whole plugin"
            if change["status"] == "D":
                methods, whole = set(), True
            else:
                methods, whole = jf.methods_at(change["lines"])
            if not methods and not whole:
                return {}, "comments, blank lines or imports only"
            keys = self.reach(name, methods, whole, [rel])
            note = "whole class" if whole else "methods " + ", ".join(sorted(methods))
            if not keys:
                return {k: [rel] for k in self.fallback(rel)}, note + "; no screen traced: fallback"
            return keys, note
        if rel.endswith(".html") and "templates/" in rel:
            keys = self.from_template(rel, [rel])
            if keys:
                return keys, "template"
            return {k: [rel] for k in self.fallback(rel)}, "template no class names: fallback"
        if rel.endswith(".jsp"):
            return {k: [rel] for k in url_keys(rel.split("webapp/", 1)[-1], self.plugin)}, "jsp"
        if rel.endswith(".properties") and "_messages" in rel:
            prefix = pathlib.Path(rel).name.split("_messages")[0] + "."
            props = {m.group(1) for m in map(PROPERTY.match, change["diff"]) if m}
            keys = {}
            for p in sorted(props):
                full = prefix + p
                for tpl, path in self.templates.items():
                    if full in path.read_text(errors="replace"):
                        for k, v in self.from_template(tpl, [rel, full]).items():
                            keys.setdefault(k, v)
                for jf in self.java.values():
                    if full in jf.text:
                        ms = {m for m, e in jf.methods.items() if full in e.get("text", "")}
                        consts = {n for n, v in INV.string_constants(jf.text).items() if v == full}
                        ms |= {m for m, e in jf.methods.items() if any(re.search(r"\b%s\b" % c, e["body"]) for c in consts)}
                        for k, v in self.reach(jf.name, ms, not ms, [rel, full]).items():
                            keys.setdefault(k, v)
            return keys, "i18n keys " + ", ".join(sorted(props)[:8])
        if re.search(r"\.(js|css)$", rel) and "/webapp/" in "/" + rel:
            base = pathlib.Path(rel).name
            keys = {}
            for tpl, path in self.templates.items():
                if base in path.read_text(errors="replace"):
                    for k, v in self.from_template(tpl, [rel]).items():
                        keys.setdefault(k, v)
            if keys:
                return keys, "static file cited by templates"
            return {k: [rel] for k in self.fallback(rel)}, "static file no template cites: fallback"
        if rel.endswith((".md", ".txt")) or "/test/" in "/" + rel or rel.startswith((".", "e2e/")) \
                or pathlib.Path(rel).name.startswith("."):
            return {}, "not shipped, ignored"
        return {k: [rel] for k in self.fallback(rel)}, "no screen can be traced: whole plugin"


def url_keys(url, plugin, container=True):
    """Keys of an inventory url, by the same rules as the coverage index of lutece-e2e. The key of the JSP or XPage
    itself is kept only with `container` or when the url names no view or action: every test that creates a form
    opens the JSP of its steps, so that key alone would select almost every test for a change of one action."""
    path, _, query = url.partition("?")
    params = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
    jsp = path.rsplit("/", 1)[-1]
    if jsp == "Portal.jsp":
        page = params.get("page")
        if not page:
            return set()
        own = "%s:page=%s" % (page, page)
        target = page
    else:
        m = re.search(r"plugins/(\w+)/", path)
        target = m.group(1) if m else ("core" if "jsp/admin/" in path else plugin)
        own = "%s:%s" % (target, jsp)
    keys = {"%s:%s=%s" % (target, k, params[k]) for k in ("view", "action") if params.get(k)}
    if container or not keys:
        keys.add(own)
    return keys


def coverage_index(repo):
    """The coverage index of a lutece-e2e clone, generated by its own script."""
    script = pathlib.Path(repo) / "lutece-e2e-tests" / "scripts" / "coverage-index.py"
    if not script.exists():
        sys.exit("macro-impact: %s has no coverage index script (lutece-e2e-tests/scripts/coverage-index.py)" % repo)
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "index.json")
        subprocess.run([sys.executable, "-I", str(script), "--root", str(repo), "--out", out],
                       capture_output=True, text=True, check=True)
        with open(out, encoding="utf-8") as fh:
            return json.load(fh)


def select(index, keys):
    """Runnable tests whose screens meet the keys (`<plugin>:*` meets every screen of the plugin)."""
    out = {}
    for rid, t in index["tests"].items():
        hit = sorted({s for s in t["screens"] for k in keys if s == k or (k.endswith(":*") and s.startswith(k[:-1]))})
        if hit:
            out[rid] = hit
    return out


def report(result):
    """Plain text report: changes, screens, selected tests, uncovered screens, command."""
    lines = ["base %s, head %s, plugin %s, lutece-e2e %s" % (result["base"][:10], result["head"], result["plugin"],
                                                              (result["index_commit"] or "?")[:10]), ""]
    lines.append("Changes")
    for c in result["changes"]:
        lines.append("  %s (%s): %s" % (c["file"], c["note"], ", ".join(sorted(c["keys"])) or "no screen"))
    lines += ["", "Selected tests: %d" % len(result["tests"])]
    for cls, ms in result["classes"].items():
        lines.append("  %-50s %s" % (cls, " ".join(sorted(ms["hits"]))[:150]))
    if result["chained"]:
        lines += ["", "Selected but not played alone: their class runs only as a step of a JUnit suite:"]
        lines += ["  %s (run %s)" % (t, " or ".join(s.rsplit(".", 1)[-1] for s in v["suites"])) for t, v in result["chained"].items()]
    if result["uncovered"]:
        lines += ["", "Screens of the change no macro test goes through (coverage gap, not a proof of safety):"]
        lines += ["  " + k for k in result["uncovered"]]
    if result["tests"]:
        lines += ["", "Run:", "  mvn test -pl lutece-e2e-tests -Dtest='%s' -Dlutece.base.url=<bench url>" %
                  ",".join(result["selectors"])]
    return "\n".join(lines)


def main():
    """Entry point."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project", nargs="?", default=".")
    ap.add_argument("--macro-repo", default=os.environ.get("E2E_MACRO_REPO") or default_macro_repo())
    ap.add_argument("--base")
    ap.add_argument("--head")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--key", action="store_true", help="print the key of the change only (no index, no analysis)")
    a = ap.parse_args()
    root = pathlib.Path(a.project).resolve()
    base = a.base or default_base(root)
    if a.key:
        print(diff_key(root, base, a.head))
        return 0
    if not a.macro_repo:
        sys.exit("macro-impact: no lutece-e2e clone: pass --macro-repo, set E2E_MACRO_REPO, or run lpe2e macro once")
    files = changed_files(root, base, a.head)
    with tempfile.TemporaryDirectory() as snap:
        tree = root
        if a.head:
            tree = pathlib.Path(snap) / root.name
            tree.mkdir()
            archive = subprocess.run(["git", "-C", str(root), "archive", a.head], capture_output=True, check=True).stdout
            subprocess.run(["tar", "-x", "-C", str(tree)], input=archive, check=True)
        result = run(tree, base, a.head, files, a.macro_repo)
    result["diff_key"] = diff_key(root, base, a.head)
    if a.json:
        json.dump(result, sys.stdout, indent=1, ensure_ascii=False, default=sorted)
        print()
    else:
        print(report(result))
    return 0


def run(root, base, head, files, macro_repo):
    """Impact of the changed files read in the tree `root` (the head commit, or the working tree)."""
    project = Project(root)
    changes, keys = [], {}
    for path in sorted(files):
        k, note = project.impact(path, files[path])
        k = project.with_forms(k)
        changes.append({"file": path, "note": note, "keys": sorted(k), "why": k})
        for key, why in k.items():
            keys.setdefault(key, why)
    index = coverage_index(macro_repo)
    tests = select(index, keys)
    chained = {}
    for rid in list(tests):
        suites = index["tests"][rid].get("suites")
        if suites:
            chained[rid] = {"screens": tests.pop(rid), "suites": suites}
    classes = {}
    for rid, hit in tests.items():
        cls = rid.split("#")[0]
        entry = classes.setdefault(cls, {"kind": index["tests"][rid]["kind"], "fqcn": index["tests"][rid]["fqcn"],
                                         "ordered": bool(index["tests"][rid].get("ordered")), "tests": [], "hits": set()})
        entry["tests"].append(rid.split("#")[1])
        entry["hits"] |= set(hit)
    order = {"suite": 0, "test": 1, "brick": 2}
    classes = dict(sorted(classes.items(), key=lambda kv: (order.get(kv[1]["kind"], 3), kv[0])))
    selectors = []
    for cls, e in classes.items():
        total = sum(1 for r in index["tests"] if r.split("#")[0] == cls)
        whole = e["ordered"] or len(e["tests"]) == total
        selectors.append(e["fqcn"] if whole else "%s#%s" % (e["fqcn"], "+".join(sorted(e["tests"]))))
    known = set(index["screens"])
    uncovered = sorted(k for k in keys if not k.endswith(":*") and k not in known)
    return {"base": base, "head": head or "worktree", "plugin": project.plugin, "index_commit": index.get("commit"),
            "changes": changes, "keys": keys, "tests": tests, "uncovered": uncovered, "selectors": selectors,
            "classes": {c: {**e, "hits": sorted(e["hits"])} for c, e in classes.items()}, "chained": chained}


if __name__ == "__main__":
    sys.exit(main())
