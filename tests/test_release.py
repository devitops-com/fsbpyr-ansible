"""release.py, the script of "make release": its pure functions, and runs of it as a process in a
git repository of its own on main, with a copy of release.py, the stand-in of make first on PATH,
whose gates do nothing or what the test asks, the stand-in of dist/fsbpyr-ansible-version, which
prints the report that the test wrote, and before both a git that logs its arguments and runs the
real one. Each run checks the exit status, the output, build/release and the log."""

import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import pytest

import release

REPOSITORY = Path(__file__).resolve().parent.parent
STUBS = REPOSITORY / "tests/stubs"
# Found before the wrapper comes first on PATH
GIT = shutil.which("git") or "git"
COLLECTIONS = "app/fsbpyr_ansible/ansible_collections"
LIST = "build/release/fsbpyr-ansible-0.1.0-pins.txt"
NOTES = "build/release/notes.md"
# The day of the release, and the time at which the tests tag it
DATE = "2026-12-21"
TAGGED = "2026-12-21T12:00:00+00:00"

PYPROJECT_TOML = '[project]\nname = "fsbpyr-ansible"\nversion = "0.1.0"\n'
CHANGELOG_MD = """\
# Changelog

All notable changes to this project are documented in this file.

## [Unreleased]

## [0.1.0] - 2026-12-21

### Added

- The first release, whose entry
  takes two lines.
"""
SECTION = "### Added\n\n- The first release, whose entry\n  takes two lines.\n"

EXPECTED_NOTES = (
    "fsbpyr-ansible 0.1.0 is this repository at the tag v0.1.0. No executable is published:"
    " you build it. Your build fetches ansible-core and the other Python distributions from PyPI"
    " and the collections from Ansible Galaxy, and fsbpyr adds CPython and the libraries that it"
    " embeds, each under its own licence.\n"
    "\n"
    "```sh\n"
    "git clone --branch v0.1.0 --depth 1 https://github.com/devitops-com/fsbpyr-ansible.git\n"
    "cd fsbpyr-ansible\n"
    "make build\n"
    "```\n"
    "\n"
    "The build needs fsbpyr, uv, a CPython of the version in `app/.python-version` that uv finds,"
    " make, coreutils and git; see README.md. The attached"
    " `fsbpyr-ansible-0.1.0-pins.txt` lists what a build from this tag packs, as the build that"
    " was tested for this release reports it. `dist/fsbpyr-ansible-version` prints the same list"
    " for your build.\n"
    "\n"
    "## Changes\n"
    "\n" + SECTION
)
PRINTED = (
    "Wrote build/release/notes.md and build/release/fsbpyr-ansible-0.1.0-pins.txt.\n"
    "Nothing was pushed or published. To publish, read both files, then run in this order:\n"
    "  git push --atomic origin main v0.1.0\n"
    "  git push --atomic hub main v0.1.0\n"
    "  gh release create v0.1.0 --repo devitops-com/fsbpyr-ansible --verify-tag"
    ' --title "fsbpyr-ansible 0.1.0" --notes-file build/release/notes.md'
    " build/release/fsbpyr-ansible-0.1.0-pins.txt\n"
)
# The git commands of the checks, as the wrapper logs them, and the gates
READS = [
    "git rev-parse --local-env-vars",
    "git status --porcelain --untracked-files=normal",
    "git branch --show-current",
    "git rev-parse HEAD",
    "git for-each-ref --format=%(refname) %(objecttype) %(*objectname) %(taggerdate:short)"
    " refs/tags/v0.1.0",
]
GATES = "make check containers"
MISREPORTED = (
    "release.py: dist/fsbpyr-ansible-version does not report a build of the release: it does not"
    ' start "fsbpyr-ansible 0.1.0", "source v0.1.0", "commit {commit}", "modified no"\n'
)


def changelog(below_unreleased: str) -> str:
    """CHANGELOG.md with BELOW_UNRELEASED after the line "## [Unreleased]"."""
    return CHANGELOG_MD.split("## [Unreleased]\n")[0] + "## [Unreleased]\n" + below_unreleased


