"""tests/lib.sh, the harness of the shell suites, run on a copy beside a stand-in executable."""

import os
import shutil
import signal
import subprocess
import time
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parent / "lib.sh"
# variables of the caller that would change what a check of the executable does
CALLER = {
    "ANSIBLE_STDOUT_CALLBACK": "minimal",
    "FSBPYR_TRACE": "1",
    "GIT_DIR": "/nonexistent",
    "DOCKER_HOST": "tcp://192.0.2.1:2375",
    "XDG_CONFIG_HOME": "/nonexistent",
    "LANG": "xx",
    "LANGUAGE": "xx",
    "LC_MESSAGES": "xx",
    "NO_COLOR": "1",
    "FORCE_COLOR": "1",
}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A directory with tests/lib.sh and an executable dist/fsbpyr-ansible that does nothing."""
    (tmp_path / "tests").mkdir()
    shutil.copy(LIB, tmp_path / "tests/lib.sh")
    (tmp_path / "dist").mkdir()
    executable = tmp_path / "dist/fsbpyr-ansible"
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    return tmp_path.resolve()


def write_suite(tree: Path, checks: str) -> Path:
    """TREE/tests/suite.sh: CHECKS between start_suite, isolate and finish."""
    suite = tree / "tests/suite.sh"
    suite.write_text(
        'set -euo pipefail\n. "$(dirname "$0")/lib.sh"\nstart_suite suite\nisolate\n'
        f"{checks}\nfinish\n"
    )
    return suite


def environment(**env: str) -> dict[str, str]:
    """The caller's environment without TEST_STATE, with ENV added."""
    inherited = {name: value for name, value in os.environ.items() if name != "TEST_STATE"}
    return {**inherited, **env}


