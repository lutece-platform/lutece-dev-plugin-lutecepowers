#!/usr/bin/env bash
# Checks site_check.py on small sites and assembled wars built on the fly: the configuration model (file order inside a
# source, profiles resolved source by source, an empty value masking the key), every SI check on a case it must report
# and on one it must not, the decisions file, the per-environment conversion and the offline gate.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
. "$HERE/../../tools/python.sh"
# The fixtures are written for these parent floors; pinned so a new lutece-global-pom or lutece-site-pom release does
# not move them.
export V8_FLOOR_PARENT=8.0.2 V8_FLOOR_SITE_PARENT=8.0.2
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
python3 - "$HERE/../../tools/site_check.py" "$T" <<'PY'
import os
import pathlib
import re
import runpy
import shutil
import subprocess
import sys
import zipfile

TOOL, ROOT = sys.argv[1], pathlib.Path(sys.argv[2])
failures = []


def write(path, text):
    """Writes a file, creating its directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="latin-1")


def jar(path, entries):
    """Writes a jar holding the given name -> text entries."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        for n, t in entries.items():
            z.writestr(n, t)


def config_source_class(name, ordinal):
    """A minimal class file whose getOrdinal( ) returns the ordinal with sipush, as javac compiles a constant."""
    import struct
    utf = lambda t: b"\x01" + struct.pack(">H", len(t)) + t.encode()
    pool = [utf(name.replace(".", "/")), b"\x07\x00\x01", utf("java/lang/Object"), b"\x07\x00\x03",
            utf("getOrdinal"), utf("()I"), utf("Code")]
    code = b"\x11" + struct.pack(">h", ordinal) + b"\xac"
    attr = struct.pack(">HHI", 1, 1, len(code)) + code + struct.pack(">HH", 0, 0)
    method = struct.pack(">HHHH", 0x0001, 5, 6, 1) + struct.pack(">HI", 7, len(attr)) + attr
    return (b"\xca\xfe\xba\xbe" + struct.pack(">HHH", 0, 52, len(pool) + 1) + b"".join(pool) +
            struct.pack(">HHHHH", 0x0021, 2, 4, 0, 0) + struct.pack(">H", 1) + method + struct.pack(">H", 0))


def org_config_jar(path, properties):
    """A jar shipping a ConfigSource at ordinal 180 and its properties file, like an organisation's configuration library."""
    jar(path, {"META-INF/services/org.eclipse.microprofile.config.spi.ConfigSource": "org.example.OrgConfigSource\n",
               "org/example/OrgConfigSource.class": config_source_class("org.example.OrgConfigSource", 180),
               "org-config.properties": properties})


def war(name, core="8.0.2", extra=None):
    """An assembled site: a core jar, the seven root files, a plugin descriptor."""
    w = ROOT / name
    jar(w / f"WEB-INF/lib/lutece-core-{core}.jar", {"META-INF/maven/fr.paris.lutece/lutece-core/pom.properties":
        f"groupId=fr.paris.lutece\nartifactId=lutece-core\nversion={core}\n", "fr/paris/lutece/portal/Core.class": ""})
    write(w / "WEB-INF/conf/config.properties", "a.base=core\nmail.noreply.email=noreply@nowhere.org\n")
    write(w / "WEB-INF/plugins/forms.xml", "<plug-in><name>forms</name><version>4.0.0</version><db-pool-required>1</db-pool-required></plug-in>")
    for rel, text in (extra or {}).items():
        write(w / rel, text)
    return w