# CHANGELOG.md that release.py refuses for the release 0.1.0, with the message
REFUSED_CHANGELOGS = {
    "no Unreleased": (
        CHANGELOG_MD.replace("## [Unreleased]\n\n", ""),
        'CHANGELOG.md has no "## [Unreleased]", or more than one',
    ),
    "two Unreleased": (
        CHANGELOG_MD + "\n## [Unreleased]\n",
        'CHANGELOG.md has no "## [Unreleased]", or more than one',
    ),
    "entries under Unreleased": (
        changelog("\n### Fixed\n\n- A fix.\n\n## [0.1.0] - 2026-12-21\n\n- The first release.\n"),
        'CHANGELOG.md has entries under "## [Unreleased]": they belong under'
        ' "## [0.1.0] - YYYY-MM-DD"',
    ),
    "nothing below Unreleased": (
        changelog("\n"),
        'CHANGELOG.md: the section below "## [Unreleased]" is "", not "## [0.1.0] - YYYY-MM-DD"',
    ),
    "another version": (
        changelog("\n## [0.0.9] - 2026-12-21\n\n- The first release.\n"),
        'CHANGELOG.md: the section below "## [Unreleased]" is "## [0.0.9] - 2026-12-21", not'
        ' "## [0.1.0] - YYYY-MM-DD"',
    ),
    "an invalid date": (
        changelog("\n## [0.1.0] - 2026-02-30\n\n- The first release.\n"),
        'CHANGELOG.md: the section below "## [Unreleased]" is "## [0.1.0] - 2026-02-30", not'
        ' "## [0.1.0] - YYYY-MM-DD"',
    ),
    "no date": (
        changelog("\n## [0.1.0]\n\n- The first release.\n"),
        'CHANGELOG.md: the section below "## [Unreleased]" is "## [0.1.0]", not'
        ' "## [0.1.0] - YYYY-MM-DD"',
    ),
    "no entry": (
        changelog("\n## [0.1.0] - 2026-12-21\n\n### Added\n\n## [0.0.9] - 2026-12-01\n\n- Old.\n"),
        'CHANGELOG.md: the section "## [0.1.0] - 2026-12-21" has no entry',
    ),
}


@pytest.mark.parametrize(
    ("text", "version", "section"),
    [
        (CHANGELOG_MD, "0.1.0", SECTION),
        (
            changelog(
                "\n\n## [0.2.0] - 2027-01-05\n  \n### Fixed\n\n- A fix.\n\n \n"
                "## [0.1.0] - 2026-12-21\n\n- The first release.\n"
            ),
            "0.2.0",
            "### Fixed\n\n- A fix.\n",
        ),
        (
            CHANGELOG_MD + "\n[0.1.0]: https://example.invalid/v0.1.0\n",
            "0.1.0",
            SECTION,
        ),
    ],
    ids=["the first release", "an earlier section below", "link references after it"],
)
def test_the_section_is_the_entries_below_its_heading(
    text: str, version: str, section: str
) -> None:
    date = "2027-01-05" if version == "0.2.0" else DATE
    assert release.changelog_section(text, version) == (date, section)


@pytest.mark.parametrize(
    ("text", "message"), REFUSED_CHANGELOGS.values(), ids=REFUSED_CHANGELOGS.keys()
)
def test_a_changelog_without_the_section_of_the_release_is_refused(text: str, message: str) -> None:
    with pytest.raises(release.Failure) as raised:
        release.changelog_section(text, "0.1.0")
    assert str(raised.value) == message


def test_the_notes_say_what_a_release_is_then_give_the_section() -> None:
    assert release.notes("0.1.0", SECTION) == EXPECTED_NOTES


def report(commit: str, modified: str = "no") -> str:
    """What dist/fsbpyr-ansible-version prints for a build of COMMIT at the tag v0.1.0."""
    return (
        f"fsbpyr-ansible 0.1.0\nsource v0.1.0\ncommit {commit}\nmodified {modified}\n"
        "# Python distributions, pinned by app/uv.lock\n"
        "distribution ansible-core 2.22.1\n"
    )


@dataclass(frozen=True)
class Root:
    """The repository of a test's runs, and beside it the log of the stand-ins and of git, the
    report that the stand-in of dist/fsbpyr-ansible-version prints, the FSBPYR_* variables that
    it was started with, and the wrapper of git."""

    path: Path
    scratch: Path

    @property
    def log(self) -> Path:
        return self.scratch / "log"

    @property
    def report(self) -> Path:
        return self.scratch / "report"

    @property
    def seen(self) -> Path:
        return self.scratch / "environment"

    @property
    def bin(self) -> Path:
        return self.scratch / "bin"


