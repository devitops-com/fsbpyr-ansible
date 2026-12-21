#!/usr/bin/env bash
# Run by tests/containers.sh as root in the image of the Containerfile beside it: Ansible over SSH
# to this container's own sshd, on loopback, and become through sudo.
set -euo pipefail

# shellcheck source=tests/lib.sh
. "$(dirname "$0")/../lib.sh"
start_suite ssh
isolate

# A test fixture, not a secret: the password of the user target of the image, which the
# Containerfile sets, for its sshd on loopback in a container without a network.
PASSWORD=smoke-throwaway-password
export ANSIBLE_HOST_KEY_CHECKING=False
# no ControlPersist, so that each check logs in by its own means: with Ansible's default, a check
# by password reused the connection that a check by key had left open, and passed with any password
export ANSIBLE_SSH_ARGS="-o ControlMaster=no"
# the temporary directory of the modules is each host's and each user's own, not the state's,
# which the user target cannot create
unset ANSIBLE_REMOTE_TEMP
# Two exceptions to the rules of tests/lib.sh, as the container is thrown away after this script:
# sshd runs outside a check, but it detaches itself and is no job of this shell, so wait -n does
# not see it, and it ends with the container; /home/target is written outside $WORK.
/usr/sbin/sshd -p 2222 -o ListenAddress=127.0.0.1
ssh-keygen -q -t ed25519 -N '' -f "$WORK/key"
install -d -m 700 -o target -g target /home/target/.ssh
install -m 600 -o target -g target "$WORK/key.pub" /home/target/.ssh/authorized_keys
cat >"$WORK/inventory.ini" <<INVENTORY
[ssh]
by-key ansible_ssh_private_key_file=$WORK/key
by-password ansible_password=$PASSWORD
[ssh:vars]
ansible_host=127.0.0.1
ansible_port=2222
ansible_user=target
ansible_become_password=$PASSWORD
INVENTORY
ANSIBLE=("$DIST/ansible" -i "$WORK/inventory.ini")

check "SSH by key: ping" expect '"ping": "pong"' "${ANSIBLE[@]}" by-key -m ping
check "SSH by key, ANSIBLE_PIPELINING=1: ping" \
    expect '"ping": "pong"' env ANSIBLE_PIPELINING=1 "${ANSIBLE[@]}" by-key -m ping
# the password goes to ssh through SSH_ASKPASS, which starts the link ansible beside sys.argv[0]
check "SSH by password: ping" expect '"ping": "pong"' "${ANSIBLE[@]}" by-password -m ping
check "SSH by password, in the named form: ping" expect '"ping": "pong"' \
    "$DIST/fsbpyr-ansible" ansible -i "$WORK/inventory.ini" by-password -m ping
check "SSH, become root through sudo with a password" \
    expect "uid=0(root)" "${ANSIBLE[@]}" by-key -b -m command -a id
# sudo does not pass FSBPYR_CACHE_DIR on, and the module runs as nohome with the executable as its
# Python, whose cache would be in nohome's home
check "become a user without a writable home: the module fails for want of a cache" \
    expect_fail 2 "set FSBPYR_CACHE_DIR to a writable directory" \
    "$DIST/ansible" localhost -b --become-user nohome -m command -a id
check "become a user without a writable home, FSBPYR_CACHE_DIR in the task's environment" \
    expect "unreachable=0    failed=0" "$DIST/ansible-playbook" "$ROOT/tests/containers/nohome.yml"

finish
