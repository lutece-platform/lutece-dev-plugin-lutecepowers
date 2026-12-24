#!/usr/bin/env python3
"""lpe2e macro: the macro tests of lutece-e2e that the change of the project can break, played on the running bench.

1. tools/macro-impact.py turns the diff of the project against its base into the runnable tests of lutece-e2e that go
   through the screens it changes (artifacts/macro/impact.json).
2. Those tests run on the bench, which carries the current sources (a pending hot batch is packaged first).
3. Only when some are red: the base is packaged from a git worktree, laid over the bench site in place of the
   artefact, the JVM restarted, the red tests played again; then the current build is put back and restarted.
4. Each red is sorted: red on the base too (already broken, not this change), or green on the base and red with the
   change (the change broke it: either the behaviour changed on purpose and the test is to be updated, or it is a
   regression of the artefact; the user decides, never the tool). A skipped test proved nothing and is listed.

Writes artifacts/macro/summary.md and artifacts/macro/result.json. Exit 13 when a test is red with the change only.

Environment: E2E_MACRO_REPO (a lutece-e2e clone; default HOME/macro/lutece-e2e, cloned from E2E_MACRO_URL and kept on
its default branch), E2E_MACRO_BASE (the base ref; default: the merge-base with the upstream develop branch), MVN.
"""
import importlib.util
import json
import os
import pathlib
import shutil
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("lpe2e_server", HERE / "server.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

MACRO_URL = os.environ.get("E2E_MACRO_URL", "https://github.com/lutece-platform/lutece-e2e.git")


def macro_repo():
    """The lutece-e2e clone: E2E_MACRO_REPO as given, else the bench's own clone, cloned or brought up to date."""
    given = os.environ.get("E2E_MACRO_REPO")
    if given:
        return pathlib.Path(given).expanduser().resolve()
    repo = S.HOME / "macro" / "lutece-e2e"
    if not (repo / ".git").exists():
        repo.parent.mkdir(parents=True, exist_ok=True)
        if S.sh("git", "clone", "-q", MACRO_URL, str(repo)).returncode:
            sys.exit("macro: cannot clone %s (network, proxy?); set E2E_MACRO_REPO to a local clone" % MACRO_URL)
    elif not S.sh("git", "-C", str(repo), "fetch", "-q", "origin").returncode:
        S.sh("git", "-C", str(repo), "checkout", "-q", "--detach", "origin/HEAD")
    return repo


def mvn():
    """The Maven command of the bench."""
    return os.environ.get("MVN", "mvn").split()


def surefire(repo):
    """Results of the last surefire run of lutece-e2e-tests: Class#method -> (status, message). The class comes from the
    report's file name: a @DisplayName replaces the class name in the testcase element."""
    out = {}
    for f in (repo / "lutece-e2e-tests/target/surefire-reports").glob("TEST-*.xml"):
        try:
            root = ET.parse(f).getroot()
        except ET.ParseError:
            continue
        cls = f.name[len("TEST-"):-len(".xml")].rsplit(".", 1)[-1]
        for tc in root.iter("testcase"):
            name = tc.get("name", "").split("(")[0]
            status, msg = "passed", ""
            for kind in ("failure", "error", "skipped"):
                el = tc.find(kind)
                if el is not None:
                    status, msg = kind if kind != "error" else "failure", (el.get("message") or el.text or "")[:400]
                    break
            out["%s#%s" % (cls, name)] = (status, msg)
    return out


def play(bench, repo, selectors, label):
    """Run the selected tests of lutece-e2e on the bench; their results, the Maven log kept under artifacts/macro. The
    session some tests keep in target/auth-state.json died with the last JVM restart: it goes first."""
    reports = repo / "lutece-e2e-tests/target/surefire-reports"
    shutil.rmtree(reports, ignore_errors=True)
    (repo / "lutece-e2e-tests/target/auth-state.json").unlink(missing_ok=True)
    url = "http://localhost:%d/%s" % (bench.port(), bench.context)
    log = bench.e2e / "artifacts/macro" / ("%s-mvn.log" % label)
    S.log("macro: %d test selector(s) on %s (%s)" % (len(selectors), url, label))
    with open(log, "w") as fh:
        subprocess.run(mvn() + ["-B", "-f", str(repo / "pom.xml"), "-pl", "lutece-e2e-tests", "-am", "test",
                                "-Dtest=" + ",".join(selectors), "-Dsurefire.failIfNoSpecifiedTests=false",
                                "-Dlutece.base.url=" + url, "-Dtest.headless=true"],
                       stdout=fh, stderr=subprocess.STDOUT)
    results = surefire(repo)
    if not results:
        sys.exit("macro: no surefire report after the run, see %s" % log)
    keep = bench.e2e / "artifacts/macro" / label
    shutil.rmtree(keep, ignore_errors=True)
    shutil.copytree(reports, keep)
    return results


def answering(bench):
    """True when the application of the bench answers its login page on the host port."""
    url = "http://localhost:%d/%s/jsp/admin/AdminLogin.jsp" % (bench.port(), bench.context)
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url, timeout=10) as r:
            return r.status == 200
    except OSError:
        return False