def tag(git: Callable[..., str], root: Path, date: str = TAGGED) -> None:
    """Makes the annotated tag v0.1.0 at HEAD of ROOT, made on DATE, or moves it there."""
    environment = {"GIT_COMMITTER_DATE": date}
    git(root, "tag", "-f", "-a", "v0.1.0", "-m", "fsbpyr-ansible 0.1.0", environment=environment)


def commit(git: Callable[..., str], root: Path, file: str, text: str) -> None:
    """Commits TEXT as FILE of ROOT and moves the tag v0.1.0 to that commit."""
    (root / file).write_text(text, encoding="utf-8")
    git(root, "commit", "-q", "-am", "chore: release 0.1.0")
    tag(git, root)


@pytest.fixture
def root(tmp_path: Path, git: Callable[..., str]) -> Root:
    """A repository on main whose one commit has release.py, the repository's .gitignore,
    app/pyproject.toml of version 0.1.0 and CHANGELOG.md with the section of 0.1.0, of the day
    of the annotated tag v0.1.0 at that commit; and, which git ignores, the fetched collections
    and the stand-in of dist/fsbpyr-ansible-version, with the report of a build of the release."""
    made = Root(tmp_path / "root", tmp_path / "scratch")
    texts = {"app/pyproject.toml": PYPROJECT_TOML, "CHANGELOG.md": CHANGELOG_MD}
    for file, text in texts.items():
        (made.path / file).parent.mkdir(parents=True, exist_ok=True)
        (made.path / file).write_text(text, encoding="utf-8")
    for file in ("release.py", ".gitignore"):
        shutil.copy(REPOSITORY / file, made.path / file)
    git(made.path, "init", "-q", "-b", "main")
    git(made.path, "add", "-A")
    git(made.path, "commit", "-q", "-m", "chore: release 0.1.0")
    tag(git, made.path)
    (made.path / COLLECTIONS / "ansible/posix").mkdir(parents=True)
    reporter = made.path / "dist/fsbpyr-ansible-version"
    reporter.parent.mkdir()
    shutil.copy(STUBS / "fsbpyr-ansible-version", reporter)
    reporter.chmod(0o755)
    made.bin.mkdir(parents=True)
    wrapper = made.bin / "git"
    wrapper.write_text(f'#!/bin/sh\necho "git $*" >>"$STUB_LOG"\nexec {shlex.quote(GIT)} "$@"\n')
    wrapper.chmod(0o755)
    made.report.write_text(report(head(git, made)), encoding="utf-8")
    return made


def head(git: Callable[..., str], root: Root) -> str:
    return git(root.path, "rev-parse", "HEAD").strip()


def environment(root: Root, variables: dict[str, str]) -> dict[str, str]:
    """The caller's environment without its variables named STUB_*, GIT_* and FSBPYR_*, with the
    wrapper of git and the stand-ins first on PATH, git without the configuration of the user and
    of the system, the settings of the stand-ins, and VARIABLES."""
    inherited = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("STUB_", "GIT_", "FSBPYR_"))
    }
    own = {
        "PATH": os.pathsep.join([str(root.bin), str(STUBS), os.environ["PATH"]]),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "STUB_LOG": str(root.log),
        "STUB_REPORT": str(root.report),
        "STUB_ENVIRONMENT": str(root.seen),
    }
    return inherited | own | variables


@dataclass(frozen=True)
class Done:
    """A run of release.py: its exit status, its output and the commands that git and the
    stand-in of make logged."""

    status: int
    stdout: str
    stderr: str
    commands: list[str]


def logged(root: Root) -> list[str]:
    return root.log.read_text().splitlines() if root.log.exists() else []


