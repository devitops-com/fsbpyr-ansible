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

# no_plugin_check NAME: fails with the line that says what to add for the collection NAME
no_plugin_check() {
    echo "tests/smoke.sh has no plugin_check for $1 that ran: add one that runs a plugin of it" \
        "and needs no collection that collections.yml lacks"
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

# usage_shown COMMAND...: COMMAND exits with status 2, writes nothing on stdout and its usage on
# stderr
usage_shown() {
    local rc=0
    streams "$@" || rc=$?
    [[ $rc -eq 2 && ! -s $WORK/stdout ]] && grep -q '^usage: ' "$WORK/stderr"
}

# piped_program: the executable alone, with a pipe on stdin, runs the Python program it reads, on
# itself as the Python
piped_program() {
    echo 'import sys; print("smoke", 6 * 7, sys.executable)' |
        expect "smoke 42 $DIST/fsbpyr-ansible" "$DIST/fsbpyr-ansible"
}

# other_name: a link of another name than the nine commands acts as fsbpyr-ansible, under its name
other_name() {
    ln -s "$DIST/fsbpyr-ansible" "$WORK/another-name" &&
        expect_fail 2 "usage: another-name COMMAND" "$WORK/another-name" &&
        expect "[core $CORE]" "$WORK/another-name" ansible --version
}

# reports_the_build: fsbpyr-ansible-version, which writes nothing on stderr, names the project
# and a version, the commit or that it is unknown, whether the tree was modified, and the versions
# of seven parts of the runtime; and what "make build" recorded is what it reports: the commit,
# its source, or no source where the record names none or one with characters other than
# [0-9A-Za-z._-], whether the tree was modified, and the fsbpyr and the uv of the build
reports_the_build() {
    local first='^fsbpyr-ansible [0-9]+\.[0-9]+\.[0-9]+$' line recorded='' reported
    local record=$ROOT/app/fsbpyr_ansible/build-record.txt
    streams "$DIST/fsbpyr-ansible-version" && [[ ! -s $WORK/stderr ]] || return
    [[ $(head -n 1 "$WORK/stdout") =~ $first ]] || return
    [[ $(grep -Ec '^commit ([0-9a-f]{40}|unknown)$' "$WORK/stdout") -eq 1 ]] || return
    [[ $(grep -Ec '^modified (no|yes|unknown)$' "$WORK/stdout") -eq 1 ]] || return
    [[ $(grep -Ec '^runtime [a-z]+ [0-9]' "$WORK/stdout") -eq 7 ]] || return
    if grep -Eq '^commit [0-9a-f]{40}$' "$record"; then
        recorded=$(sed -En '/^source [0-9A-Za-z._-]+$/p' "$record")
    fi
    reported=$(sed -n '/^source /p' "$WORK/stdout")
    [[ $reported == "$recorded" ]] ||
        { echo "source: reported \"$reported\", recorded \"$recorded\""; return 1; }
    while read -r line; do
        case $line in
            "commit "[0-9a-f]* | "modified "*) ;;
            "fsbpyr "* | "uv "*) line="built-with $line" ;;
            *) continue ;;
        esac
        grep -Fxq "$line" "$WORK/stdout" || { echo "not reported: $line"; return 1; }
    done <"$record"
}

