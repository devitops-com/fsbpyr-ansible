#!/usr/bin/env bash
# Smoke test of dist/fsbpyr-ansible: every task runs on localhost, nothing outside its state
# directory, build/smoke or $TEST_STATE/smoke, is written.
set -euo pipefail

# shellcheck source=tests/lib.sh
. "$(dirname "$0")/lib.sh"
SMOKE=$ROOT/tests/smoke
start_suite smoke
isolate

COMMANDS=(ansible ansible-config ansible-console ansible-doc ansible-galaxy
    ansible-inventory ansible-playbook ansible-pull ansible-vault)
# the environment of env -i, cron or a systemd unit: no locale variable, the script's LC_ALL removed
NO_LOCALE=(env -u LC_ALL -u LC_CTYPE -u LANG)

# What the build pins, read by the executable itself at its first start into the empty cache:
# CORE, the ansible-core version of app/uv.lock, and COLLECTIONS, "NAME VERSION" or "NAME" for
# each collection of collections.yml
rc=0
pinned=$(timeout "$CHECK_TIMEOUT" "$DIST/fsbpyr-ansible" "$ROOT/tests/expected.py" "$ROOT" \
    2>&1 </dev/null) || rc=$?
if [[ $rc -ne 0 ]]; then
    # tests/expected.py says in one line what it cannot read
    echo "no check was run: ${pinned:-"tests/expected.py ended with status $rc"}" >&2
    exit 2
fi
CORE=
COLLECTIONS=()
while read -r kind name version; do
    case $kind in
        core) CORE=$name ;;
        collection) COLLECTIONS+=("$name${version:+ $version}") ;;
    esac
done <<<"$pinned"

vault_round_trip() {
    printf 'smoke-throwaway-password\n' >"$WORK/vault-password"
    printf 'plain text\n' >"$WORK/original"
    cp "$WORK/original" "$WORK/vaulted"
    # shellcheck disable=SC2016 # grep's $ is literal: a vaulted file starts with $ANSIBLE_VAULT;
    "$DIST/ansible-vault" encrypt --vault-password-file "$WORK/vault-password" "$WORK/vaulted" &&
        grep -q '^\$ANSIBLE_VAULT;' "$WORK/vaulted" &&
        "$DIST/ansible-vault" decrypt --vault-password-file "$WORK/vault-password" "$WORK/vaulted" &&
        # every byte, as cmp compared them; $(<FILE) would drop the last newlines
        [[ $(sha256sum <"$WORK/vaulted") == "$(sha256sum <"$WORK/original")" ]]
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
    local name version out first rest inside=
    read -r name version <<<"$1"
    out=$("$DIST/ansible-galaxy" collection list 2>&1) || { printf '%s\n' "$out"; return 1; }
    printf '%s\n' "$out"
    # a line "# PATH" starts the collections of PATH, which may contain spaces; then each line is
    # "NAME VERSION"
    while read -r first rest; do
        if [[ $first == "#" ]]; then
            inside=
            [[ $rest == "$FSBPYR_CACHE_DIR/"* ]] && inside=yes
        elif [[ -n $inside && $first == "$name" && (-z $version || ${rest%% *} == "$version") ]]
        then
            return 0
        fi
    done <<<"$out"
    return 1
}

# in_collections_file NAME: collections.yml lists NAME
in_collections_file() {
    local collection
    for collection in "${COLLECTIONS[@]+"${COLLECTIONS[@]}"}"; do
        [[ ${collection%% *} == "$1" ]] && return
    done
    return 1
}

PLUGIN_CHECKED=" "
# plugin_check "COLLECTION..." NAME COMMAND...: check NAME COMMAND..., which runs a plugin of each
# COLLECTION; skipped when collections.yml lacks one of them
plugin_check() {
    local collections=$1 collection
    shift
    for collection in $collections; do
        if ! in_collections_file "$collection"; then
            skip "$1" "$collection is not in collections.yml"
            return
        fi
    done
    PLUGIN_CHECKED+="$collections "
    check "$@"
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
    local command
    for command in "${COMMANDS[@]}"; do
        streams "$DIST/$command" --version || return
        [[ ! -s $WORK/stderr ]] || return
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
    check "$command --version" expect "[core $CORE]" "$DIST/$command" --version
done
for command in "${COMMANDS[@]}"; do
    check "$command --version (no locale variable)" \
        expect "[core $CORE]" "${NO_LOCALE[@]}" "$DIST/$command" --version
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
    skip "ansible-pull of a git repository" "git is not installed"
    skip "fsbpyr-ansible ansible-pull of a git repository" "git is not installed"
fi
for collection in "${COLLECTIONS[@]+"${COLLECTIONS[@]}"}"; do
    check "ansible-galaxy collection list: $collection" collection_listed "$collection"
done
# a module, a filter and a lookup of community.general, with the profile_tasks callback of ansible.posix
plugin_check "community.general ansible.posix" "ansible-playbook collections.yml" \
    expect "TASKS RECAP" env ANSIBLE_CALLBACKS_ENABLED=ansible.posix.profile_tasks \
    "$DIST/ansible-playbook" "$SMOKE/collections.yml"
# a parser of ansible.utils that runs the library ttp, which reads files next to its __file__
plugin_check ansible.utils "ansible-playbook cli_parse.yml (ansible.utils.ttp)" \
    expect "unreachable=0    failed=0" "$DIST/ansible-playbook" "$SMOKE/cli_parse.yml"
# community.docker's module and inventory plugin need the Python library requests
plugin_check community.docker "ansible localhost -m community.docker.docker_host_info" \
    docker_reached "$DIST/ansible" localhost -m community.docker.docker_host_info
plugin_check community.docker "ansible-inventory --list with community.docker.docker_containers" \
    docker_reached env ANSIBLE_INVENTORY_UNPARSED_FAILED=1 "$DIST/ansible-inventory" \
    -i "$SMOKE/inventory.docker.yml" --list

finish