def run(root: Root, **variables: str) -> Done:
    """Runs release.py of ROOT, from another directory, with VARIABLES in its environment."""
    done = subprocess.run(
        [sys.executable, str(root.path / "release.py")],
        cwd=root.scratch,
        env=environment(root, variables),
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return Done(done.returncode, done.stdout, done.stderr, logged(root))


def written(root: Root) -> list[str]:
    """The files below build/release of ROOT."""
    output = root.path / "build/release"
    return sorted(str(path.relative_to(output)) for path in output.rglob("*"))


def test_a_tagged_release_is_checked_and_gets_its_notes_and_its_list(
    root: Root, git: Callable[..., str]
) -> None:
    caller = {"FSBPYR_TRACE": "1", "FSBPYR_CACHE_DIR": "/elsewhere", "FSBPYR_MAX_INSTANCES": "8"}
    done = run(root, **caller)
    assert (done.status, done.stderr) == (0, "")
    assert done.stdout == PRINTED
    # git only reads, and make runs the gates once
    assert done.commands == [*READS, GATES]
    assert written(root) == ["fsbpyr-ansible-0.1.0-pins.txt", "notes.md"]
    assert (root.path / LIST).read_bytes() == root.report.read_bytes()
    assert (root.path / NOTES).read_text(encoding="utf-8") == EXPECTED_NOTES
    # the gates fetched the collections anew
    assert not (root.path / COLLECTIONS).exists()
    cache = root.path / "build/release/cache"
    assert root.seen.read_text() == f"FSBPYR_CACHE_DIR={cache}\nFSBPYR_MAX_INSTANCES=0\n"
    assert git(root.path, "status", "--porcelain") == ""
    assert git(root.path, "tag") == "v0.1.0\n"


def test_the_git_variables_of_the_caller_do_not_change_what_is_checked(
    root: Root, git: Callable[..., str], tmp_path: Path
) -> None:
    """As in a git hook, whose GIT_DIR names the repository of the hook."""
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "next")
    git(other, "commit", "-q", "--allow-empty", "-m", "other")
    (other / "untracked").touch()
    variables = {
        "GIT_DIR": str(other / ".git"),
        "GIT_WORK_TREE": str(other),
        "GIT_INDEX_FILE": str(other / ".git/index"),
    }
    done = run(root, **variables)
    assert (done.status, done.stderr) == (0, "")
    assert done.commands == [*READS, GATES]


