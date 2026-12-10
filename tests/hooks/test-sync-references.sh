#!/usr/bin/env bash
# Checks sync_one of the sync-references hook: a clone follows an upstream whose history was rewritten, drops a local
# change, and reports an unreachable upstream as a failure so no stamp is written.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
fail=0
check() { if eval "$2"; then :; else echo "FAIL: $1"; fail=1; fi; }
source <(sed -n '/^sync_one()/,/^}/p' "$HERE/../../hooks/sync-references")
g() { git -c user.name=t -c user.email=t@t -c init.defaultBranch=develop "$@"; }
g init -q "$T/w"; echo a > "$T/w/f"; g -C "$T/w" add f; g -C "$T/w" commit -qm a
echo b > "$T/w/f"; g -C "$T/w" commit -qam b
g clone -q --bare "$T/w" "$T/up.git"
mkdir "$T/refs"; g clone -q --depth 1 --branch develop "file://$T/up.git" "$T/refs/repo"
g -C "$T/w" reset -q --hard HEAD~1; echo c > "$T/w/f"; g -C "$T/w" commit -qam c
g -C "$T/w" push -q -f "$T/up.git" develop
echo local > "$T/refs/repo/f"
sync_one "$T/refs" repo develop org; rc=$?
check "rewritten upstream: the sync succeeds" '[ $rc = 0 ]'
check "rewritten upstream: the clone holds the new upstream commit" '[ "$(cat "$T/refs/repo/f")" = c ]'
check "rewritten upstream: the clone is on its branch" '[ "$(git -C "$T/refs/repo" branch --show-current)" = develop ]'
git -C "$T/refs/repo" remote set-url origin "file://$T/missing.git"
sync_one "$T/refs" repo develop org; rc=$?
check "unreachable upstream: the sync fails" '[ $rc != 0 ]'
if [ $fail = 0 ]; then echo "PASS: sync-references follows a rewritten upstream, drops local changes, fails on an unreachable upstream"; else exit 1; fi