def ended(pid: int) -> bool:
    """No process has PID, or only a dead one that its new parent has not reaped yet."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return True
    return stat.rpartition(")")[2].split()[0] == "Z"


def run_suite(
    tree: Path, checks: str, stdin: str | None = None, **env: str
) -> subprocess.CompletedProcess[str]:
    """Runs a suite made of CHECKS in TREE, with its state in TREE/build whatever TEST_STATE
    the caller set. It reads STDIN, or /dev/null without it."""
    return subprocess.run(
        ["bash", str(write_suite(tree, checks))],
        cwd=tree,
        env=environment(**env),
        input=stdin,
        stdin=subprocess.DEVNULL if stdin is None else None,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def test_a_check_sees_nothing_of_the_callers_environment(tree: Path) -> None:
    done = run_suite(tree, "check environment env\ncheck directory pwd\n", **CALLER)
    state = tree / "build/suite"
    variables = (state / "logs/1.log").read_text().splitlines()
    assert done.returncode == 0, done.stdout
    assert done.stderr == ""
    assert not {line.partition("=")[0] for line in variables} & CALLER.keys()
    assert f"HOME={state}/home" in variables
    assert f"ANSIBLE_CONFIG={state}/ansible.cfg" in variables
    assert "ANSIBLE_NOCOLOR=1" in variables
    assert "LC_ALL=C.UTF-8" in variables
    assert (state / "ansible.cfg").read_text() == ""
    assert (state / "logs/2.log").read_text() == f"{state}/work\n"


def test_a_relative_test_state_is_taken_from_the_working_directory(tree: Path) -> None:
    done = run_suite(tree, "check environment env\ncheck directory pwd\n", TEST_STATE="relative")
    state = tree / "relative/suite"
    assert done.returncode == 0, done.stdout
    assert f"HOME={state}/home" in (state / "logs/1.log").read_text().splitlines()
    assert (state / "logs/2.log").read_text() == f"{state}/work\n"


def test_each_run_starts_with_an_empty_state(tree: Path) -> None:
    run_suite(tree, 'check first touch "$WORK/first"\n')
    assert (tree / "build/suite/work/first").exists()
    done = run_suite(tree, "check second true\n")
    assert done.returncode == 0, done.stdout
    assert not (tree / "build/suite/work/first").exists()


def test_a_check_beyond_the_time_limit_fails_and_leaves_no_process(tree: Path) -> None:
    # the check's own process and a sleep that it starts in the background
    hang = 'hang() { sleep 30 & echo "$BASHPID $!" >"$WORK/pids"; sleep 30; }\ncheck hang hang\n'
    started = time.monotonic()
    done = run_suite(tree, hang, CHECK_TIMEOUT="1")
    took = time.monotonic() - started
    group, child = (int(pid) for pid in (tree / "build/suite/work/pids").read_text().split())
    assert done.returncode == 1
    assert "FAIL hang (status 124" in done.stdout
    assert took < 20
    assert ended(group)
    assert ended(child)


def test_a_check_that_ends_at_once_is_not_held_to_the_time_limit(tree: Path) -> None:
    # wait -n can miss a job that ended while bash started another; of 400 checks that end at
    # once, about six were then held until the time limit
    started = time.monotonic()
    checks = 'for i in {1..200}; do check "at once $i" true; done\n'
    done = run_suite(tree, checks, CHECK_TIMEOUT="10")
    assert done.returncode == 0, done.stdout
    assert time.monotonic() - started < 10


def test_a_check_that_ignores_sigterm_is_killed_at_the_time_limit(tree: Path) -> None:
    stubborn = (
        'stubborn() { trap "" TERM; sleep 30 & echo "$BASHPID $!" >"$WORK/pids"; wait; }\n'
        "check stubborn stubborn\n"
    )
    started = time.monotonic()
    done = run_suite(tree, stubborn, CHECK_TIMEOUT="1")
    took = time.monotonic() - started
    pids = [int(pid) for pid in (tree / "build/suite/work/pids").read_text().split()]
    assert done.returncode == 1
    assert "FAIL stubborn (status 124" in done.stdout
    assert done.stderr == ""
    assert took < 20
    assert all(ended(pid) for pid in pids)


def test_what_a_passing_check_leaves_running_is_ended(tree: Path) -> None:
    done = run_suite(tree, 'leave() { sleep 30 & echo "$!" >"$WORK/pid"; }\ncheck leave leave\n')
    child = int((tree / "build/suite/work/pid").read_text())
    assert done.returncode == 0, done.stdout
    assert ended(child)


def test_a_check_ended_by_a_signal_fails_without_a_notice_of_bash(tree: Path) -> None:
    done = run_suite(tree, "check killed sh -c 'kill -KILL $$'\n")
    assert done.returncode == 1
    assert "FAIL killed (status 137" in done.stdout
    assert done.stderr == ""


@pytest.mark.parametrize("number", [signal.SIGINT, signal.SIGTERM, signal.SIGHUP])
def test_a_signal_ends_the_suite_and_its_running_check(tree: Path, number: int) -> None:
    waits = 'waits() { echo "$BASHPID" >"$WORK/pid"; sleep 30; }\ncheck waits waits\n'
    suite = write_suite(tree, waits)
    pid_file = tree / "build/suite/work/pid"
    started = time.monotonic()
    # bash cannot trap a signal that was ignored when it started, as under nohup
    with subprocess.Popen(
        ["env", "--default-signal=HUP,INT,TERM", "bash", str(suite)],
        cwd=tree,
        env=environment(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        while not (pid_file.exists() and pid_file.read_text().endswith("\n")):
            assert time.monotonic() - started < 20, "the check did not start"
            time.sleep(0.05)
        process.send_signal(number)
        process.communicate(timeout=20)
    assert process.returncode == 130
    assert ended(int(pid_file.read_text()))


def test_a_check_reads_no_input(tree: Path) -> None:
    done = run_suite(tree, "check input bash -c '! read -r line'\n", stdin="a line of input\n")
    assert done.returncode == 0, done.stdout


def test_expect_fail_wants_the_status_and_the_text(tree: Path) -> None:
    done = run_suite(
        tree,
        "check right expect_fail 3 text bash -c 'echo text >&2; exit 3'\n"
        "check status expect_fail 3 text bash -c 'echo text; exit 4'\n"
        "check words expect_fail 3 text bash -c 'echo other; exit 3'\n"
        "check zero expect text bash -c 'echo text; exit 3'\n",
    )
    assert done.returncode == 1
    assert "ok   right" in done.stdout
    assert "status 4, expected 3" in done.stdout
    assert "the output lacks: text" in done.stdout
    assert "status 3, expected 0" in done.stdout
    assert "1 of 4 checks passed" in done.stdout


def test_the_result_is_counted_and_written_as_junit_xml(tree: Path) -> None:
    done = run_suite(
        tree,
        "check 'a <name> & \"more\"' true\ncheck fails sh -c 'exit 3'\nskip later 'no reason'\n",
    )
    suite = ElementTree.parse(tree / "build/suite/junit.xml").getroot()
    assert done.returncode == 1
    assert "FAIL fails (status 3, log: " in done.stdout
    assert done.stdout.splitlines()[-2:] == ["failed: fails", "1 of 2 checks passed, 1 skipped"]
    assert suite.attrib == {"name": "suite", "tests": "3", "failures": "1", "skipped": "1"}
    assert [case.get("name") for case in suite] == ['a <name> & "more"', "fails", "later"]


@pytest.mark.parametrize("missing", ["removed", "not executable"])
def test_a_missing_executable_ends_the_suite_before_any_check(tree: Path, missing: str) -> None:
    executable = tree / "dist/fsbpyr-ansible"
    if missing == "removed":
        executable.unlink()
    else:
        executable.chmod(0o644)
    done = run_suite(tree, "check never true\n")
    assert done.returncode == 2
    assert len(done.stderr.splitlines()) == 1
    assert "is missing or not executable" in done.stderr
    assert "make build" in done.stderr
    assert done.stdout == ""
    assert not (tree / "build").exists()


@pytest.mark.parametrize(
    ("setting", "named"),
    [
        ({"CHECK_TIMEOUT": "abc"}, "CHECK_TIMEOUT"),
        ({"CHECK_TIMEOUT": "0"}, "CHECK_TIMEOUT"),
        # a regular file where a directory would have to be made, also for root
        ({"TEST_STATE": "file/state"}, "TEST_STATE"),
        ({"TEST_STATE": "with space"}, "TEST_STATE"),
    ],
)
def test_a_setting_it_cannot_use_ends_the_suite_before_any_check(
    tree: Path, setting: dict[str, str], named: str
) -> None:
    (tree / "file").write_text("")
    done = run_suite(tree, "check never true\n", **setting)
    assert done.returncode == 2
    assert len(done.stderr.splitlines()) == 1, done.stderr
    assert named in done.stderr
    assert done.stdout == ""