# pinned_only: each distribution that fsbpyr-ansible-version lists is one that app/uv.lock pins,
# at that version, ansible-core among them, and the collections it lists are those of
# collections.yml, each at the version that the file pins, where it pins one
pinned_only() {
    local kind name version listed=0
    "$DIST/fsbpyr-ansible-version" >"$WORK/version" || return
    cat "$WORK/version"
    while read -r kind name version; do
        case $kind in
            distribution)
                grep -Fxq "distribution $name $version" <<<"$pinned" ||
                    { echo "not pinned by app/uv.lock: $name $version"; return 1; }
                ;;
            collection)
                grep -Fxq -e "collection $name $version" -e "collection $name" <<<"$pinned" ||
                    { echo "not pinned by collections.yml: $name $version"; return 1; }
                listed=$((listed + 1))
                ;;
        esac
    done <"$WORK/version"
    grep -Fxq "distribution ansible-core $CORE" "$WORK/version" ||
        { echo "ansible-core $CORE is not listed"; return 1; }
    [[ $listed -eq ${#COLLECTIONS[@]} ]] ||
        { echo "$listed collections listed, collections.yml has ${#COLLECTIONS[@]}"; return 1; }
}

# version_forms: fsbpyr-ansible-version in the named form prints what its link prints, and given
# an argument, a Python file, it shows its usage, exits with status 2 and runs nothing
version_forms() {
    local linked named
    linked=$("$DIST/fsbpyr-ansible-version") &&
        named=$("$DIST/fsbpyr-ansible" fsbpyr-ansible-version) || return
    printf '%s\n' "$named"
    [[ $named == "$linked" ]] || { echo "the named form printed another report"; return 1; }
    usage_shown "$DIST/fsbpyr-ansible-version" "$ROOT/tests/expected.py" &&
        grep -q '^usage: fsbpyr-ansible-version' "$WORK/stderr"
}

# python_variables COMMAND...: COMMAND ignores the PYTHON* variables, as fsbpyr isolates the
# embedded Python: a sitecustomize.py on PYTHONPATH does not run, PYTHONWARNINGS=error is no error
python_variables() {
    mkdir "$WORK/pythonpath" &&
        echo 'print("sitecustomize.py of PYTHONPATH ran")' >"$WORK/pythonpath/sitecustomize.py" &&
        streams env PYTHONPATH="$WORK/pythonpath" PYTHONWARNINGS=error "$@" &&
        ! grep -q "sitecustomize.py of PYTHONPATH ran" "$WORK/stdout" "$WORK/stderr"
}

# version_paths COMMAND...: COMMAND, ansible --version, shows the ansible package in the cache and
# the executable as the Python
version_paths() {
    streams "$@" &&
        grep -qF "ansible python module location = $FSBPYR_CACHE_DIR/" "$WORK/stdout" &&
        grep -qF "($DIST/fsbpyr-ansible)" "$WORK/stdout"
}

# no_file_run COMMAND...: none of the links named COMMAND runs the Python file it is given; they
# are no Python. Each starts, as status 126 or 127 would say it did not.
no_file_run() {
    local command out rc
    for command in "$@"; do
        rc=0
        out=$("$DIST/$command" "$SMOKE/python_file.py" 2>&1) || rc=$?
        printf '%s\n' "$out"
        [[ $rc -ne 126 && $rc -ne 127 && $out != *"python file ran:"* ]] || return
    done
}

# syntax_error: a playbook that is no YAML ends ansible-playbook with status 4; it is written
# here, so that no file of tests/smoke has a syntax error
syntax_error() {
    printf -- '- hosts: localhost\n  tasks: [\n' >"$WORK/syntax_error.yml" &&
        expect_fail 4 "YAML parsing failed" "$DIST/ansible-playbook" "$WORK/syntax_error.yml"
}

# wrong_password: ansible-vault view with another password than the one that encrypted the file
wrong_password() {
    printf 'one\n' >"$WORK/password-1" &&
        printf 'two\n' >"$WORK/password-2" &&
        printf 'plain text\n' >"$WORK/wrong-password" &&
        "$DIST/ansible-vault" encrypt --vault-password-file "$WORK/password-1" \
            "$WORK/wrong-password" &&
        expect_fail 1 "Decryption failed" "$DIST/ansible-vault" view \
            --vault-password-file "$WORK/password-2" "$WORK/wrong-password"
}

# first_starts: four starts at once into an empty cache, $WORK/first-starts, each of which would
# unpack it: all four start, and the cache has one unpacked copy
first_starts() {
    local i pids=() rc=0 runtimes
    for i in 1 2 3 4; do
        FSBPYR_CACHE_DIR=$WORK/first-starts "$DIST/ansible" --version >"$WORK/first-start.$i" 2>&1 &
        pids+=("$!")
    done
    for i in "${pids[@]}"; do
        wait "$i" || rc=1
    done
    for i in 1 2 3 4; do
        cat "$WORK/first-start.$i"
        grep -qF "[core $CORE]" "$WORK/first-start.$i" || rc=1
    done
    runtimes=("$WORK"/first-starts/runtime/*)
    printf 'unpacked: %s\n' "${runtimes[@]}"
    [[ $rc -eq 0 && ${#runtimes[@]} -eq 1 && -d ${runtimes[0]} ]]
}

# restored: a file that was changed in the cache $WORK/restore after it was unpacked is restored,
# with a line on stderr, at the next start
restored() {
    local file
    FSBPYR_CACHE_DIR=$WORK/restore "$DIST/ansible" --version >/dev/null || return
    file=$(echo "$WORK"/restore/runtime/*/site/ansible/release.py)
    cp "$file" "$WORK/release.py" &&
        chmod u+w "$file" &&
        echo "# changed" >>"$file" &&
        FSBPYR_CACHE_DIR=$WORK/restore streams "$DIST/ansible" --version &&
        grep -q "was modified after extraction; restoring it" "$WORK/stderr" &&
        [[ $(sha256sum <"$file") == "$(sha256sum <"$WORK/release.py")" ]]
}

# copy_limit LIMIT: with FSBPYR_MAX_INSTANCES=LIMIT set by the caller, 8 modules at once are more
# copies than LIMIT: fsbpyr refuses some, and the play fails with its line. fsbpyr counts every
# copy of the user, so copies that run beside the smoke test count too, and can make this pass.
copy_limit() {
    local out rc=0
    out=$(env FSBPYR_MAX_INSTANCES="$1" "$DIST/ansible-playbook" -i "$SMOKE/forks.ini" -f 8 \
        "$SMOKE/forks.yml" 2>&1) || rc=$?
    printf '%s\n' "$out"
    [[ $rc -ne 0 && $out == *"refusing to start: $1 copies"* ]]
}

# world_writable MODE: Ansible ignores the ansible.cfg of a working directory of mode MODE that
# others may write to, here one that sets forks, and says so
world_writable() {
    mkdir "$WORK/world-writable" &&
        chmod "$1" "$WORK/world-writable" &&
        printf '[defaults]\nforks = 37\n' >"$WORK/world-writable/ansible.cfg" &&
        cd "$WORK/world-writable" &&
        streams env -u ANSIBLE_CONFIG "$DIST/ansible-config" dump --only-changed &&
        grep -q "world writable directory" "$WORK/stderr" &&
        ! grep -q DEFAULT_FORKS "$WORK/stdout"
}

# no_log_censored: a task with no_log fails without its arguments in the output, also with -v
no_log_censored() {
    local out rc=0
    out=$("$DIST/ansible-playbook" -v "$SMOKE/no_log.yml" 2>&1) || rc=$?
    printf '%s\n' "$out"
    [[ $rc -eq 2 && $out == *censored* && $out != *smoke-secret-value* ]]
}

# vault_string: a variable that ansible-vault encrypt_string encrypted with a vault ID, given to
# ansible-playbook with that ID, has its plain value
vault_string() {
    # shellcheck disable=SC2016 # the $ is literal: the header of a value of the vault ID smoke
    printf 'smoke-throwaway-password\n' >"$WORK/vault-id-password" &&
        "$DIST/ansible-vault" encrypt_string --vault-id "smoke@$WORK/vault-id-password" \
            --name smoke_secret 'the plain value' >"$WORK/vault-vars.yml" &&
        cat "$WORK/vault-vars.yml" &&
        grep -qF '$ANSIBLE_VAULT;1.2;AES256;smoke' "$WORK/vault-vars.yml" &&
        expect "unreachable=0    failed=0" "$DIST/ansible-playbook" -e "@$WORK/vault-vars.yml" \
            --vault-id "smoke@$WORK/vault-id-password" "$SMOKE/vault.yml"
}

# vault_rekey: ansible-vault rekey to the password that an executable script prints, then view
# with that script
vault_rekey() {
    printf 'smoke-throwaway-password\n' >"$WORK/rekey-password" &&
        printf '#!/bin/sh\necho another-throwaway-password\n' >"$WORK/rekey-password.sh" &&
        chmod +x "$WORK/rekey-password.sh" &&
        printf 'plain text\n' >"$WORK/rekeyed" &&
        "$DIST/ansible-vault" encrypt --vault-password-file "$WORK/rekey-password" \
            "$WORK/rekeyed" &&
        "$DIST/ansible-vault" rekey --vault-password-file "$WORK/rekey-password" \
            --new-vault-password-file "$WORK/rekey-password.sh" "$WORK/rekeyed" &&
        expect "plain text" "$DIST/ansible-vault" view \
            --vault-password-file "$WORK/rekey-password.sh" "$WORK/rekeyed"
}

# console: ansible-console runs a module that it reads from stdin
console() {
    printf 'ping\nexit\n' | expect '"ping": "pong"' "$DIST/ansible-console" localhost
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
# fsbpyr-ansible itself: its usage, a Python file, a program on a pipe and a link of another name
for arguments in "" bogus --help --version; do
    # shellcheck disable=SC2086 # the empty string is no argument at all
    check "fsbpyr-ansible${arguments:+ $arguments}: the usage, status 2" \
        usage_shown "$DIST/fsbpyr-ansible" $arguments
done
# a path without a "/" is no Python file to run, also where the file is
check "fsbpyr-ansible python_file.py: the usage, status 2" \
    usage_shown env -C "$SMOKE" "$DIST/fsbpyr-ansible" python_file.py
check "fsbpyr-ansible PATH: runs the Python file" \
    expect "python file ran: 42 ['a', 'b'] $DIST/fsbpyr-ansible" "$DIST/fsbpyr-ansible" \
    "$SMOKE/python_file.py" a b
check "fsbpyr-ansible with a pipe on stdin: runs the program" piped_program
check "a link of another name: the usage under its name, and the commands" other_name
check "each command given a Python file: none runs it" no_file_run "${COMMANDS[@]}"
# the tenth command, which says what the executable was built from and holds
check "fsbpyr-ansible-version: what the build recorded" reports_the_build
check "fsbpyr-ansible-version: only what app/uv.lock and collections.yml pin" pinned_only
check "fsbpyr-ansible fsbpyr-ansible-version, and given an argument: the usage, status 2" \
    version_forms
check "ansible --version: PYTHONPATH and PYTHONWARNINGS ignored" \
    python_variables "$DIST/ansible" --version
check "ansible --version: the ansible package in the cache, the executable as the Python" \
    version_paths "$DIST/ansible" --version
check "FSBPYR_SELFTEST=natives: all natives load" \
    expect "all natives load" env FSBPYR_SELFTEST=natives "$DIST/fsbpyr-ansible"
# the exit statuses of failures, as in a venv
check "ansible-playbook failed_task.yml: status 2" \
    expect_fail 2 "failed=1" "$DIST/ansible-playbook" "$SMOKE/failed_task.yml"
check "ansible-playbook of a syntax error: status 4" syntax_error
check "ansible-vault view with another password: status 1" wrong_password
# --foreground keeps timeout in the check's process group, which the time limit ends
check "ansible-playbook sleep.yml interrupted by SIGINT: status 99" \
    expect_fail 99 "User interrupted execution" timeout --foreground --preserve-status -s INT 5 \
    "$DIST/ansible-playbook" "$SMOKE/sleep.yml"
# the cache of the executable, unpacked at a first start
check "four first starts at once into one empty cache" first_starts
check "a file changed in the cache is restored at the next start" restored
# 8 hosts with the local connection and the executable as their Python: 9 copies at once
check "ansible-playbook -f 8 forks.yml at the default limit of copies" \
    expect "unreachable=0    failed=0" env -u FSBPYR_MAX_INSTANCES "$DIST/ansible-playbook" \
    -i "$SMOKE/forks.ini" -f 8 "$SMOKE/forks.yml"
check "ansible-playbook -f 8 forks.yml with FSBPYR_MAX_INSTANCES=4: refused" copy_limit 4
# Ansible's own safeguards and the vault, as in a venv
check "ansible-config: the ansible.cfg of a world-writable directory ignored" world_writable 777
check "ansible-playbook -v no_log.yml: the arguments censored" no_log_censored
check "ansible-vault encrypt_string with a vault ID, ansible-playbook vault.yml" vault_string
check "ansible-vault rekey to a password script, view with it" vault_rekey
check "ansible-console localhost: ping from stdin" console
for collection in "${COLLECTIONS[@]+"${COLLECTIONS[@]}"}"; do
    check "ansible-galaxy collection list: $collection" collection_listed "$collection"
done
# a collection on ANSIBLE_COLLECTIONS_PATH comes before the packed one of its name, whose filter
# dict_kv returns another value
DICT_KV=(-m debug -a "msg={{ ('v' | community.general.dict_kv('k')).k }}")
if in_collections_file community.general; then
    check "a collection of ANSIBLE_COLLECTIONS_PATH before the packed one" \
        expect "from the user's collection" env "ANSIBLE_COLLECTIONS_PATH=$SMOKE/user_collection" \
        "$DIST/ansible" localhost "${DICT_KV[@]}"
    check "ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false hides the packed collections" \
        expect_fail 2 "No filter named 'community.general.dict_kv'" \
        env ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false "$DIST/ansible" localhost "${DICT_KV[@]}"
else
    skip "a collection of ANSIBLE_COLLECTIONS_PATH before the packed one" \
        "community.general is not in collections.yml"
    skip "ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false hides the packed collections" \
        "community.general is not in collections.yml"
fi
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
# a key, a signing request and a certificate made and read with modules of community.crypto
plugin_check community.crypto "ansible-playbook crypto.yml" \
    expect "unreachable=0    failed=0" "$DIST/ansible-playbook" "$SMOKE/crypto.yml"
# the doc fragment of community.library_inventory_filtering_v1 in the documentation of
# docker_containers, which documents the option filters with it
plugin_check "community.library_inventory_filtering_v1 community.docker" \
    "ansible-doc -t inventory community.docker.docker_containers" \
    expect "include/exclude filters" "$DIST/ansible-doc" -t inventory \
    community.docker.docker_containers
# a call of each Python library of app/pyproject.toml; one without a call fails
check "fsbpyr-ansible libraries.py: each library of app/pyproject.toml called" \
    "$DIST/fsbpyr-ansible" "$SMOKE/libraries.py" "$ROOT/app/pyproject.toml"
# after every plugin_check: a collection that none of them ran a plugin of fails, as its packing
# would pass unchecked otherwise
for collection in "${COLLECTIONS[@]+"${COLLECTIONS[@]}"}"; do
    collection=${collection%% *}
    if [[ $PLUGIN_CHECKED != *" $collection "* ]]; then
        check "a plugin of $collection" no_plugin_check "$collection"
    fi
done

finish