def test_the_report_is_read_without_input_and_within_a_limit(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    started: list[dict[str, object]] = []

    def started_run(command: list[str], **options: object) -> subprocess.CompletedProcess[bytes]:
        started.append(options)
        return subprocess.CompletedProcess(command, 0, stdout=b"the report\n")

    monkeypatch.setattr(release, "ROOT", tmp_path)
    monkeypatch.setattr(subprocess, "run", started_run)
    assert release.report() == b"the report\n"
    assert [(options["stdin"], options["timeout"]) for options in started] == [
        (subprocess.DEVNULL, 120)
    ]


def untracked_file(root: Root, git: Callable[..., str]) -> None:
    (root.path / "x").touch()


def untracked_file_not_shown(root: Root, git: Callable[..., str]) -> None:
    git(root.path, "config", "status.showUntrackedFiles", "no")
    (root.path / "x").touch()


def changed_file(root: Root, git: Callable[..., str]) -> None:
    (root.path / "CHANGELOG.md").write_text(CHANGELOG_MD + "\n", encoding="utf-8")


def no_git(root: Root, git: Callable[..., str]) -> None:
    shutil.rmtree(root.path / ".git")


def another_branch(root: Root, git: Callable[..., str]) -> None:
    git(root.path, "checkout", "-q", "-b", "next")


def detached_head(root: Root, git: Callable[..., str]) -> None:
    git(root.path, "checkout", "-q", "--detach")


def version_1_0(root: Root, git: Callable[..., str]) -> None:
    commit(git, root.path, "app/pyproject.toml", PYPROJECT_TOML.replace("0.1.0", "1.0"))


def no_tag(root: Root, git: Callable[..., str]) -> None:
    git(root.path, "tag", "-d", "v0.1.0")


def lightweight_tag(root: Root, git: Callable[..., str]) -> None:
    git(root.path, "tag", "-f", "v0.1.0")


def tag_of_an_earlier_commit(root: Root, git: Callable[..., str]) -> None:
    git(root.path, "commit", "-q", "--allow-empty", "-m", "later")


def tag_of_another_day(root: Root, git: Callable[..., str]) -> None:
    tag(git, root.path, "2026-12-22T00:30:00+00:00")


def tag_below_the_name(root: Root, git: Callable[..., str]) -> None:
    """A tag v0.1.0/x, whose ref "git for-each-ref refs/tags/v0.1.0" also lists, in place of
    v0.1.0."""
    git(root.path, "tag", "-d", "v0.1.0")
    environment = {"GIT_COMMITTER_DATE": TAGGED}
    git(root.path, "tag", "-a", "v0.1.0/x", "-m", "fsbpyr-ansible 0.1.0", environment=environment)


NO_TAG = 'HEAD has no annotated tag v0.1.0: git tag -a v0.1.0 -m "fsbpyr-ansible 0.1.0"'
REFUSALS = {
    "no .git": (no_git, "this directory is not the root of a git work tree"),
    "an untracked file": (untracked_file, "the work tree is not clean; git status shows:\n?? x"),
    "status.showUntrackedFiles=no": (
        untracked_file_not_shown,
        "the work tree is not clean; git status shows:\n?? x",
    ),
    "a changed file": (
        changed_file,
        "the work tree is not clean; git status shows:\n M CHANGELOG.md",
    ),
    "another branch": (another_branch, "a release is made from main, not from next"),
    "a detached HEAD": (detached_head, "a release is made from main, not from a detached HEAD"),
    "version 1.0": (version_1_0, 'app/pyproject.toml: the version "1.0" is not X.Y.Z'),
    "no tag": (no_tag, NO_TAG),
    "a lightweight tag": (lightweight_tag, NO_TAG),
    "a tag of an earlier commit": (tag_of_an_earlier_commit, NO_TAG),
    "a tag below the name": (tag_below_the_name, NO_TAG),
    "a tag of another day": (
        tag_of_another_day,
        "CHANGELOG.md dates 0.1.0 2026-12-21, and the tag v0.1.0 is of 2026-12-22",
    ),
}


@pytest.mark.parametrize(("change", "message"), REFUSALS.values(), ids=REFUSALS.keys())
def test_a_tree_that_is_not_the_tagged_release_is_refused_before_make(
    root: Root, git: Callable[..., str], change: Callable[..., None], message: str
) -> None:
    change(root, git)
    done = run(root)
    assert (done.status, done.stdout, done.stderr) == (1, "", f"release.py: {message}\n")
    assert GATES not in done.commands
    assert (root.path / COLLECTIONS).exists()


@pytest.mark.parametrize(
    ("text", "message"), REFUSED_CHANGELOGS.values(), ids=REFUSED_CHANGELOGS.keys()
)
def test_a_tagged_changelog_without_the_section_is_refused_before_make(
    root: Root, git: Callable[..., str], text: str, message: str
) -> None:
    commit(git, root.path, "CHANGELOG.md", text)
    done = run(root)
    assert (done.status, done.stdout, done.stderr) == (1, "", f"release.py: {message}\n")
    assert done.commands == READS


@pytest.mark.parametrize(
    ("variables", "report_of", "message"),
    [
        (
            {"STUB_FAIL": "gates"},
            report,
            "release.py: make check containers failed with exit status 2\n",
        ),
        ({}, lambda commit: report(commit, "yes"), MISREPORTED),
        ({}, lambda commit: report("0" * 40), MISREPORTED),
    ],
    ids=["the gates fail", "a report of a modified tree", "a report of another commit"],
)
def test_a_release_that_fails_after_the_checks_writes_nothing(
    root: Root,
    git: Callable[..., str],
    variables: dict[str, str],
    report_of: Callable[[str], str],
    message: str,
) -> None:
    # a file of an earlier run must not outlive a failed one
    (root.path / "build/release").mkdir(parents=True)
    (root.path / LIST).write_text("an earlier list\n")
    root.report.write_text(report_of(head(git, root)), encoding="utf-8")
    done = run(root, **variables)
    assert done.status == 1
    assert done.stderr.endswith(message.format(commit=head(git, root)))
    assert done.stdout == ""
    assert done.commands == [*READS, GATES]
    assert written(root) == []


def test_sigint_while_the_gates_run_ends_the_run_with_status_130_and_writes_nothing(
    root: Root,
) -> None:
    sleeping = root.scratch / "sleeping"
    variables = {"STUB_HANG": "gates", "STUB_SLEEPING": str(sleeping)}
    process = subprocess.Popen(
        [sys.executable, str(root.path / "release.py")],
        cwd=root.scratch,
        env=environment(root, variables),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 30
    while not sleeping.exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    process.send_signal(signal.SIGINT)
    # within less than the 30 s of the stand-in's sleep, which holds the pipes until it is killed
    stdout, stderr = process.communicate(timeout=20)
    assert (process.returncode, stdout, stderr) == (130, "", "")
    assert logged(root) == [*READS, GATES]
    assert written(root) == []
