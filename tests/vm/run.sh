#!/usr/bin/env bash
# One run of tests/vm/site.yml as in production, but at the highest verbosity: Ansible makes two VMs
# with qemu, Debian 13 and Rocky 10, and works on both at the same time over SSH with pipelining;
# then 150 of its modules run at the same moment on this machine.
#     tests/vm/run.sh dist|venv [NAME]
# dist is dist/fsbpyr-ansible, venv the same ansible-core and libraries in a venv, with a copy of the
# same collections, to compare the logs with. ANSIBLE_PIPELINING=0 turns pipelining off, which is
# Ansible's default. All that a run writes is in build/vm/NAME, by default build/vm/dist or
# build/vm/venv, which a new run empties. After a failure the VMs that still run are not stopped: the
# end of the output says how to log in to each and how to stop it. Runs with different NAMEs can run
# at the same time when VM_SSH_PORT and VM_HTTP_PORT, the ports on 127.0.0.1 that lead to the first
# VM, differ by two or more: the second VM has the next ones. It needs "make build" before, KVM,
# qemu, cloud-localds, ssh, the network, and 14 GB of free memory: 8 for the VMs, 6 for the 150
# modules. venv needs uv too.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
VM=$ROOT/build/vm
VENV=$VM/controller-venv
SSH_PORT=${VM_SSH_PORT:-22220}
HTTP_PORT=${VM_HTTP_PORT:-28080}
# the visitors of inventory.yml: with fewer forks they would wait for each other in vain
FORKS=150
TIME_LIMIT=45m
# seconds that each step before the playbook may take
STEP_LIMIT=600
# ssh makes its control socket at $STATE/home/.ansible/cp/, with 27 characters more, and the path of
# a socket has at most 107
STATE_LENGTH=62

kind=${1-}
name=${2:-$kind}
if [[ $# -gt 2 || ! $kind =~ ^(dist|venv)$ || ! $name =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ||
    $name =~ ^(downloads|collections|controller-venv)$ ]]; then
    echo "usage: tests/vm/run.sh dist|venv [NAME], NAME of letters, digits, - and _, and not" \
        "downloads, collections or controller-venv, which runs share" >&2
    exit 2
