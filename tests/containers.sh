#!/usr/bin/env bash
# The container suite of dist/fsbpyr-ansible, with podman and without a network: tests/smoke.sh on
# each distribution as root and as nobody, the starts that must fail, and SSH and become.
# "tests/containers.sh images" fetches the images that are missing and builds the one of
# tests/containers/Containerfile when it is missing, which needs the network; an image that is
# there is never updated.
set -euo pipefail

# A run of tests/smoke.sh in a container is one check here. The nine runs took 46 to 56 s each on
# the build machine; 300 s leaves room for a slower machine and for one check of a run that ends
# at its own limit of 120 s.
CHECK_TIMEOUT=${CHECK_TIMEOUT:-300}
# shellcheck source=tests/lib.sh
. "$(dirname "$0")/lib.sh"

DEBIAN=docker.io/library/debian:12
DISTRIBUTIONS=("$DEBIAN" docker.io/library/ubuntu:24.04
    registry.access.redhat.com/ubi9/ubi-minimal:latest registry.suse.com/bci/bci-base:15.7)
MUSL=docker.io/library/alpine:3.22
GLIBC_2_28=docker.io/library/almalinux:8
# the image of tests/containers/Containerfile, named after that file's content
SSHD=localhost/fsbpyr-ansible-sshd:$(sha256sum <"$ROOT/tests/containers/Containerfile" | cut -c1-12)

if ! command -v podman >/dev/null; then
    echo "podman is not installed: the container suite did not run" >&2
    exit 2
fi
if [[ ${1-} == images ]]; then
    for image in "${DISTRIBUTIONS[@]}" "$MUSL" "$GLIBC_2_28"; do
        if podman image exists "$image"; then
            echo "$image is there"
        else
            podman pull "$image"
        fi
    done
    if podman image exists "$SSHD"; then
        echo "$SSHD is there"
    else
        # its FROM image was fetched above, and is not updated
        podman build --pull=never -t "$SSHD" "$ROOT/tests/containers"
    fi
    exit
fi
missing=0
for image in "${DISTRIBUTIONS[@]}" "$MUSL" "$GLIBC_2_28" "$SSHD"; do
    if ! podman image exists "$image"; then
        echo "the image $image is missing" >&2
        missing=1
    fi
done
if [[ $missing -ne 0 ]]; then
    echo "\"make images\" fetches and builds the images: the container suite did not run" >&2
    exit 2
fi
start_suite containers

# in_container IMAGE [OPTION...] -- COMMAND...: COMMAND in a new container of IMAGE, made with the
# OPTIONs of podman run: no network, the repository read-only at /r, a tmpfs at /state for the
# state of the test scripts. podman ends the container at the time limit of the check, also when
# the check's end has killed podman run itself.
in_container() {
    local image=$1 options=()
    shift
    while [[ $1 != -- ]]; do
        options+=("$1")
        shift
    done
    shift
    podman run --rm --network=none --pull=never --security-opt label=disable \
        --timeout "$CHECK_TIMEOUT" -v "$ROOT:/r:ro" --tmpfs /state:rw,exec,mode=1777 \
        -e TEST_STATE=/state "${options[@]+"${options[@]}"}" "$image" "$@"
}

# On a controller without Python, tests/smoke.sh then shows that the implicit localhost, and a host
# of an inventory with the documented variable, need none.
for image in "${DISTRIBUTIONS[@]}"; do
    check "$image: no Python" \
        in_container "$image" -- sh -c '! command -v python3 && ! command -v python'
    for user in root nobody; do
        check "$image as $user: tests/smoke.sh" \
            in_container "$image" --user "$user" -- bash /r/tests/smoke.sh
    done
done
check "$DEBIAN, read-only root: tests/smoke.sh" \
    in_container "$DEBIAN" --read-only -- bash /r/tests/smoke.sh
# the starts that must fail, each with its status and a line that says why
check "$DEBIAN, read-only root, no FSBPYR_CACHE_DIR: status 1" \
    expect_fail 1 "set FSBPYR_CACHE_DIR to a writable directory" \
    in_container "$DEBIAN" --read-only -- /r/dist/ansible --version
check "$DEBIAN as nobody, whose home is not writable, no FSBPYR_CACHE_DIR: status 1" \
    expect_fail 1 "set FSBPYR_CACHE_DIR to a writable directory" \
    in_container "$DEBIAN" --user nobody -- /r/dist/ansible --version
check "$DEBIAN, the cache on a noexec mount: the start is refused, status 70" \
    expect_fail 70 "on a noexec mount" in_container "$DEBIAN" \
    --tmpfs /c:rw,noexec,mode=1777 -e FSBPYR_CACHE_DIR=/c -- /r/dist/ansible --version
check "$DEBIAN without libgcc_s.so.1: the start is refused, status 70" \
    expect_fail 70 "libgcc_s.so.1: cannot open shared object file" \
    in_container "$DEBIAN" -e FSBPYR_CACHE_DIR=/state/cache -- \
    sh -c 'find / -xdev -name libgcc_s.so.1 -delete; exec /r/dist/ansible --version'
check "$MUSL, musl: the shell's \"not found\", status 127" \
    expect_fail 127 "not found" in_container "$MUSL" -- sh -c "/r/dist/ansible --version"
check "$GLIBC_2_28, glibc 2.28: the loader's message, status 1" \
    expect_fail 1 "version \`GLIBC_2.34' not found" \
    in_container "$GLIBC_2_28" -- sh -c "/r/dist/ansible --version"
check "$SSHD: SSH by key and by password, become through sudo" \
    in_container "$SSHD" -- bash /r/tests/containers/ssh.sh

finish
