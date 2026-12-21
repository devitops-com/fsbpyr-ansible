#!/usr/bin/env bash
# Smoke test of dist/fsbpyr-ansible: every task runs on localhost, nothing outside build/ is written.
set -euo pipefail

# physical paths, also of a dist/ that is a symlink, as sys.executable gives the executable's
ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
DIST=$(cd "$ROOT/dist" && pwd -P)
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
# the environment of env -i, cron or a systemd unit: no locale variable, the script's LC_ALL removed
NO_LOCALE=(env -u LC_ALL -u LC_CTYPE -u LANG)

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

# docker_reached COMMAND...: COMMAND succeeds, or stops at the connection to the Docker daemon,
# which the machine need not run; a Python library missing for community.docker fails it earlier
docker_reached() {
    local out rc=0
    out=$("$@" 2>&1) || rc=$?
    printf '%s\n' "$out"
    [[ $rc -eq 0 || $out == *"Error while fetching server API version"* ]]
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

# pull_repo: $WORK/pull-repo, a git repository with tests/smoke/pull.yml as its local.yml, made by
# the first check that needs it; removed again when making it fails, so the next check retries
pull_repo() {
    if [[ -d $WORK/pull-repo ]]; then
        return
    fi
    # shellcheck disable=SC2015 # the removal is meant to run when any step fails
    mkdir "$WORK/pull-repo" &&
        cp "$SMOKE/pull.yml" "$WORK/pull-repo/local.yml" &&
        git -C "$WORK/pull-repo" init -q &&
        git -C "$WORK/pull-repo" add local.yml &&
        git -C "$WORK/pull-repo" -c user.name=smoke -c user.email=smoke@localhost \
            -c commit.gpgsign=false commit -q -m "smoke test playbook" ||
        { rm -rf "$WORK/pull-repo"; return 1; }
}

# pulled DEST COMMAND...: COMMAND, ansible-pull through its link or in the named form, started in
# $WORK, where there are no links, checks pull_repo out into DEST and runs its local.yml
pulled() {
    local dest=$1
    shift
    pull_repo &&
        (cd "$WORK" &&
            expect "unreachable=0    failed=0" "$@" -U "file://$WORK/pull-repo" -d "$dest") &&
        test -f "$dest/pulled.txt"
}

for command in "${COMMANDS[@]}"; do
    check "$command --version" expect "[core 2.22.1]" "$DIST/$command" --version
done
for command in "${COMMANDS[@]}"; do
    check "$command --version (no locale variable)" \
        expect "[core 2.22.1]" "${NO_LOCALE[@]}" "$DIST/$command" --version
done
# in the named form, sys.argv[0] is the command's link beside the executable, as through the link
for command in "${COMMANDS[@]}"; do
    check "fsbpyr-ansible $command --version" \
        expect "executable location = $DIST/$command" "$DIST/fsbpyr-ansible" "$command" --version
done
check "every command --version: nothing on stderr" versions_quiet
check "ansible localhost -m ping (pipelining off)" \
    expect '"ping": "pong"' env ANSIBLE_PIPELINING=0 "$DIST/ansible" localhost -m ping
check "ansible localhost -m ping (ANSIBLE_PIPELINING=1)" \
    expect '"ping": "pong"' env ANSIBLE_PIPELINING=1 "$DIST/ansible" localhost -m ping
check "ansible localhost -m ping (no locale variable)" \
    expect '"ping": "pong"' "${NO_LOCALE[@]}" "$DIST/ansible" localhost -m ping
check "ansible localhost -m ping (LANG=C)" \
    expect '"ping": "pong"' "${NO_LOCALE[@]}" LANG=C "$DIST/ansible" localhost -m ping
check "ansible localhost -m command -a 'echo hello'" \
    expect "hello" "$DIST/ansible" localhost -m command -a "echo hello"
check "ansible localhost -m setup -a gather_subset=min" \
    expect '"ansible_system": "Linux"' "$DIST/ansible" localhost -m setup -a gather_subset=min
# a host of an inventory with the local connection, unlike the implicit localhost, gets Ansible's
# interpreter discovery unless its ansible_python_interpreter is set, here to the executable
check "ansible -i local.ini smoke-local -m setup: the executable is the Python" \
    expect "\"executable\": \"$DIST/fsbpyr-ansible\"" "$DIST/ansible" -i "$SMOKE/local.ini" \
    smoke-local -m setup -a "gather_subset=min filter=ansible_python"
# every module on localhost is a copy of the executable, and fsbpyr limits the copies one user runs
# at once: a module gets FSBPYR_MAX_INSTANCES=4096 from the command, unless the caller set a value
check "ansible localhost -m setup: FSBPYR_MAX_INSTANCES=4096 when the caller set none" \
    expect '"FSBPYR_MAX_INSTANCES": "4096"' env -u FSBPYR_MAX_INSTANCES "$DIST/ansible" localhost \
    -m setup -a "gather_subset=min filter=ansible_env"
check "ansible localhost -m setup: FSBPYR_MAX_INSTANCES=4096 when the caller's is empty" \
    expect '"FSBPYR_MAX_INSTANCES": "4096"' env FSBPYR_MAX_INSTANCES= "$DIST/ansible" localhost \
    -m setup -a "gather_subset=min filter=ansible_env"
check "ansible localhost -m setup: the caller's FSBPYR_MAX_INSTANCES is kept" \
    expect '"FSBPYR_MAX_INSTANCES": "1000"' env FSBPYR_MAX_INSTANCES=1000 "$DIST/ansible" localhost \
    -m setup -a "gather_subset=min filter=ansible_env"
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
if command -v git >/dev/null; then
    check "ansible-pull of a git repository" pulled "$WORK/pull-link" "$DIST/ansible-pull"
    check "fsbpyr-ansible ansible-pull of a git repository" \
        pulled "$WORK/pull-named" "$DIST/fsbpyr-ansible" ansible-pull
else
    echo "skip ansible-pull of a git repository, link and named form (git not installed)"
fi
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
# a parser of ansible.utils that runs the library ttp, which reads files next to its __file__
if in_collections_file ansible.utils; then
    check "ansible-playbook cli_parse.yml (ansible.utils.ttp)" \
        expect "unreachable=0    failed=0" "$DIST/ansible-playbook" "$SMOKE/cli_parse.yml"
else
    echo "skip ansible-playbook cli_parse.yml (ansible.utils not in collections.yml)"
fi
# community.docker's module and inventory plugin need the Python library requests
if in_collections_file community.docker; then
    check "ansible localhost -m community.docker.docker_host_info" \
        docker_reached "$DIST/ansible" localhost -m community.docker.docker_host_info
    check "ansible-inventory --list with community.docker.docker_containers" \
        docker_reached env ANSIBLE_INVENTORY_UNPARSED_FAILED=1 "$DIST/ansible-inventory" \
        -i "$SMOKE/inventory.docker.yml" --list
else
    echo "skip community.docker module and inventory plugin (community.docker not in collections.yml)"
fi

echo "$((n - failed)) of $n checks passed"
[[ $failed -eq 0 ]]