fi
STATE=$VM/$name
if [[ ${#STATE} -gt $STATE_LENGTH || $STATE == *[[:space:]]* ]]; then
    echo "$STATE has a space in it or more than $STATE_LENGTH characters, too many for the control" \
        "socket of ssh: use a shorter NAME or a clone in another directory" >&2
    exit 2
fi

# running_vms: the directories of the VMs of this state directory whose qemu runs
running_vms() {
    local file pid
    for file in "$STATE"/*/qemu.pid; do
        if pid=$(cat "$file" 2>/dev/null) && grep -qsaF "$file" "/proc/$pid/cmdline"; then
            dirname "$file"
        fi
    done
}

# vm_help DIRECTORY...: how to log in to each VM and how to stop it
vm_help() {
    local vm
    for vm in "$@"; do
        echo "the VM $(basename "$vm") still runs"
        echo "log in: $(<"$vm/login")"
        echo "stop:   kill $(<"$vm/qemu.pid")"
    done
}

# one run of a NAME at a time: a second one would empty the state directory of the first
mkdir -p "$VM"
exec 8>"$VM/run-$name.lock"
if ! flock --nonblock 8; then
    echo "another tests/vm/run.sh with the NAME $name still runs" >&2
    exit 2
fi
mapfile -t vms < <(running_vms)
if [[ ${#vms[@]} -gt 0 ]]; then
    vm_help "${vms[@]}" >&2
    echo "stop the VMs of $STATE before a new run with the NAME $name" >&2
    exit 2
fi
if [[ $kind == dist ]]; then
    BIN=$ROOT/dist
    collections=$STATE/no-collections
else
    BIN=$VENV/bin
    collections=$VM/collections
fi
if [[ ! -x $ROOT/dist/fsbpyr-ansible || ! -d $ROOT/app/fsbpyr_ansible/ansible_collections ]]; then
    echo "dist/fsbpyr-ansible or the collections in app/ are missing: \"make build\" makes them" >&2
    exit 2
fi
rm -rf "$STATE"
mkdir -p "$STATE/home" "$STATE/tmp" "$STATE/no-collections" "$VM/downloads" "$VM/collections"
: >"$STATE/ansible.cfg"

# The venv and the copy of the collections, which runs share: one run at a time makes them. The
# copy, as Python writes bytecode beside what it imports and the build packs all below app/; it is
# made again when collections.sha256 changes, which records the content of the collections.
if [[ $kind == venv ]]; then
    (
        if ! flock --wait "$STEP_LIMIT" 9; then
            echo "another run has held $VM/prepare.lock for $STEP_LIMIT seconds" >&2
            exit 2
        fi
        env UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT="$VENV" \
            timeout --verbose --foreground --kill-after=30s "$STEP_LIMIT" \
            uv sync --project "$ROOT/app" --locked --no-install-project --extra collections --quiet
        if ! cmp -s "$ROOT/collections.sha256" "$VM/collections/copied.sha256"; then
            rm -rf "$VM/collections/ansible_collections"
            cp -R "$ROOT/app/fsbpyr_ansible/ansible_collections" "$VM/collections/"
            cp "$ROOT/collections.sha256" "$VM/collections/copied.sha256"
        fi
    ) 9>"$VM/prepare.lock"
fi

# The whole environment of Ansible, the same for both kinds but for the collections. As in
# production it has no variable of fsbpyr: the entry point sets the limit of copies to 4096, and the
# cache is in HOME. ANSIBLE_HOME, the local temporary files and the control sockets of ssh are in
# HOME by default too, but the module files of localhost would go to the home of the password
# database: ANSIBLE_REMOTE_TEMP moves them, and inventory.yml gives the VMs their default back. The
# log file never has the lines of ANSIBLE_DEBUG, with most of what ssh says at its verbosity 3:
# ansible-core writes them to stdout only.
environment=(
    PATH=/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin
    HOME="$STATE/home"
    TMPDIR="$STATE/tmp"
    LC_ALL=C.UTF-8
    ANSIBLE_CONFIG="$STATE/ansible.cfg"
    ANSIBLE_COLLECTIONS_PATH="$collections"
    ANSIBLE_REMOTE_TEMP="$STATE/ansible-remote-tmp"
    ANSIBLE_PIPELINING="${ANSIBLE_PIPELINING:-1}"
    ANSIBLE_FORKS="$FORKS"
    ANSIBLE_NOCOLOR=1
    ANSIBLE_LOG_VERBOSITY=6
    ANSIBLE_SSH_VERBOSITY=3
)
# left out where the versions and the configuration are recorded, which they would bury
logging=(ANSIBLE_LOG_PATH="$STATE/ansible.log" ANSIBLE_DEBUG=1 ANSIBLE_DISPLAY_TRACEBACK=always)
limited=(timeout --verbose --foreground --kill-after=30s "$STEP_LIMIT" env -i "${environment[@]}")
if ! {
    date --iso-8601=seconds
    echo "kind $kind"
    sha256sum "$ROOT/dist/fsbpyr-ansible"
    printf '%s\n' "${environment[@]}" "${logging[@]}"
    "${limited[@]}" "$BIN/ansible" --version &&
        "${limited[@]}" "$BIN/ansible-config" dump --only-changed
} >"$STATE/record.txt" 2>&1 </dev/null; then
    echo "ansible --version or ansible-config dump failed: see $STATE/record.txt" >&2
    exit 2
fi

echo "$BIN/ansible-playbook tests/vm/site.yml"
echo "logs: $STATE/ansible.log, stdout.log and stderr.log beside it"
status=0
# Ctrl-C ends the playbook but not this script, which goes on to say how to reach the VMs
trap : INT
timeout --foreground --kill-after=30s "$TIME_LIMIT" \
    env -i "${environment[@]}" "${logging[@]}" "$BIN/ansible-playbook" -vvvvvv \
    -e "vm_state=$STATE vm_downloads=$VM/downloads vm_ssh_port=$SSH_PORT vm_http_port=$HTTP_PORT" \
    -i "$ROOT/tests/vm/inventory.yml" "$ROOT/tests/vm/site.yml" \
    >"$STATE/stdout.log" 2>"$STATE/stderr.log" </dev/null 8>&- || status=$?
# the recap, with one line for all visitors that did not fail
passed='^visitor-[0-9]+ +: ok=.* unreachable=0 +failed=0 '
grep -E '^[a-z0-9-]+ +: ok=[0-9]+ ' "$STATE/stdout.log" | grep -vE "$passed" ||
    echo "no recap: the playbook did not end"
echo "visitors that did not fail: $(grep -cE "$passed" "$STATE/stdout.log")"
mapfile -t vms < <(running_vms)
vm_help "${vms[@]}"
echo "status $status"
exit "$status"