def admin_state(bench):
    """The columns of the bench's admin account a test can change (password, its validity, a forced change)."""
    r = S.sh("docker", "exec", S.DB, "mariadb", "-uroot", "-proot", "-N", "-e",
             "SELECT HEX(password), reset_password, IFNULL(password_max_valid_date, 'NULL') FROM `%s`.core_admin_user "
             "WHERE access_code = '%s'" % (bench.db, os.environ.get("E2E_ADMIN", "admin")))
    row = r.stdout.strip().split("\t")
    if r.returncode or len(row) != 3:
        sys.exit("macro: cannot read the admin account of the bench database %s" % bench.db)
    return row


def restore_admin(bench, state):
    """Put the admin account back as it was before the first pass and forget the failed logins: a test of lutece-e2e
    may change the password the bench logs in with, and three failures lock the account for both passes."""
    password, reset, valid = state
    valid = "NULL" if valid == "NULL" else "'%s'" % valid
    S.sql("UPDATE `%s`.core_admin_user SET password = UNHEX('%s'), reset_password = %s, password_max_valid_date = %s "
          "WHERE access_code = '%s'; DELETE FROM `%s`.core_connections_log;"
          % (bench.db, password, reset, valid, os.environ.get("E2E_ADMIN", "admin"), bench.db))
    S.sh("docker", "exec", bench.runner, "python", "/bench/server/runnerd.py", "login")


def current_build(bench):
    """Make sure the bench runs the current sources: a pending hot batch or a stale jar is packaged and restarted."""
    if S.hot_classes(bench) and not S.rebuild(bench):
        sys.exit("macro: mvn package failed on the current sources")


def swap(bench, src):
    """Lay the artefact packaged in `src` over the bench site and restart the JVM."""
    saved = bench.src
    bench.src = src
    try:
        S.put_artefact(bench, S.artifact(src))
    finally:
        bench.src = saved
    S.cmd_restart(bench)


def base_tree(bench, base):
    """A git worktree of the project at the base, packaged; its path."""
    tree = bench.state / "macro-base"
    S.sh("git", "-C", str(bench.src), "worktree", "remove", "--force", str(tree))
    shutil.rmtree(tree, ignore_errors=True)
    if S.sh("git", "-C", str(bench.src), "worktree", "add", "-q", "--detach", str(tree), base).returncode:
        sys.exit("macro: cannot check out the base %s" % base)
    cmd = mvn() + ["-B", "-q", "-f", str(tree / "pom.xml"), "package", "-Dmaven.test.skip=true"]
    if subprocess.run(cmd + ["-o"]).returncode and subprocess.run(cmd).returncode:
        sys.exit("macro: mvn package failed on the base %s" % base)
    return tree


