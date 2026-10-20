---
name: lutece-checkup
description: "Use when the user wants the mechanical state of a Lutece 8 project (core, plugin, module, site) without changing it: runs every check script of the toolkit in one pass (verify-migration, template scanner, i18n keys, template parse), summarises the blocking and the warning findings, then asks the user what to do. Triggers on 'checkup', 'bilan', 'état du plugin', 'lance les contrôles', 'vérifie le projet', 'mechanical check'."
metadata:
  summary: "Report the state of a project without changing it."
---

# Lutece checkup

A read-only health check. It changes nothing; the user decides what comes next.

## 1. Run

```bash
bash ${LUTECEPOWERS_ROOT}/tools/lutece-check.sh <project-dir>
```

It never assembles the project: the template checks read `LUTECE_CORE_TEMPLATES`, else the assembly
already under `target/`, else the reference clone, and print an `INFO skipped …` line for each check they could not
run. `lutece-check.sh --explode <project-dir>` assembles first (`mvn lutece:exploded-lite`, a heavy Maven job). A
project without `webapp/`, a jar library, is not applicable to the scanner and the i18n check. Full outputs land in
`<project>/target/checkup/`.
Exit 1 means at least one blocking finding.

## 2. Report

Give the user, in their language, three short groups taken from the script's output only:

- **Blocking**: every FAIL of verify-migration, unresolved i18n keys, templates that do not parse, a tool that
  stopped before its end (and why).
- **To fix**: every WARN, grouped by code, with the files.
- **To decide**: the INFO codes and their counts.

The meaning of a code and how to fix it: `bash ${LUTECEPOWERS_ROOT}/tools/lutece-check.sh --explain CODE`.
Never add a finding the tools did not print, never drop one.

## 3. Ask

Ask the user what to do, with these options: bring the project to the supported level with the `lutece-update-plugin` skill
(every finding, the build, the review and the e2e bench, gate green), fix the blocking findings only, explain one
finding, or stop here. Fixing findings only follows the skill that owns the files (lutece-patterns for Java,
lutece-update-template-bo / -fo for templates), and ends by running this checkup again.
