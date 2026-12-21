#!/usr/bin/env bash
# Smoke test of dist/fsbpyr-ansible: every task runs on localhost, nothing outside build/ is written.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
DIST=$ROOT/dist
SMOKE=$ROOT/tests/smoke
STATE=$ROOT/build/smoke
LOGS=$STATE/logs

export FSBPYR_CACHE_DIR=$STATE/fsbpyr-cache
export ANSIBLE_HOME=$STATE/ansible-home
export ANSIBLE_LOCAL_TEMP=$STATE/ansible-local-tmp
export ANSIBLE_REMOTE_TEMP=$STATE/ansible-remote-tmp
export ANSIBLE_ASYNC_DIR=$STATE/ansible-async
export ANSIBLE_NOCOLOR=1
export LC_ALL=C.UTF-8
export TMPDIR=$STATE/tmp

rm -rf "$LOGS"
mkdir -p "$LOGS" "$TMPDIR"
WORK=$(mktemp -d "$TMPDIR/work.XXXXXX")
trap 'rm -rf "$WORK"' EXIT

COMMANDS=(ansible ansible-config ansible-console ansible-doc ansible-galaxy
    ansible-inventory ansible-playbook ansible-pull ansible-vault)

# collections.yml as lines "NAME VERSION": each "- name: X" with the "version: Y" after it,
# NAME alone for an entry without a version
collections_in_file() {
    local line name=
    while IFS= read -r line; do
        if [[ $line =~ ^[[:space:]]*-[[:space:]]name:[[:space:]]*([^[:space:]]+) ]]; then
            [[ -z $name ]] || echo "$name"
            name=${BASH_REMATCH[1]}
        elif [[ -n $name && $line =~ ^[[:space:]]*version:[[:space:]]*([^[:space:]]+) ]]; then
            echo "$name ${BASH_REMATCH[1]}"
            name=
        fi
    done <"$ROOT/collections.yml"
    [[ -z $name ]] || echo "$name"
}
mapfile -t COLLECTIONS < <(collections_in_file)

n=0
failed=0

# check NAME COMMAND...: one line of output; ok when COMMAND exits 0, its output goes to a log
check() {
    local name=$1
    shift
    n=$((n + 1))
    if "$@" >"$LOGS/$n.log" 2>&1; then
        echo "ok   $name"
    else
        echo "FAIL $name (log: $LOGS/$n.log)"
        failed=$((failed + 1))
    fi
}

# expect TEXT COMMAND...: COMMAND exits 0 and its output contains TEXT
expect() {
    local text=$1 out rc=0
    shift
    out=$("$@" 2>&1) || rc=$?
    printf '%s\n' "$out"
    [[ $rc -eq 0 && $out == *"$text"* ]]
}

vault_round_trip() {
    printf 'smoke-throwaway-password\n' >"$WORK/vault-password"
    printf 'plain text\n' >"$WORK/original"
    cp "$WORK/original" "$WORK/vaulted"
    # shellcheck disable=SC2016 # grep's $ is literal: a vaulted file starts with $ANSIBLE_VAULT;
    "$DIST/ansible-vault" encrypt --vault-password-file "$WORK/vault-password" "$WORK/vaulted" &&
        grep -q '^\$ANSIBLE_VAULT;' "$WORK/vaulted" &&
        "$DIST/ansible-vault" decrypt --vault-password-file "$WORK/vault-password" "$WORK/vaulted" &&
        cmp "$WORK/original" "$WORK/vaulted"
}

inventory_list() {
    local out
    out=$("$DIST/ansible-inventory" -i "$SMOKE/inventory.ini" --list) &&
        printf '%s\n' "$out" &&
        [[ $out == *'"smoke-host-1"'* && $out == *'"smoke-host-2"'* ]]
}

galaxy_init() {
    "$DIST/ansible-galaxy" collection init smoke.demo --init-path "$WORK/collections" &&
        test -f "$WORK/collections/smoke/demo/galaxy.yml"
}

# collection_listed "NAME [VERSION]": ansible-galaxy collection list shows NAME, with VERSION if
# given, under a collection path inside the cache, where the packed collections are unpacked
collection_listed() {
    local name version out
    read -r name version <<<"$1"
    out=$("$DIST/ansible-galaxy" collection list 2>&1) || { printf '%s\n' "$out"; return 1; }
    printf '%s\n' "$out"
    awk -v cache="$FSBPYR_CACHE_DIR/" -v name="$name" -v version="$version" '
        /^# / { inside = index(substr($0, 3), cache) == 1; next }
        inside && $1 == name && (version == "" || $2 == version) { found = 1 }
        END { exit !found }' <<<"$out"
}

# in_collections_file NAME: collections.yml lists NAME
in_collections_file() {
    local collection
    for collection in "${COLLECTIONS[@]}"; do
        [[ ${collection%% *} == "$1" ]] && return
    done
    return 1
}

# versions_quiet: every command run with --version writes nothing on stderr
versions_quiet() {
    local command err
    for command in "${COMMANDS[@]}"; do
        err=$("$DIST/$command" --version 2>&1 >/dev/null) || return
        if [[ -n $err ]]; then
            printf '%s --version wrote on stderr:\n%s\n' "$command" "$err"
            return 1
        fi
    done
}

for command in "${COMMANDS[@]}"; do
    check "$command --version" expect "[core 2.22.1]" "$DIST/$command" --version
done
check "every command --version: nothing on stderr" versions_quiet
check "ansible localhost -m ping (pipelining off)" \
    expect '"ping": "pong"' env ANSIBLE_PIPELINING=0 "$DIST/ansible" localhost -m ping
check "ansible localhost -m ping (ANSIBLE_PIPELINING=1)" \
    expect '"ping": "pong"' env ANSIBLE_PIPELINING=1 "$DIST/ansible" localhost -m ping
check "ansible localhost -m command -a 'echo hello'" \
    expect "hello" "$DIST/ansible" localhost -m command -a "echo hello"
check "ansible localhost -m setup -a gather_subset=min" \
    expect '"ansible_system": "Linux"' "$DIST/ansible" localhost -m setup -a gather_subset=min
for playbook in tasks async_poll async_status; do
    check "ansible-playbook $playbook.yml" \
        expect "unreachable=0    failed=0" "$DIST/ansible-playbook" "$SMOKE/$playbook.yml"
done
check "ansible-vault encrypt and decrypt" vault_round_trip
check "ansible-inventory --list" inventory_list
check "ansible-doc ping" expect "ansible.builtin.ping" "$DIST/ansible-doc" ping
check "ansible-config dump --only-changed" \
    expect "ANSIBLE_NOCOLOR(env: ANSIBLE_NOCOLOR) = True" "$DIST/ansible-config" dump --only-changed
check "ansible-galaxy collection init" galaxy_init
for collection in "${COLLECTIONS[@]}"; do
    check "ansible-galaxy collection list: $collection" collection_listed "$collection"
done
# a module, a filter and a lookup of community.general, with the profile_tasks callback of ansible.posix
if in_collections_file community.general && in_collections_file ansible.posix; then
    check "ansible-playbook collections.yml" \
        expect "TASKS RECAP" env ANSIBLE_CALLBACKS_ENABLED=ansible.posix.profile_tasks \
        "$DIST/ansible-playbook" "$SMOKE/collections.yml"
else
    echo "skip ansible-playbook collections.yml (community.general or ansible.posix not in collections.yml)"
fi

echo "$((n - failed)) of $n checks passed"
[[ $failed -eq 0 ]]
