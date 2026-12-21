#!/usr/bin/env bash
# The scale and upgrade job of dist/fsbpyr-ansible, which "make scale" runs and no other target:
# 100 hosts with the local connection at once, the memory of that play against the same play in
# the venv of build/galaxy, and a new build of the executable that starts, and is moved over a
# copy of the old one, while a play runs. It needs fsbpyr, uv and about 7 GB of free memory.
set -euo pipefail

# shellcheck source=tests/lib.sh
. "$(dirname "$0")/lib.sh"
SCALE=$ROOT/tests/scale
VENV=$ROOT/build/galaxy/venv
HOSTS=100
# the executable's peak of memory may be this many tenths of the venv's
BUDGET_TENTHS=13
# the available memory, in kB, without which no check runs: the job took up to 6.9 GiB of it
MEMORY_KB=$((8 * 1024 * 1024))
start_suite scale

if [[ ! -x $VENV/bin/ansible-playbook ]]; then
    echo "$VENV/bin/ansible-playbook is missing: \"make build\" makes it" >&2
    exit 2
fi
available=$(sed -n 's/^MemAvailable: *\([0-9]*\) kB$/\1/p' /proc/meminfo)
if [[ ${available:-0} -lt $MEMORY_KB ]]; then
    echo "no check was run: the job needs $MEMORY_KB kB of available memory, and MemAvailable" \
        "of /proc/meminfo is ${available:-missing} kB" >&2
    exit 2
fi
# The new build, before isolate, with the caller's home, where fsbpyr and uv keep their caches: the
# app's modules without the collections and with one line more, so that its runtime in the cache
# is another one. As the Makefile's BUILD_ENV, without the release key of the shell, and with
# FSBPYR split into words as the Makefile splits it.
mkdir -p "$WORK/app/fsbpyr_ansible" "$WORK/new"
cp "$ROOT/app/pyproject.toml" "$ROOT/app/uv.lock" "$ROOT/app/.python-version" "$WORK/app/"
cp "$ROOT/app/fsbpyr_ansible/"*.py "$WORK/app/fsbpyr_ansible/"
echo "# the new build of tests/scale.sh" >>"$WORK/app/fsbpyr_ansible/__init__.py"
read -ra fsbpyr <<<"${FSBPYR:-fsbpyr}"
if ! env -u FSBPYR_RELEASE_KEY_FILE -u FSBPYR_RELEASE_PASSPHRASE_FILE -u FSBPYR_SIGNING_KEY \
    UV_PYTHON_DOWNLOADS=never "${fsbpyr[@]}" build "$WORK/app" -o "$WORK/new/fsbpyr-ansible" \
    >"$LOGS/new-build.log" 2>&1 </dev/null; then
    echo "no check was run: the new build failed, see $LOGS/new-build.log" >&2
    exit 2
fi
isolate

# HOSTS hosts with the local connection and the executable, or the venv's Python, as their Python
{
    echo "[many]"
    echo "scale-[1:$HOSTS]"
    echo "[many:vars]"
    echo "ansible_connection=local"
    echo 'ansible_python_interpreter="{{ ansible_playbook_python }}"'
} >"$WORK/many.ini"
MANY=(-i "$WORK/many.ini" -f "$HOSTS" "$SCALE/many.yml")

# measured FILE COMMAND...: COMMAND exits 0; the peak of its memory, the Pss summed over it and its
# descendants, goes in kB to FILE
measured() {
    local file=$1
    shift
    "$VENV/bin/python" "$SCALE/peak_pss.py" "$file" "$@" && echo "peak Pss: $(<"$file") kB"
}

# two_plays: two plays of HOSTS hosts at once at the default limit of copies both pass
two_plays() {
    local i pids=() rc=0
    for i in 1 2; do
        env -u FSBPYR_MAX_INSTANCES "$DIST/ansible-playbook" "${MANY[@]}" >"$WORK/play.$i" 2>&1 &
        pids+=("$!")
    done
    for i in "${pids[@]}"; do
        wait "$i" || rc=1
    done
    tail -n 3 "$WORK/play.1" "$WORK/play.2"
    return "$rc"
}

# within_budget: the executable's peak is at most BUDGET_TENTHS tenths of the venv's
within_budget() {
    local executable venv
    executable=$(<"$WORK/peak-executable") && venv=$(<"$WORK/peak-venv") || return
    echo "peak Pss: the executable $executable kB, the venv $venv kB"
    ((executable * 10 <= venv * BUDGET_TENTHS))
}

# beside_a_play: while a play of the executable runs, the new build starts on the same cache, and
# the play ends well
beside_a_play() {
    local play rc=0
    export FSBPYR_CACHE_DIR=$WORK/beside-cache
    "$DIST/ansible-playbook" "$SCALE/slow.yml" >"$WORK/beside.out" 2>&1 &
    play=$!
    sleep 3
    kill -0 "$play" || { echo "the play ended before the new build started"; rc=1; }
    "$WORK/new/ansible" --version || rc=1
    wait "$play" || rc=1
    cat "$WORK/beside.out"
    return "$rc"
}

# replaced: 3 s into a play of a copy of the executable, the new build is moved over that copy; the
# play ends well, and its later modules run the new build, which unpacks a runtime of its own
replaced() {
    local play rc=0 runtimes
    mkdir "$WORK/bin" && cp -P "$DIST"/* "$WORK/bin/" || return
    FSBPYR_CACHE_DIR=$WORK/replaced-cache "$WORK/bin/ansible-playbook" "$SCALE/slow.yml" \
        >"$WORK/replaced.out" 2>&1 &
    play=$!
    sleep 3
    kill -0 "$play" || { echo "the play ended before the new build was moved"; rc=1; }
    cp "$WORK/new/fsbpyr-ansible" "$WORK/bin/.new" &&
        mv "$WORK/bin/.new" "$WORK/bin/fsbpyr-ansible" || rc=1
    wait "$play" || rc=1
    cat "$WORK/replaced.out"
    runtimes=("$WORK"/replaced-cache/runtime/*)
    printf 'unpacked: %s\n' "${runtimes[@]}"
    [[ $rc -eq 0 && ${#runtimes[@]} -eq 2 && -d ${runtimes[0]} && -d ${runtimes[1]} ]]
}

check "ansible-playbook -f $HOSTS on $HOSTS hosts at the default limit of copies" \
    measured "$WORK/peak-executable" env -u FSBPYR_MAX_INSTANCES "$DIST/ansible-playbook" \
    "${MANY[@]}"
check "two plays of $HOSTS hosts at once at the default limit of copies" two_plays
check "the venv's ansible-playbook -f $HOSTS on $HOSTS hosts" \
    measured "$WORK/peak-venv" "$VENV/bin/ansible-playbook" "${MANY[@]}"
check "the executable's peak of memory at most $BUDGET_TENTHS tenths of the venv's" within_budget
check "a new build started on the same cache while a play runs" beside_a_play
check "a new build moved over the executable while a play of it runs" replaced
if [[ -s $WORK/peak-executable && -s $WORK/peak-venv ]]; then
    echo "peak Pss of $HOSTS hosts: the executable $(<"$WORK/peak-executable") kB," \
        "the venv $(<"$WORK/peak-venv") kB"
fi

finish