def summary(res):
    """The markdown summary of a macro run."""
    lines = ["# Macro tests of lutece-e2e for this change", "",
             "Base `%s`, lutece-e2e `%s`, %d test(s) selected from %d changed screen(s)." % (
                 res["base"][:12], (res["index_commit"] or "?")[:12], len(res["tests"]), len(res["keys"])), ""]
    groups = (("change", "Red with the change, green on the base: decide whether the behaviour changed on purpose "
                         "(update the test in lutece-e2e, in a pull request tied to this one) or regressed (fix the artefact)"),
              ("preexisting", "Red on the base too: already broken, not by this change"),
              ("skipped", "Skipped: proved nothing"),
              ("passed", "Green"))
    for key, title in groups:
        items = [t for t, v in res["tests"].items() if v["verdict"] == key]
        if not items:
            continue
        lines += ["## %s (%d)" % (title, len(items)), ""]
        for t in sorted(items):
            v = res["tests"][t]
            lines.append("- `%s` — %s%s" % (t, ", ".join(v["screens"])[:200], (": " + v["message"].splitlines()[0][:200]) if v["message"] else ""))
        lines.append("")
    if res["chained"]:
        lines += ["## Not played alone (%d)" % len(res["chained"]), "",
                  "Their class runs only as a step of a JUnit suite that prepares what it needs: play that suite by hand.", ""]
        lines += ["- `%s` — %s; suite: %s" % (t, ", ".join(v["screens"])[:200], ", ".join("`%s`" % s.rsplit(".", 1)[-1] for s in v["suites"]))
                  for t, v in sorted(res["chained"].items())] + [""]
    if res["uncovered"]:
        lines += ["## Changed screens no macro test goes through (%d)" % len(res["uncovered"]), "",
                  "A coverage gap, not a proof of safety.", ""] + ["- `%s`" % k for k in res["uncovered"]] + [""]
    return "\n".join(lines)


def base_selectors(imp, red):
    """Selectors of the red tests for the base pass: a class whose tests run in a set order (@TestMethodOrder) is
    played whole, since each of its tests relies on the ones before it."""
    out = []
    for t in red:
        cls, method = t.split("#")
        c = imp["classes"][cls]
        sel = c["fqcn"] if c.get("ordered") else "%s#%s" % (c["fqcn"], method)
        if sel not in out:
            out.append(sel)
    return out


def main():
    """Entry point."""
    bench = S.Bench()
    out = bench.e2e / "artifacts/macro"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    repo = macro_repo()
    impact_cmd = [sys.executable, "-I", str(S.BENCH / "tools/macro-impact.py"), str(bench.src), "--macro-repo", str(repo),
                  "--json"]
    if os.environ.get("E2E_MACRO_BASE"):
        impact_cmd += ["--base", os.environ["E2E_MACRO_BASE"]]
    impact = subprocess.run(impact_cmd, capture_output=True, text=True)
    if impact.returncode:
        sys.exit("macro: impact failed: " + impact.stderr.strip()[-600:])
    imp = json.loads(impact.stdout)
    (out / "impact.json").write_text(json.dumps(imp, indent=1))
    res = {"base": imp["base"], "diff_key": imp["diff_key"], "index_commit": imp["index_commit"], "keys": sorted(imp["keys"]),
           "uncovered": imp["uncovered"], "chained": imp.get("chained", {}), "tests": {}}
    if not imp["tests"]:
        (out / "result.json").write_text(json.dumps(res, indent=1))
        (out / "summary.md").write_text(summary(res))
        print(summary(res))
        return 0
    if not answering(bench):
        sys.exit("macro: the bench is not running: KEEP=1 lpe2e (or lpe2e up) first")
    current_build(bench)
    S.seed(bench)
    admin = admin_state(bench)
    restore_admin(bench, admin)
    branch = play(bench, repo, imp["selectors"], "branch")
    for t, screens in imp["tests"].items():
        status, msg = branch.get(t, ("missing", "not reported by surefire"))
        res["tests"][t] = {"screens": screens, "branch": status, "message": msg,
                           "verdict": "passed" if status == "passed" else "skipped" if status == "skipped" else "red"}
    red = sorted(t for t, v in res["tests"].items() if v["verdict"] == "red")
    if red:
        tree = base_tree(bench, imp["base"])
        try:
            swap(bench, tree)
            restore_admin(bench, admin)
            base = play(bench, repo, base_selectors(imp, red), "base")
        finally:
            swap(bench, bench.src)
            restore_admin(bench, admin)
            S.sh("git", "-C", str(bench.src), "worktree", "remove", "--force", str(tree))
        for t in red:
            status = base.get(t, ("missing", ""))[0]
            res["tests"][t]["base"] = status
            res["tests"][t]["verdict"] = "change" if status == "passed" else "preexisting"
    (out / "result.json").write_text(json.dumps(res, indent=1))
    (out / "summary.md").write_text(summary(res))
    print(summary(res))
    return 13 if any(v["verdict"] == "change" for v in res["tests"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
