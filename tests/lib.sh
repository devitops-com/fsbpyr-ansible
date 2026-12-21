# shellcheck shell=bash
# The harness of the test scripts in tests/. A script sources this file, calls start_suite, then
# isolate, runs its checks with check and ends with finish. Rules for such a script:
# - bash 4.4, coreutils, grep and sed only, which every image of the tests has: no awk, cmp,
#   diff, setsid, ps or pgrep; git only behind "command -v git".
# - A check runs in a subshell with stdin from /dev/null. It cannot set a variable for a later
#   check; what checks share is a file under $WORK. A check writes under $WORK only.
# - Nothing is started in the background outside a check: check waits for any job with wait -n.
# - A check's processes end with it: what it leaves running in its process group is killed. What
#   it starts in a session of its own, as setsid does, is not.
# - After isolate the home is the state's: calls of podman, uv and fsbpyr belong before it.

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
# seconds a check may take
CHECK_TIMEOUT=${CHECK_TIMEOUT:-120}

# start_suite NAME: a new state directory NAME under build/, or under $TEST_STATE, with logs/ and
# work/ in it, and the counters. It ends the script with status 2 and one line on stderr when
# dist/ is not built, or CHECK_TIMEOUT or the state directory cannot be used.
start_suite() {
    SUITE=$1
    if [[ ! $CHECK_TIMEOUT =~ ^[1-9][0-9]*$ ]]; then
        echo "CHECK_TIMEOUT is \"$CHECK_TIMEOUT\": set it to a whole number of seconds above 0" >&2
        exit 2
    fi
    # the physical path, also of a dist/ that is a symlink, as sys.executable gives the executable's
    DIST=$(cd "$ROOT/dist" 2>/dev/null && pwd -P) || DIST=$ROOT/dist
    if [[ ! -x $DIST/fsbpyr-ansible ]]; then
        echo "$DIST/fsbpyr-ansible is missing or not executable: \"make build\" builds it" >&2
        exit 2
    fi
    STATE=${TEST_STATE:-$ROOT/build}/$SUITE
    # an empty cache at every run, so that the unpacking at a first start is tested each time;
    # the state of the last run is kept for a look at a failure
    if ! rm -rf "$STATE" 2>/dev/null || ! mkdir -p "$STATE" 2>/dev/null; then
        echo "cannot create $STATE: set TEST_STATE to a writable directory" >&2
        exit 2
    fi
    # the physical path: isolate changes the working directory, and a relative one would move
    STATE=$(cd "$STATE" && pwd -P)
    # Ansible splits some paths of the checks at a space, which would fail them for no fault of
    # the executable
    if [[ $STATE == *[[:space:]]* ]]; then
        echo "$STATE has a space in it: set TEST_STATE to a directory without one" >&2
        exit 2
    fi
    LOGS=$STATE/logs
    WORK=$STATE/work
    mkdir "$LOGS" "$WORK"
    : >"$STATE/cases.xml"
    n=0
    failed=0
    skipped=0
    failed_names=()
    check_pid=
    check_timer=
    trap 'stop_check; exit 130' INT TERM HUP
}

# isolate: an environment for the executable without the caller's variables named ANSIBLE_*,
# FSBPYR_*, GIT_*, DOCKER_*, XDG_* and LC_*, and LANG, LANGUAGE, NO_COLOR and FORCE_COLOR: each
# changes what Ansible, git, community.docker or a check without a locale variable does. Other
# variables of the caller are kept. Ansible reads an empty ansible.cfg, and the home, the cache and
# every temporary directory are in the state directory, as is the working directory. The
# executable limits the copies a user runs at once; the limit is off, so that the verdict does
# not depend on what else the user runs.
isolate() {
    mkdir -p "$STATE/home" "$STATE/tmp"
    : >"$STATE/ansible.cfg"
    # without the warnings of bash on a locale of the caller that the system lacks
    unset "${!ANSIBLE_@}" "${!FSBPYR_@}" "${!GIT_@}" "${!DOCKER_@}" "${!XDG_@}" "${!LC_@}" \
        LANG LANGUAGE NO_COLOR FORCE_COLOR 2>/dev/null
    export HOME=$STATE/home
    export TMPDIR=$STATE/tmp
    export FSBPYR_CACHE_DIR=$STATE/fsbpyr-cache
    export FSBPYR_MAX_INSTANCES=0
    export ANSIBLE_CONFIG=$STATE/ansible.cfg
    export ANSIBLE_HOME=$STATE/ansible-home
    export ANSIBLE_COLLECTIONS_PATH=$ANSIBLE_HOME/collections
    export ANSIBLE_LOCAL_TEMP=$STATE/ansible-local-tmp
    export ANSIBLE_REMOTE_TEMP=$STATE/ansible-remote-tmp
    export ANSIBLE_ASYNC_DIR=$STATE/ansible-async
    export ANSIBLE_NOCOLOR=1
    export LC_ALL=C.UTF-8
    cd "$WORK" || exit
}