def run(*args):
    """Runs the tool; returns (exit code, output)."""
    r = subprocess.run([sys.executable, TOOL, *map(str, args)], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def expect(name, cond, output):
    """Records a failed expectation with the output that disproves it."""
    print(("PASS: " if cond else "FAIL: ") + name)
    if not cond:
        failures.append(name)
        print(output)


def site(name, pom_extra="", files=None):
    """A v8 site: parent, BOM import, a starter, and its webapp files; committed in a git repository."""
    s = ROOT / name
    write(s / "pom.xml", f"""<project xmlns="http://maven.apache.org/POM/4.0.0"><modelVersion>4.0.0</modelVersion>
<parent>
<groupId>fr.paris.lutece.tools</groupId><artifactId>lutece-site-pom</artifactId><version>8.0.2</version>
</parent>
<artifactId>{name}</artifactId><packaging>lutece-site</packaging><version>1.0.0</version>
<dependencyManagement><dependencies><dependency><groupId>fr.paris.lutece.starters</groupId><artifactId>lutece-bom</artifactId>
<version>8.0.0</version><type>pom</type><scope>import</scope></dependency></dependencies></dependencyManagement>
<dependencies><dependency><groupId>fr.paris.lutece.starters</groupId><artifactId>forms-starter</artifactId><version>8.0.0</version></dependency>
{pom_extra}</dependencies></project>""")
    for rel, text in (files or {}).items():
        write(s / rel, text)
    return s


write(ROOT / "bom.pom", """<project xmlns="http://maven.apache.org/POM/4.0.0"><properties><lutece.plugin-forms.version>4.0.0</lutece.plugin-forms.version></properties>
<dependencyManagement><dependencies><dependency><groupId>fr.paris.lutece.plugins</groupId><artifactId>plugin-forms</artifactId>
<version>${lutece.plugin-forms.version}</version><type>lutece-plugin</type></dependency></dependencies></dependencyManagement></project>""")
BOM = ROOT / "bom.pom"

w = war("order", extra={"WEB-INF/conf/override/lutece.properties": "k=from-lutece\n",
                        "WEB-INF/conf/override/plugins/x.properties": "k=from-plugins\n",
                        "WEB-INF/conf/plugins/b.properties": "p=b\nq=plugin\n", "WEB-INF/conf/plugins/a.properties": "p=a\n",
                        "WEB-INF/conf/themes/t.properties": "q=theme\n",
                        "WEB-INF/conf/override/profiles.properties": "e=\n%dev.d=dev\n",
                        "WEB-INF/conf/plugins/z.properties": "e=default\nd=plain\n"})
rc, out = run("config", w)
expect("v8: inside a source the last file loaded wins: override/plugins after override/, themes after plugins, then alphabetical",
       "k=from-plugins" in out and "q=theme" in out and "p=b" in out, out)
expect("an empty value masks the key of a lower source", "e=<masked: empty value>" in out, out)
org_config_jar(w / "WEB-INF/lib/library-orgconfig-1.0.0.jar", "d=env\n%dev.k=env-dev\nmylutece.authentication.class=fr.paris.lutece.plugins.x.Missing\n")
rc, out = run("config", w, "--profile", "dev")
expect("profiles resolve source by source: %dev in the override source wins over the ConfigSource", "d=dev" in out, out)
expect("a plain key of a higher source wins over a %dev key of a lower one", "k=from-plugins" in out, out)
rc, out = run("config", war("v7", core="7.1.8", extra={"WEB-INF/conf/override/plugins/x.properties": "k=from-plugins\n",
                                                          "WEB-INF/conf/override/lutece.properties": "k=from-lutece\n"}))
expect("v7: override/plugins is loaded last and wins", "k=from-plugins" in out, out)

s = site("s1", files={"webapp/WEB-INF/conf/override/profiles-config.properties": "mylutece.authentication.class=fr.paris.lutece.plugins.x.Missing\nrec.a.base=1\n",
                      "webapp/WEB-INF/conf/override/plugins/workflow-notifygru_context.xml": "<beans><bean id='a' class='x.Y'/></beans>",
                      "webapp/WEB-INF/conf/db.properties": "portal.poolservice=fr.paris.lutece.util.pool.service.C3p0ConnectionService\nportal.password=secret\n",
                      "src/conf/prod/WEB-INF/conf/override/x.properties": "a=1\n",
                      "src/java/fr/paris/lutece/Foo.java": "class Foo {}",
                      "src/sql/site/init.sql": "insert into x values (1);\n",
                      "src/sql/plugins/s1/plugin/init_db_s1.sql": "insert into x values (1);\n",
                      "webapp/WEB-INF/templates/skin/site/page.html": "<#assign x = 'a'?new()>"})
w1 = war("w1", extra={"WEB-INF/conf/override/profiles-config.properties": "mylutece.authentication.class=fr.paris.lutece.plugins.x.Missing\nrec.a.base=1\nldap.initialContextProvider=com.sun.jndi.ldap.LdapCtxFactory\n"})
rc, out = run("check", s, "--war", w1, "--bom", BOM, "--m2", ROOT / "m2")
for code, what in (("FAIL [SI28]", "a class the war does not ship"), ("FAIL [SI20]", "a Spring context with a bean"),
                   ("FAIL [SI22]", "a C3p0 pool"), ("WARN [SI24]", "a password in db.properties"),
                   ("FAIL [SI09]", "a per-environment conf directory"), ("FAIL [SI10]", "Java in a site"),
                   ("FAIL [SI12] src/sql/site/init.sql", "an SQL path Liquibase never reads"),
                   ("FAIL [SI12] src/sql/plugins/s1/plugin/init_db_s1.sql", "an SQL file without the Liquibase header"),
                   ("FAIL [SI52]", "?new in a template"), ("WARN [SI29]", "a profile name without %"),
                   ("WARN [SI30]", "a secret in the overlay"), ("FAIL [SI44]", "a war without plugins.dat")):
    expect(f"check reports {what} ({code})", code in out, out)
expect("check exits 1 on a FAIL", rc == 1, out)
expect("SI28 leaves a class of the JDK", "LdapCtxFactory" not in out, out)

s2 = site("s2", files={"webapp/WEB-INF/conf/override/profiles-config.properties": "a.base=site\n",
                       "webapp/WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\n"})
w2 = war("w2", extra={"WEB-INF/conf/override/profiles-config.properties": "a.base=site\n",
                      "WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\n"})
rc, out = run("check", s2, "--war", w2, "--bom", BOM, "--m2", ROOT / "m2")
expect("a clean v8 site passes (exit 0, no FAIL, no WARN)", rc == 0 and "FAIL [" not in out and "WARN [" not in out, out)
s3 = site("s3", pom_extra="""<dependency><groupId>fr.paris.lutece</groupId><artifactId>lutece-core</artifactId><version>[8.0.2-beta-04]</version><type>lutece-core</type></dependency>
<dependency><groupId>fr.paris.lutece.plugins</groupId><artifactId>plugin-x</artifactId><version>[2.0.0]</version><type>lutece-plugin</type></dependency>
<dependency><groupId>fr.paris.lutece.plugins</groupId><artifactId>plugin-y</artifactId><version>[2.0.0,)</version><type>lutece-plugin</type></dependency>""")
rc, out = run("check", s3, "--war", w2, "--bom", BOM, "--m2", ROOT / "m2")
expect("SI03 warns on a lutece-core the imported BOM manages", "WARN [SI03]" in out, out)
expect("SI07 warns on an open range", "WARN [SI07] pom.xml: plugin-y [2.0.0,)" in out, out)
expect("SI07 leaves a hard pin [x]", "plugin-x" not in out and "lutece-core [8.0.2-beta-04]: a range" not in out, out)
nobom = s3 / "pom.xml"
nobom.write_text(re.sub(r"<dependencyManagement>.*?</dependencyManagement>", "", nobom.read_text(encoding="latin-1"), flags=re.S)
                 .replace("</project>", "<properties><lutece.plugin-x.version>2.0.0</lutece.plugin-x.version></properties></project>"), encoding="latin-1")
rc, out = run("check", s3, "--war", w2, "--bom", BOM, "--m2", ROOT / "m2")
expect("SI02 warns, not fails, on a site with no lutece-bom import", "WARN [SI02] pom.xml: no lutece-bom import" in out and "FAIL [SI02]" not in out, out)
expect("SI03 leaves the lutece-core a site with no BOM pins", "[SI03]" not in out, out)
expect("SI08 leaves a lutece.*.version property of a site with no BOM", "[SI08]" not in out, out)
twice = nobom.read_text(encoding="latin-1").replace("<dependencies>", """<dependencyManagement><dependencies>
<dependency><groupId>fr.paris.lutece.starters</groupId><artifactId>lutece-bom</artifactId><version>8.0.0</version><type>pom</type><scope>import</scope></dependency>
<dependency><groupId>fr.paris.lutece.starters</groupId><artifactId>lutece-bom</artifactId><version>8.0.1</version><type>pom</type><scope>import</scope></dependency>
</dependencies></dependencyManagement><dependencies>""", 1)
nobom.write_text(twice, encoding="latin-1")
rc, out = run("check", s3, "--war", w2, "--bom", BOM, "--m2", ROOT / "m2")
expect("SI02 fails on two lutece-bom imports", "FAIL [SI02] pom.xml: 2 lutece-bom imports" in out, out)
w3 = war("w3", extra={"WEB-INF/plugins/plugins.dat": "old.installed=1\n"})
rc, out = run("check", s2, "--war", w3, "--bom", BOM, "--m2", ROOT / "m2")
expect("a descriptor without its plugins.dat line is reported (SI40)", "WARN [SI40] plugins.dat: forms" in out, out)
expect("a plugins.dat line without descriptor is reported (SI41)", "WARN [SI41] plugins.dat: old" in out, out)

subprocess.run(["git", "init", "-q", str(s2)], check=True)
subprocess.run(["git", "-C", str(s2), "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], check=True)
write(s2 / "webapp/WEB-INF/templates/skin/site/footer.html", "<footer>v7</footer>")
subprocess.run(["git", "-C", str(s2), "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], check=True)
subprocess.run(["git", "-C", str(s2), "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "before"], check=True)
(s2 / "webapp/WEB-INF/templates/skin/site/footer.html").unlink()
before = war("before", extra={"WEB-INF/conf/override/profiles-config.properties": "a.base=site\nsms.server=@contact-everyone.fr\n%rec.url=x\n",
                              "WEB-INF/plugins/address.xml": "<plug-in><name>address</name><version>1.0</version></plug-in>",
                              "WEB-INF/plugins/plugins.dat": "forms.installed=1\n"})
org_config_jar(w2 / "WEB-INF/lib/library-orgconfig-1.0.0.jar", "mail.noreply.email=noreply@example.org\n")
rc, out = run("check", s2, "--war", w2, "--before", before, "--before-ref", "HEAD", "--bom", BOM, "--m2", ROOT / "m2")
expect("a key the site set before and no longer sets is reported (SI80)", "FAIL [SI80] sms.server" in out, out)
expect("a value an added ConfigSource changes is reported (SI80)", "FAIL [SI80] mail.noreply.email" in out and "library-orgconfig" in out, out)
expect("a plugin no longer shipped is reported (SI81)", "FAIL [SI81] plugin address" in out, out)
expect("a site file no longer shipped is reported (SI82)", "FAIL [SI82] webapp/WEB-INF/templates/skin/site/footer.html" in out, out)
expect("a profile the site no longer names is reported (SI84)", "FAIL [SI84] profile rec" in out, out)
dec = ROOT / "decisions.md"
write(dec, "- key sms.server: moved to the pack, same value, checked in the pack war\n"
           "- key mail.noreply.email: the organisation default replaces the core default on purpose\n"
           "- key url: rec is renamed dev, the environment sets MP_CONFIG_PROFILE=dev (asked to the ops team)\n"
           "- plugin address: no form of the site uses an address field (checked in the database)\n"
           "- file WEB-INF/templates/skin/site/footer.html: the v8 theme footer carries the same links\n"
           "- profile rec: renamed dev, MP_CONFIG_PROFILE=dev confirmed for the environment\n"
           "- key too.short: ok\n")
rc, out = run("check", s2, "--war", w2, "--before", before, "--before-ref", "HEAD", "--decisions", dec, "--bom", BOM, "--m2", ROOT / "m2")
expect("every difference answered by a decision passes (SI80)", "PASS [SI80]" in out and "FAIL [SI8" not in out, out)
secret_before = war("secret-before", extra={"WEB-INF/conf/override/x.properties": "elastic.server.pwd=S3cr3tValue\n"})
secret_after = war("secret-after")
rc, out = run("check", s2, "--war", secret_after, "--before", secret_before, "--bom", BOM, "--m2", ROOT / "m2")
expect("a secret is never printed, only reported (SI80)", "FAIL [SI80] elastic.server.pwd" in out and "S3cr3tValue" not in out, out)
rc, out = run("config", secret_before)
expect("config never prints a secret", "elastic.server.pwd=" in out and "S3cr3tValue" not in out, out)

env = site("env", files={"src/conf/rec/WEB-INF/conf/override/plugins/a.properties": "same=1\nurl=https://rec\nldap.password=s3cr3t\n",
                         "src/conf/prod/WEB-INF/conf/override/plugins/a.properties": "same=1\nurl=https://prod\nldap.password=pr0d\n",
                         "src/conf/prod/WEB-INF/conf/override/plugins/x_context.xml": "<beans/>",
                         "src/conf/prod/WEB-INF/conf/override/log.properties": "rootLogger.level=info\n"})
rc, out = run("envconf", env)
expect("envconf keeps a shared value as a plain key", "\nsame=1" in out, out)
expect("envconf writes a differing value as %<env>.key", "%prod.url=https://prod" in out and "%rec.url=https://rec" in out, out)
write(env / "webapp/WEB-INF/conf/override/profiles-config.properties", out.split("UNCONVERTED")[0])
rc2, again = run("envconf", env)
expect("envconf run again on its own output adds nothing (a profile key of the site is not an environment value)",
       again.count("%prod.url=https://prod") == 1, again)
expect("envconf never copies a secret", "s3cr3t" not in out and "pr0d" not in out and "SECRET not copied" in out, out)
expect("envconf lists what it cannot convert", "UNCONVERTED src/conf/prod/WEB-INF/conf/override/plugins/x_context.xml" in out, out)
expect("envconf leaves log.properties out: log4j configuration, not Lutece keys", "rootLogger" not in out.split("UNCONVERTED")[0] and "UNCONVERTED src/conf/prod/WEB-INF/conf/override/log.properties" in out, out)

gw = war("gate", core="7.1.8")
jar(gw / "WEB-INF/lib/plugin-forms-3.0.0.jar", {"META-INF/maven/fr.paris.lutece.plugins/plugin-forms/pom.properties":
    "groupId=fr.paris.lutece.plugins\nartifactId=plugin-forms\nversion=3.0.0\n"})
jar(gw / "WEB-INF/lib/plugin-old-1.0.0.jar", {"META-INF/maven/fr.paris.lutece.plugins/plugin-old/pom.properties":
    "groupId=fr.paris.lutece.plugins\nartifactId=plugin-old\nversion=1.0.0\n"})
java17 = b"\xca\xfe\xba\xbe\x00\x00\x00\x3d"
jar(gw / "WEB-INF/lib/plugin-next-2.0.0.jar", {"META-INF/maven/fr.paris.lutece.plugins/plugin-next/pom.properties":
    "groupId=fr.paris.lutece.plugins\nartifactId=plugin-next\nversion=2.0.0\n", "fr/paris/lutece/plugins/next/A.class": java17})
jar(gw / "WEB-INF/lib/thirdparty-1.0.0.jar", {"META-INF/maven/org.example/thirdparty/pom.properties":
    "groupId=org.example\nartifactId=thirdparty\nversion=1.0.0\n", "org/example/A.class": java17})
rc, out = run("gate", gw, "--bom", BOM, "--offline")
expect("gate: a BOM-managed artefact is fine, another one blocks (exit 1)", rc == 1 and "BOM        plugin-forms" in out and "NO-V8      plugin-old" in out, out)
expect("gate: a Lutece jar built for Java 17 in a v7 war is a drift", "DRIFT      plugin-next-2.0.0.jar" in out, out)
expect("gate: a third-party jar built for Java 17 is no drift", "thirdparty" not in out, out)
write(ROOT / "bom-snapshot.pom", """<project xmlns="http://maven.apache.org/POM/4.0.0"><dependencyManagement><dependencies><dependency>
<groupId>fr.paris.lutece.plugins</groupId><artifactId>plugin-forms</artifactId><version>4.0.1-SNAPSHOT</version><type>lutece-plugin</type>
</dependency></dependencies></dependencyManagement></project>""")
rc, out = run("gate", gw, "--bom", ROOT / "bom-snapshot.pom", "--offline")
expect("gate: an artefact the BOM manages as a snapshot is counted as a snapshot",
       "SNAPSHOT   plugin-forms" in out and "managed by lutece-bom as a snapshot" in out and "1 with a Lutece 8 snapshot only" in out, out)

s3 = site("s3", files={"src/main/liberty/config/server.xml": '<server><variable name="a.base" value="x"/><library><fileset dir="lib" includes="mysql-connector-*.jar"/></library></server>',
                       "webapp/WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\n"})
w4 = war("w4", extra={"WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\n"})
jar(w4 / "WEB-INF/lib/mariadb-java-client-3.5.1.jar", {"org/mariadb/jdbc/Driver.class": ""})
rc, out = run("check", s3, "--war", w4, "--bom", BOM, "--m2", ROOT / "m2")
expect("a Liberty variable named like a key of the site is reported (SI31)", "WARN [SI31]" in out and "a.base" in out, out)
expect("a driver fileset matching no jar of the war is reported (SI25)", "FAIL [SI25]" in out and "mysql-connector" in out, out)
expect("a server.xml without mpTelemetry is reported (SI33)", "WARN [SI33]" in out and "mpTelemetry-2.0" in out, out)
s5 = site("s5", files={"src/main/liberty/config/server.xml": '<server><featureManager><feature>mpTelemetry-2.0</feature></featureManager>'
                       '<mpTelemetry source="message, trace, ffdc"/></server>'})
rc, out = run("check", s5, "--bom", BOM, "--m2", ROOT / "m2")
expect("a server.xml exporting logs, traces and FFDC through mpTelemetry passes (SI33)", "SI33" not in out, out)
s6 = site("s6", files={"src/main/liberty/config/server.xml": '<server><featureManager><feature>mpTelemetry-2.0</feature></featureManager>'
                       '<mpTelemetry source="trace"/></server>'})
rc, out = run("check", s6, "--bom", BOM, "--m2", ROOT / "m2")
expect("an mpTelemetry source without message is reported (SI33)", "WARN [SI33]" in out and "message, trace, ffdc" in out, out)
rc, out = run("plugins-dat", w4)
expect("plugins-dat writes the descriptor names and their pools", out.split() == ["core_extensions.installed=1", "forms.installed=1", "forms.pool=portal"], out)
dump, envf = ROOT / "dump.txt", ROOT / "env.txt"
write(dump, "a.base=core\nmail.noreply.email=from-env\n")
write(envf, "MAIL_NOREPLY_EMAIL=from-env\n")
rc, out = run("config", w4, "--against", dump, "--env", envf)
expect("the model with the container environment agrees with the dump (SI87)", rc == 0 and "0 disagreement" in out, out)
rc, out = run("config", w4, "--against", dump)
expect("without the environment the model disagrees with the dump (SI87)", rc == 1 and "WARN [SI87] mail.noreply.email" in out, out)
scan = subprocess.run(["bash", str(pathlib.Path(TOOL).with_name("scan-project.sh")), "."], cwd=ROOT / "env", capture_output=True, text=True)
expect("scan-project reads a site without src/java as type site", '"type": "site"' in scan.stdout, scan.stdout + scan.stderr)

s4 = site("s4", files={"webapp/WEB-INF/conf/override/plugins/filegenerator.properties": "temporaryfiles.max.size=2147483647\n",
                       "webapp/WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\n"})
w5 = war("w5", extra={"WEB-INF/conf/plugins/filegenerator.properties": "filegenerator.temporaryfiles.max.size=16777215\n",
                      "WEB-INF/conf/override/plugins/filegenerator.properties": "temporaryfiles.max.size=2147483647\n",
                      "WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\n"})
rc, out = run("check", s4, "--war", w5, "--bom", BOM, "--m2", ROOT / "m2")
expect("a renamed key whose site value differs from the new default fails (SI27)",
       "FAIL [SI27] temporaryfiles.max.size" in out and "filegenerator.temporaryfiles.max.size" in out, out)

sp = site("sp", files={"src/conf/prod/WEB-INF/conf/override/plugins/oauth2_context.xml":
    '<beans><bean id="oauth2.client" class="x.C"><property name="clientId" value="ID-1"/>'
    '<property name="clientSecret" value="t0pS3cret"/></bean>'
    '<bean id="app.dataClient" class="x.D"><property name="scope"><list><value>openid</value><value>profile</value></list></property></bean></beans>',
    "src/conf/rec/WEB-INF/override/plugins/oauth2_context.xml": '<beans><bean id="oauth2.client" class="x.C"><property name="clientId" value="REC"/></bean></beans>'})
wsp = war("wsp", extra={"WEB-INF/conf/plugins/oauth2.properties": "oauth2.client.clientId=\noauth2.client.clientSecret=\napp.dataclient.main.scopes=\n"})
rc, out = run("spring", sp, "--war", wsp)
expect("spring writes <bean id>.<property> under the profile of its environment", "%prod.oauth2.client.clientId=ID-1" in out, out)
expect("spring never copies a secret", "t0pS3cret" not in out and "SECRET not copied" in out, out)
expect("spring proposes renamed keys as candidates (scope -> scopes)", "candidates: app.dataclient.main.scopes" in out, out)
expect("spring does not convert a context v7 never read", "NOT CONVERTED src/conf/rec/WEB-INF/override/plugins/oauth2_context.xml" in out and "REC" not in out.split("NOT CONVERTED")[0], out)

rb = site("rb", files={"webapp/WEB-INF/templates/admin/x.html": "a\nSITE\nc\n", "webapp/WEB-INF/templates/admin/y.html": "SITE-Y\n"})
m2 = ROOT / "m2rb"
def plugin_zip(ver, files):
    """A plugin jar and its webapp zip in a local repository."""
    base = m2 / f"fr/paris/lutece/plugins/plugin-p/{ver}"
    jar(base / f"plugin-p-{ver}-webapp.zip", files)
    return base
plugin_zip("1.0", {"WEB-INF/templates/admin/x.html": "a\nb\nc\n", "WEB-INF/templates/admin/y.html": "old\n"})
plugin_zip("2.0", {"WEB-INF/templates/admin/x.html": "a0\na\nb\nc\n", "WEB-INF/templates/admin/y.html": "new\n"})
wb, wa = war("rb-before"), war("rb-after")
for w, ver in ((wb, "1.0"), (wa, "2.0")):
    jar(w / f"WEB-INF/lib/plugin-p-{ver}.jar", {"META-INF/maven/fr.paris.lutece.plugins/plugin-p/pom.properties":
        f"groupId=fr.paris.lutece.plugins\nartifactId=plugin-p\nversion={ver}\n"})
rc, out = run("rebase", rb, "--before", wb, "--before-m2", m2, "--war", wa, "--m2", m2, "--write")
expect("rebase replays a site change on the new upstream when it applies cleanly", "CLEAN      WEB-INF/templates/admin/x.html" in out
       and (rb / "webapp/WEB-INF/templates/admin/x.html").read_text() == "a0\na\nSITE\nc\n", out)
expect("rebase reports a conflict and writes it apart", "CONFLICT   WEB-INF/templates/admin/y.html" in out
       and (rb / "webapp/WEB-INF/templates/admin/y.html.conflict").exists() and rc == 1, out)

desc = lambda n, v: f"<plug-in><name>{n}</name><version>{v}</version></plug-in>"
rn = war("rename-dat", extra={"WEB-INF/plugins/newpdf.xml": desc("workflow-newpdf", "2.0.2"),
    "WEB-INF/plugins/plugins.dat": "forms.installed=1\nforms.pool=portal\nworkflow-oldpdf.installed=1\ncore_extensions.installed=1\n",
    "WEB-INF/classes/sql/plugins/workflow/modules/newpdf/plugin/create_db_workflow-oldpdf.sql": "CREATE TABLE t (id int);\n"})
rc, out = run("check", site("rename-dat-site"), "--war", rn)
expect("SI43 fails a plugins.dat line naming a renamed plugin by its former name",
       "FAIL [SI43] plugins.dat: workflow-oldpdf.installed=1 names the former name of workflow-newpdf" in out
       and "SI41] plugins.dat: workflow-oldpdf" not in out and "SI40] plugins.dat: workflow-newpdf" not in out, out)

tb = war("tk-before", core="7.1.5", extra={
    "WEB-INF/plugins/forms.xml": desc("forms", "3.1.3"), "WEB-INF/plugins/legacy.xml": desc("legacy", "2.3.4"),
    "WEB-INF/plugins/oldpdf.xml": desc("workflow-oldpdf", "1.1.0"),
    "WEB-INF/sql/plugins/workflow/modules/oldpdf/plugin/create_db_workflow-oldpdf.sql": "CREATE TABLE workflow_task_pdf_cf (id int);\n"})
ta = war("tk-after", extra={
    "WEB-INF/plugins/legacy.xml": desc("legacy", "2.3.5"), "WEB-INF/plugins/newpdf.xml": desc("workflow-newpdf", "2.0.2"),
    "WEB-INF/plugins/brandnew.xml": desc("brandnew", "1.0.0"),
    "WEB-INF/classes/sql/upgrade/update_db_lutece_core-7.9.9-8.0.0.sql": "DROP TABLE IF EXISTS core_theme;\nCREATE TABLE core_theme (code varchar(50));\n"
        "DROP TABLE IF EXISTS core_xsl_export;\nALTER TABLE core_portlet ADD COLUMN id_template int;\n"
        "DELETE FROM core_datastore WHERE entity_key LIKE 'portal.theme.site_property.%';\n"
        "DELETE FROM core_datastore WHERE entity_key = 'theme.fav';\nINSERT INTO core_datastore VALUES ('theme.fav', '0');\n",
    "WEB-INF/classes/sql/themes/mytheme/init_db_theme_mytheme.sql": "INSERT INTO core_theme VALUES ('mytheme');\n"
        "INSERT INTO core_datastore VALUES ('portal.theme.site_property.Url.x', 'y');\nINSERT INTO core_datastore VALUES ('theme.fav', '0');\n",
    "WEB-INF/classes/sql/plugins/forms/upgrade/update_db_forms-3.1.3-4.0.0.sql": "UPDATE forms_form SET a = 1 WHERE b IN (SELECT id_portlet FROM core_portlet);\n",
    "WEB-INF/classes/sql/plugins/legacy/upgrade/update_db_legacy-2.3.4-2.3.5.sql": "INSERT INTO core_xsl_export VALUES (1);\n",
    "WEB-INF/classes/sql/plugins/workflow/modules/newpdf/plugin/create_db_workflow-newpdf.sql": "DROP TABLE IF EXISTS workflow_task_pdf_cf;\nCREATE TABLE workflow_task_pdf_cf (id int);\n",
    "WEB-INF/sql/plugins/workflow/modules/newpdf/plugin/prerun_db_workflow-newpdf.sql": "-- liquibase formatted sql\n"})
rc, out = run("takeover", tb, ta, "--out", ROOT / "tk")
core_sql = (ROOT / "tk/takeover-1-core.sql").read_text()
comp_sql = (ROOT / "tk/takeover-2-components.sql").read_text()
expect("SI13 leaves a theme script needing a table the core upgrade creates: the core scripts run first",
       "uses core_theme" not in out and "datastore key(s)" not in out, out)
expect("SI13 fails a component upgrade using a table the core upgrade drops",
       "FAIL [SI13] sql/plugins/legacy/upgrade/update_db_legacy-2.3.4-2.3.5.sql: uses core_xsl_export" in out and rc == 1, out)
expect("SI13 does not flag a script naming an altered table without the added column", "update_db_forms-3.1.3-4.0.0" not in out, out)
expect("SI13 names a key a component inserts without a delete while the core upgrade inserts it, the plan deletes it first",
       "WARN [SI13] sql/themes/mytheme/init_db_theme_mytheme.sql: inserts theme.fav without deleting it first" in out
       and "DELETE FROM core_datastore WHERE entity_key = 'theme.fav';" in comp_sql, out + comp_sql)
expect("SI14 names a renamed component whose create script re-creates the former tables",
       "WARN [SI14] workflow-newpdf: renamed from workflow-oldpdf" in out, out)
expect("the core pass sets the core to its v7 version and every component above any script",
       "'core.plugins.status.core.version', '7.1.5'" in core_sql and "'core.plugins.status.forms.version', '2147483647'" in core_sql
       and "'core.theme.status.mytheme.version', '2147483647'" in core_sql, core_sql)
expect("the components pass restores v7 versions, removes new ones and moves a renamed component",
       "'core.plugins.status.forms.version', '3.1.3'" in comp_sql and "'core.plugins.status.legacy.version', '2.3.4'" in comp_sql
       and "DELETE FROM core_datastore WHERE entity_key = 'core.plugins.status.brandnew.version';" in comp_sql
       and "REPLACE(entity_key, 'core.plugins.status.workflow-oldpdf.', 'core.plugins.status.workflow-newpdf.')" in comp_sql
       and "'core.plugins.status.workflow-newpdf.version', '1.1.0'" in comp_sql
       and "DELETE FROM core_datastore WHERE entity_key = 'core.theme.status.mytheme.version';" in comp_sql, comp_sql)


def compiled_jar(path, sources):
    """A jar of the classes javac compiles from the given name -> source entries, against stubs of the CDI annotations."""
    src, out = ROOT / ("src-" + path.stem), ROOT / ("cls-" + path.stem)
    stubs = {"jakarta/inject/Named.java": "package jakarta.inject; import java.lang.annotation.*; "
             "@Retention(RetentionPolicy.RUNTIME) public @interface Named { String value() default \"\"; }",
             "jakarta/enterprise/context/RequestScoped.java": "package jakarta.enterprise.context; import java.lang.annotation.*; "
             "@Retention(RetentionPolicy.RUNTIME) public @interface RequestScoped { }",
             "jakarta/enterprise/inject/Alternative.java": "package jakarta.enterprise.inject; import java.lang.annotation.*; "
             "@Retention(RetentionPolicy.RUNTIME) public @interface Alternative { }"}
    for rel, text in {**stubs, **sources}.items():
        write(src / rel, text)
    subprocess.run(["javac", "-d", str(out), *map(str, src.rglob("*.java"))], check=True)
    jar(path, {str(f.relative_to(out)): f.read_bytes() for f in out.rglob("*.class") if "jakarta" not in f.parts})


bean = lambda pkg, ann: {f"{pkg.replace('.', '/')}/CommentJspBean.java": f"package {pkg}; {ann} public class CommentJspBean {{ }}"}
cdi = war("cdi")
compiled_jar(cdi / "WEB-INF/lib/plugin-a-1.0.0.jar", bean("org.wf", "@jakarta.enterprise.context.RequestScoped @jakarta.inject.Named"))
compiled_jar(cdi / "WEB-INF/lib/module-b-1.0.0.jar", bean("org.ext", "@jakarta.enterprise.context.RequestScoped @jakarta.inject.Named"))
compiled_jar(cdi / "WEB-INF/lib/plugin-alt-1.0.0.jar", bean("org.alt", "@jakarta.enterprise.context.RequestScoped @jakarta.enterprise.inject.Alternative @jakarta.inject.Named( \"x\" )")
             | {"org/plain/X.java": "package org.plain; @jakarta.enterprise.context.RequestScoped @jakarta.inject.Named( \"x\" ) public class X { }"})
rc, out = run("check", site("cdi-site"), "--war", cdi)
expect("SI88 fails two plain beans named alike by default in two plugins (WELD-001414)",
       "FAIL [SI88] CDI bean name commentJspBean carried by org.ext.CommentJspBean" in out and "org.wf.CommentJspBean" in out, out)
expect("SI88 leaves an alternative sharing the name of a plain bean", "bean name x " not in out, out)

pm = ROOT / "m2-parents"
write(pm / "fr/paris/lutece/tools/lutece-site-pom/8.0.2/lutece-site-pom-8.0.2.pom", """<project xmlns="http://maven.apache.org/POM/4.0.0">
<parent><groupId>fr.paris.lutece.tools</groupId><artifactId>lutece-global-pom</artifactId><version>8.0.2</version></parent></project>""")
write(pm / "fr/paris/lutece/tools/lutece-global-pom/8.0.2/lutece-global-pom-8.0.2.pom", """<project xmlns="http://maven.apache.org/POM/4.0.0">
<dependencyManagement><dependencies><dependency><groupId>org.apache.logging.log4j</groupId><artifactId>log4j-core</artifactId>
<version>2.25.0</version></dependency></dependencies></dependencyManagement></project>""")
profiled = site("profiled", pom_extra="""</dependencies><profiles><profile><id>local</id><dependencies>
<dependency><groupId>org.example</groupId><artifactId>local-only</artifactId><scope>provided</scope></dependency>
<dependency><groupId>org.apache.logging.log4j</groupId><artifactId>log4j-core</artifactId><scope>provided</scope></dependency>
</dependencies></profile></profiles><dependencies>""")
rc, out = run("check", profiled, "--bom", BOM, "--m2", pm)
expect("SI06 fails a profile dependency without a version nobody manages, whatever its scope",
       "FAIL [SI06] pom.xml (profile local): local-only has no version" in out, out)
expect("SI06 leaves a neutralised dependency the parent poms manage", "log4j-core" not in out, out)
write(pm / "fr/paris/lutece/tools/lutece-global-pom/8.0.2/lutece-global-pom-8.0.2.pom", """<project xmlns="http://maven.apache.org/POM/4.0.0">
<properties><log4j-bom.version>2.26.1</log4j-bom.version></properties>
<dependencyManagement><dependencies><dependency><groupId>org.apache.logging.log4j</groupId><artifactId>log4j-bom</artifactId>
<version>${log4j-bom.version}</version><type>pom</type><scope>import</scope></dependency></dependencies></dependencyManagement></project>""")
write(pm / "org/apache/logging/log4j/log4j-bom/2.26.1/log4j-bom-2.26.1.pom", """<project xmlns="http://maven.apache.org/POM/4.0.0">
<dependencyManagement><dependencies><dependency><groupId>org.apache.logging.log4j</groupId><artifactId>log4j-core</artifactId>
<version>2.26.1</version></dependency></dependencies></dependencyManagement></project>""")
rc, out = run("check", profiled, "--bom", BOM, "--m2", pm)
expect("SI06 leaves a dependency a BOM imported by the parent poms manages", "log4j-core" not in out, out)
rc, out = run("check", profiled, "--bom", BOM, "--m2", ROOT / "no-m2")
expect("SI06 only warns on a provided dependency when the parent poms cannot be read",
       "WARN [SI06] pom.xml (profile local): local-only" in out and "FAIL [SI06]" not in out, out)

ds = war("fresh-ds", extra={"WEB-INF/classes/sql/init_db_lutece_core.sql": "INSERT INTO core_datastore VALUES ('portal.a', '1');\nINSERT INTO core_datastore VALUES ('portal.b', '1');\nINSERT INTO core_datastore VALUES ('portal.c', '1');\n",
    "WEB-INF/classes/sql/themes/t/init_db_theme_t.sql": "INSERT INTO core_datastore VALUES ('portal.a', '2');\n"
        "DELETE FROM core_datastore WHERE entity_key='portal.b';\nINSERT INTO core_datastore VALUES ('portal.b', '2');\n"
        "INSERT INTO core_datastore VALUES ('portal.c', '2') ON DUPLICATE KEY UPDATE entity_value='2';\n"
        "INSERT INTO core_datastore VALUES ('theme.t.own', '2');\n"})
rc, out = run("check", site("fresh-ds-site"), "--war", ds)
expect("SI89 fails a theme install inserting a datastore key the core install inserts, without DELETE",
       "FAIL [SI89] WEB-INF/classes/sql/themes/t/init_db_theme_t.sql: inserts portal.a that" in out, out)
expect("SI89 leaves a key deleted first, an upsert and a key of the theme's own", "portal.b" not in out and "portal.c" not in out and "theme.t.own" not in out, out)


def constants_class(*texts):
    """A class file whose constant pool holds only the given CONSTANT_Utf8 entries, the string constants of a class."""
    import struct
    pool = b"".join(b"\x01" + struct.pack(">H", len(t)) + t.encode() for t in texts)
    return b"\xca\xfe\xba\xbe" + struct.pack(">HHH", 0, 52, len(texts) + 1) + pool


RES = "fr/paris/lutece/plugins/sitelabels/resources/"
sl = war("site-labels", extra={
    "WEB-INF/classes/sql/plugins/demo/plugin/init_db_demo.sql":
        "DELETE FROM core_datastore WHERE entity_key LIKE 'sitelabels.site_property.%';\n"
        "INSERT INTO core_datastore (entity_key, entity_value) VALUES ('sitelabels.site_property.shown', 'a;b &nbsp; c'),\n"
        "  ('sitelabels.site_property.hidden', 'x');\n"
        "INSERT INTO core_datastore VALUES ('sitelabels.site_property.list.select.options', 'a|b');\n"
        "INSERT INTO core_datastore VALUES ('other.site_property.free', 'y');\n",
    "WEB-INF/classes/sql/plugins/demo/plugin/example_init_db_demo.sql":
        "INSERT INTO core_datastore VALUES ('sitelabels.site_property.sample', 'never run');\n",
    "WEB-INF/conf/override/" + RES + "sitelabels_messages.properties":
        "site_property.shown=Shown\nsite_property.shown.group=home\nsite_property.shown.order=1\n"})
jar(sl / "WEB-INF/lib/plugin-sitelabels-3.0.1.jar", {
    "fr/paris/lutece/plugins/sitelabels/service/LabelService.class": constants_class("sitelabels.site_property."),
    RES + "sitelabels_messages.properties": "site_property.mylabel.group=mylabelgroup\nsite_property.mylabelgroup.group.title=Sample\n"})
write(sl / "WEB-INF/plugins/sitelabels.xml", "<plug-in><name>sitelabels</name><version>3.0.1</version></plug-in>")
rc, out = run("check", site("site-labels-site"), "--war", sl)
expect("SI90 warns about a site label a script inserts without site_property.<key>.group in any file of the bundle",
       "WARN [SI90] sitelabels.site_property.hidden: inserted by WEB-INF/classes/sql/plugins/demo/plugin/init_db_demo.sql" in out, out)
expect("SI90 leaves a key the override groups, a technical options key, an example script and a prefix no class names",
       "site_property.shown:" not in out and "list.select.options" not in out and ".sample" not in out and "other.site_property" not in out, out)
expect("SI90 names the groups without a heading", "INFO [SI90] sitelabels groups without site_property.<group>.group.title: home;" in out, out)
write(sl / ("WEB-INF/conf/override/" + RES + "sitelabels_messages_fr.properties"),
      "site_property.hidden=Cach\\u00e9\nsite_property.hidden.group=home\nsite_property.home.group.title=Accueil\n")
rc, out = run("check", site("site-labels-site-2"), "--war", sl)
expect("SI90 says nothing once a language file of the override groups the key and titles its group", "[SI90]" not in out, out)


tool = runpy.run_path(TOOL)
site_parent, bom_version = tool["latest_lutece"]("release", "fr.paris.lutece.tools:lutece-site-pom"), tool["latest_lutece"]("bom", "fr.paris.lutece.starters:lutece-bom")
maven = ROOT / "maven-site"
write(maven / "pom.xml", f"""<project xmlns="http://maven.apache.org/POM/4.0.0"><modelVersion>4.0.0</modelVersion>
<parent><groupId>fr.paris.lutece.tools</groupId><artifactId>lutece-site-pom</artifactId><version>{site_parent}</version></parent>
<artifactId>maven-site</artifactId><packaging>lutece-site</packaging><version>1.0.0</version>
<repositories><repository><id>lutece</id><url>https://dev.lutece.paris.fr/maven_repository</url></repository></repositories>
<dependencyManagement><dependencies><dependency><groupId>fr.paris.lutece.starters</groupId><artifactId>lutece-bom</artifactId>
<version>{bom_version}</version><type>pom</type><scope>import</scope></dependency></dependencies></dependencyManagement>
<dependencies><dependency><groupId>fr.paris.lutece.plugins</groupId><artifactId>plugin-mylutece</artifactId><version>0.0.1</version><type>lutece-plugin</type></dependency></dependencies></project>""")
rc, out = run("check", maven)
bom_pom = pathlib.Path.home() / f".m2/repository/fr/paris/lutece/starters/lutece-bom/{bom_version}/lutece-bom-{bom_version}.pom"
if "NOT EVALUATED" in out or not bom_pom.is_file():
    print(f"SKIP: Maven cannot build the effective pom of a site on lutece-site-pom {site_parent} and lutece-bom {bom_version}, the Maven cases are not run")
    if os.environ.get("CI"):
        failures.append("the Maven cases are skipped on CI")
else:
    managed = tool["bom_versions"](bom_pom)[("fr.paris.lutece.plugins", "plugin-mylutece")][0]
    expect("SI04 cites the version the imported BOM manages, as Maven computes it",
           f"WARN [SI04] pom.xml: plugin-mylutece 0.0.1 while the imported BOM or the parent poms manage it ({managed})" in out, out)
    (maven / "pom.xml").write_text((maven / "pom.xml").read_text().replace(
        "</dependencies></project>", "<dependency><groupId>x</groupId><artifactId>nobody-manages</artifactId></dependency></dependencies></project>"))
    rc, out = run("check", maven)
    expect("SI06 fails on the dependency Maven finds without a version", "FAIL [SI06] pom.xml: nobody-manages has no version" in out, out)
    pom = (maven / "pom.xml").read_text().replace(f"<version>{bom_version}</version><type>pom</type>", "<version>${lutece.bom.version}</version><type>pom</type>")
    pom = pom.replace("<dependencies><dependency>", f"<dependencies><dependency><groupId>fr.paris.lutece.starters</groupId><artifactId>forms-starter</artifactId><version>[{bom_version}]</version><type>pom</type></dependency><dependency>", 1)
    (maven / "pom.xml").write_text(pom.replace("</project>", f"<properties><lutece.bom.version>{bom_version}</lutece.bom.version></properties></project>"))
    rc, out = run("check", maven)
    expect("SI02 reads a starter pinned [x] and a BOM version from a property as the version they name", "[SI02] pom.xml" not in out, out)
    expect("SI08 leaves the property that sets the BOM's own version", "[SI08]" not in out, out)
    (maven / "pom.xml").write_text((maven / "pom.xml").read_text().replace(f"<lutece.bom.version>{bom_version}<", "<lutece.bom.version>8.0.0-nope<"))
    rc, out = run("check", maven)
    expect("a BOM Maven cannot resolve leaves SI04 to SI06 NOT EVALUATED, with no SI06 FAIL",
           "NOT EVALUATED" in out and "Non-resolvable" in out and "FAIL [SI06]" not in out, out)
    shutil.rmtree(bom_pom.parent.parent / "8.0.0-nope", ignore_errors=True)
CLUSTER_XML = """<server><featureManager><feature>sessionCache-1.0</feature></featureManager>
<library id="hz"><fileset dir="/config/apps/expanded/lutece.war/WEB-INF/lib/" includes="*.jar"/></library>
<httpSessionCache libraryRef="hz" writeContents="GET_AND_SET_ATTRIBUTES" uri="file:${server.config.dir}/hazelcast-config-api-mode.yaml"/>
<variable name="lutece.cache.jcache.cachingprovider" value="com.hazelcast.client.cache.HazelcastClientCachingProvider"/></server>"""
SERVER_XML = """<server><variable name="cluster.config" defaultValue="cluster.xml"/><include location="${server.config.dir}/${cluster.config}" optional="true"/>
<httpEndpoint id="defaultHttpEndpoint"><httpOptions persistTimeout="75s"/><remoteIp/></httpEndpoint>
<executor coreThreads="4" maxThreads="4"/><dataSource jndiName="jdbc/portal"><connectionManager maxPoolSize="20"/></dataSource></server>"""
MEMBER = """hazelcast:
  cluster-name: s
  properties:
    hazelcast.shutdownhook.policy: GRACEFUL
    hazelcast.shutdownhook.enabled: false
    hazelcast.cache.invalidation.batch.enabled: false
  network:
    port:
      auto-increment: false
    join:
      kubernetes:
        enabled: true
"""
CLIENT = "hazelcast-client:\n  cluster-name: s\n  network:\n    cluster-members:\n      - 127.0.0.1:5701\n  near-cache:\n    x: {}\n"
QUARTZ = "<dependency><groupId>fr.paris.lutece.plugins</groupId><artifactId>plugin-quartz-scheduler</artifactId><type>lutece-plugin</type></dependency>\n"
HZ = "<dependency><groupId>com.hazelcast</groupId><artifactId>hazelcast</artifactId><version>5.7.2</version></dependency>\n"
HZ_CACHE = "<dependency><groupId>fr.paris.lutece.plugins</groupId><artifactId>library-cache-hazelcast</artifactId><type>jar</type></dependency>\n"
cw = war("cluster-war", extra={"WEB-INF/conf/core.xml": "<core><daemons><daemon><daemon-id>mailSender</daemon-id></daemon><daemon><daemon-id>indexer</daemon-id></daemon></daemons></core>",
                                "WEB-INF/plugins/workflow.xml": "<plug-in><name>workflow</name><daemons><daemon><daemon-id>automaticActionDaemon</daemon-id></daemon></daemons></plug-in>"})
good = site("cluster-good", pom_extra=QUARTZ + HZ + HZ_CACHE, files={
    "src/main/liberty/config/cluster.xml": CLUSTER_XML, "src/main/liberty/config/server.xml": SERVER_XML,
    "src/main/liberty/config/hazelcast-config-api-mode.yaml": MEMBER, "src/main/liberty/config/hazelcast-client-config-api-mode.yaml": CLIENT,
    "src/main/liberty/config/jvm.options": "-Dhazelcast.jcache.provider.type=member\n-Dhz.service-name=s-hazelcast\n--add-opens=java.base/java.lang=ALL-UNNAMED\n",
    "Dockerfile": "RUN configure.sh\n",
    "webapp/WEB-INF/conf/override/quartz-daemons.properties": "quartzscheduler.cluster.enable=true\nquartzscheduler.daemon.mailSender.disallowedClusterConcurrentExecution=true\n"
                                                              "quartzscheduler.daemon.automaticActionDaemon.disallowedClusterConcurrentExecution=true\nforms.index.writer.ms.timeout.lock=120000\n",
    "k8s/deploy.yaml": "kind: Deployment\nterminationGracePeriodSeconds: 60\npreStop: x\nstartupProbe: x\nlivenessProbe:\n  path: /health/live\nreadinessProbe:\n  path: /health/ready\n"
                       "value: \"-Dliquibase.enabled.at.startup=false -Dforms.internalIndexer.lucene.indexPath=/opt/data/lucene/plugins/forms/index\"\n"
                       "accessModes: [\"ReadWriteMany\"]\n---\nkind: Role\nresources: [\"endpoints\", \"pods\", \"services\"]\n---\nkind: Service\nport: 5701\n"
                       "---\nkind: Ingress\nnginx.ingress.kubernetes.io/proxy-next-upstream: \"error timeout\"\n"})
rc, out = run("check", good, "--war", cw, "--k8s", good / "k8s", "--bom", BOM, "--m2", ROOT / "m2")
expect("SI60-SI72 pass a complete multi-instance site and its manifests",
       "PASS [SI60]" in out and "PASS [SI70]" in out and not any(f"[SI6{i}]" in out.replace("PASS [SI60]", "") for i in range(10)) and "[SI7" not in out.replace("PASS [SI70]", ""), out)
bad = site("cluster-bad", pom_extra=HZ, files={
    "src/main/liberty/config/cluster.xml": "<server><featureManager><feature>sessionCache-1.0</feature></featureManager><library id=\"hz\"><fileset includes=\"hazelcast-*.jar\"/></library>"
                                           "<httpSessionCache libraryRef=\"hz\"/></server>",
    "src/main/liberty/config/server.xml": "<server><featureManager><feature>sessionCache-1.0</feature></featureManager></server>",
    "src/main/liberty/config/hazelcast-config-api-mode.yaml": "hazelcast:\n  cluster-name: a\n  cache:\n    \"*\": {}\n    formsCacheService: {}\n    \"com.ibm.ws.session.attr.*\": {}\n",
    "src/main/liberty/config/hazelcast-client-config-api-mode.yaml": "hazelcast-client:\n  cluster-name: b\n",
    "Dockerfile": "COPY x y\n",
    "webapp/WEB-INF/conf/override/q.properties": "quartzscheduler.daemon.ghost.disallowedClusterConcurrentExecution=true\n",
    "k8s/deploy.yaml": "kind: Deployment\nlivenessProbe:\n  path: /health/ready\nhazelcast\n---\nkind: Ingress\nsession-cookie-name: JSESSIONID\nproxy-next-upstream: \"error timeout non_idempotent\"\n"})
rc, out = run("check", bad, "--war", cw, "--k8s", bad / "k8s", "--bom", BOM, "--m2", ROOT / "m2")
for code, what in (("FAIL [SI61] httpSessionCache: the session library", "a session library without every jar"),
                   ("FAIL [SI61] httpSessionCache: writeContents", "the default writeContents"),
                   ("FAIL [SI62]", "no Lutece cache provider"), ("FAIL [SI63] hazelcast-config-api-mode.yaml: member cache entry *:", "a member \"*\" cache entry"), ("INFO [SI63] member caches declared by name (formsCacheService)", "a member cache declared by name"),
                   ("FAIL [SI63] Hazelcast member and client cluster-name differ", "two cluster names"),
                   ("FAIL [SI64]", "no member provider type"), ("WARN [SI65] server.xml: persistTimeout", "the default persistTimeout"),
                   ("WARN [SI65] server.xml: no <remoteIp/>", "no remoteIp"), ("FAIL [SI66] pom.xml: no plugin-quartz-scheduler", "no Quartz plugin"),
                   ("WARN [SI67] server.xml: cluster.xml is not included", "cluster.xml not included by variable"),
                   ("WARN [SI67] Dockerfile", "a Dockerfile without configure.sh"),
                   ("WARN [SI67] pom.xml: no fr.paris.lutece.plugins:library-cache-hazelcast", "Hazelcast without library-cache-hazelcast"), ("WARN [SI68]", "Forms without lock lease"),
                   ("WARN [SI70] liveness on /health/ready", "a liveness on the database"), ("WARN [SI70] no preStop", "no preStop"),
                   ("WARN [SI71]", "no discovery Role"), ("FAIL [SI72] ingress affinity cookie named JSESSIONID", "the JSESSIONID cookie"),
                   ("FAIL [SI72] proxy-next-upstream replays", "non_idempotent replay")):
    expect(f"{code.split(']')[0]}] reports {what}", code in out, out)
q = site("cluster-quartz-off", pom_extra=QUARTZ + HZ, files={"src/main/liberty/config/cluster.xml": CLUSTER_XML, "src/main/liberty/config/server.xml": SERVER_XML,
    "webapp/WEB-INF/conf/override/q.properties": "quartzscheduler.daemon.ghost.disallowedClusterConcurrentExecution=true\n"})
rc, out = run("check", q, "--war", cw, "--bom", BOM, "--m2", ROOT / "m2")
expect("SI66 fails exclusive daemons without the clustered scheduler switch", "FAIL [SI66] conf/override: no quartzscheduler.cluster.enable=true" in out, out)
expect("SI66 warns about a daemon no descriptor of the war declares", "WARN [SI66] conf/override: daemon ghost" in out, out)
expect("SI66 lists the daemons left on every replica", "INFO [SI66] daemons of the war running on every replica: automaticActionDaemon, mailSender" in out, out)
rc, out = run("check", site("single"), "--war", cw, "--bom", BOM, "--m2", ROOT / "m2")
expect("SI60-SI68 say nothing on a single-instance site", "[SI6" not in out, out)

sys.exit(1 if failures else 0)
PY