# stop_check: ends the running check with all that it started, and its timer
stop_check() {
    [[ -z $check_pid ]] && return
    kill -TERM -- "-$check_pid" 2>/dev/null || true
    sleep 2
    kill -KILL -- "-$check_pid" 2>/dev/null || true
    kill "$check_timer" 2>/dev/null || true
    wait "$check_pid" "$check_timer" 2>/dev/null || true
    check_pid=
}

# xml TEXT: TEXT with the characters escaped that XML reserves; bash 5.2 needs the "\&"
xml() {
    local text=$1
    text=${text//&/\&amp;}
    text=${text//</\&lt;}
    text=${text//>/\&gt;}
    text=${text//\"/\&quot;}
    printf '%s' "$text"
}

# check NAME COMMAND...: one line of output; ok when COMMAND exits 0 within CHECK_TIMEOUT seconds.
# COMMAND reads /dev/null, its output goes to a log, and it runs in a process group of its own,
# so that the time limit ends everything it started, and so does its end. A failure shows the
# end of the log.
check() {
    local name=$1 status=0 start=$SECONDS
    shift
    n=$((n + 1))
    # the timer first: wait -n can miss a job that ended while bash started another, and would
    # then hold a check that ends at once until the time limit
    set -m
    sleep "$CHECK_TIMEOUT" >/dev/null 2>&1 &
    check_timer=$!
    "$@" >"$LOGS/$n.log" 2>&1 </dev/null &
    check_pid=$!
    set +m
    # without bash's notice of a job ended by a signal: the FAIL line gives the status
    wait -n 2>/dev/null || true
    if kill -0 "$check_pid" 2>/dev/null; then
        stop_check
        echo "ended by the time limit of $CHECK_TIMEOUT s" >>"$LOGS/$n.log"
        status=124
    else
        # what the check left running in its process group
        kill -KILL -- "-$check_pid" 2>/dev/null || true
        kill "$check_timer" 2>/dev/null || true
        wait "$check_pid" 2>/dev/null || status=$?
        wait "$check_timer" 2>/dev/null || true
        check_pid=
    fi
    if [[ $status -eq 0 ]]; then
        echo "ok   $name"
        printf '<testcase name="%s" time="%d"/>\n' "$(xml "$name")" $((SECONDS - start)) \
            >>"$STATE/cases.xml"
    else
        echo "FAIL $name (status $status, log: $LOGS/$n.log)"
        tail -n 20 "$LOGS/$n.log" | sed 's/^/     | /'
        failed=$((failed + 1))
        failed_names+=("$name")
        printf '<testcase name="%s" time="%d"><failure message="status %d, log: %s"/></testcase>\n' \
            "$(xml "$name")" $((SECONDS - start)) "$status" "$(xml "$LOGS/$n.log")" \
            >>"$STATE/cases.xml"
    fi
}

# skip NAME REASON: one line of output for a check that cannot run here, counted apart
skip() {
    echo "skip $1 ($2)"
    skipped=$((skipped + 1))
    printf '<testcase name="%s"><skipped message="%s"/></testcase>\n' "$(xml "$1")" "$(xml "$2")" \
        >>"$STATE/cases.xml"
}

# expect TEXT COMMAND...: COMMAND exits 0 and its output contains TEXT
expect() {
    expect_fail 0 "$@"
}

# expect_fail STATUS TEXT COMMAND...: COMMAND exits with STATUS and its output, stdout and stderr
# together, contains TEXT
expect_fail() {
    local status=$1 text=$2 out rc=0
    shift 2
    out=$("$@" 2>&1) || rc=$?
    printf '%s\n' "$out"
    if [[ $rc -ne $status ]]; then
        echo "status $rc, expected $status"
        return 1
    fi
    [[ $out == *"$text"* ]] || { echo "the output lacks: $text"; return 1; }
}

# streams COMMAND...: runs COMMAND with its stdout in $WORK/stdout and its stderr in $WORK/stderr,
# shows both and returns COMMAND's status
streams() {
    local rc=0
    "$@" >"$WORK/stdout" 2>"$WORK/stderr" || rc=$?
    sed 's/^/stdout: /' "$WORK/stdout"
    sed 's/^/stderr: /' "$WORK/stderr"
    return "$rc"
}

# finish: the result as $STATE/junit.xml and as the last line; the status is 0 when no check failed
finish() {
    local name
    {
        printf '<testsuite name="%s" tests="%d" failures="%d" skipped="%d">\n' \
            "$(xml "$SUITE")" $((n + skipped)) "$failed" "$skipped"
        cat "$STATE/cases.xml"
        echo '</testsuite>'
    } >"$STATE/junit.xml"
    for name in "${failed_names[@]+"${failed_names[@]}"}"; do
        echo "failed: $name"
    done
    if [[ $skipped -eq 0 ]]; then
        echo "$((n - failed)) of $n checks passed"
    else
        echo "$((n - failed)) of $n checks passed, $skipped skipped"
    fi
    [[ $failed -eq 0 ]]
}
