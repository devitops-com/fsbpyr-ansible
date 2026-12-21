"""collection.py as the maintainer runs it: a process in a root of its own, with copies of
collection.py and collection_text.py, fixture versions of the five files that it edits, and the
stand-ins of tests/stubs/ for make, uv and ansible-galaxy, which log their arguments and do what
the test asks of them. Each test checks the exit status, the output, the five files and the log."""

import hashlib
import json
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parent.parent
STUBS = REPOSITORY / "tests/stubs"
FILES = (
    "collections.yml",
    "collections.sha256",
    "app/pyproject.toml",
    "app/uv.lock",
    "CHANGELOG.md",
)
FILTERING = "community.library_inventory_filtering_v1"

# The commands that the tool runs, as the stand-ins log them, with its temporary directory as WORK
VENV = "make --no-print-directory build/galaxy/venv/bin/ansible-galaxy"
RESOLVE = "ansible-galaxy collection install --no-cache -r WORK/requirements.yml -p WORK/fetched"
LOCK = "uv lock --project WORK/app"
SMOKE = "make smoke"


def probe(name: str) -> str:
    """The command that asks Galaxy for the newest release of NAME."""
    return f"ansible-galaxy collection install --no-cache --no-deps {name} -p WORK/newest"


QUESTION = 'Apply these changes and run "make smoke"? [y/N] '
CLOSING = (
    'app/uv.lock and CHANGELOG.md are not shown: they follow from "uv lock", which runs only'
    ' after the answer "y".\n'
)
DRY_RUN = "Dry run: nothing was changed.\n"
DONE = "Done: review the changes with git diff; nothing is committed.\n"
LEFT = (
    "the changes are left in place. To undo them:\n"
    "  git checkout -- collections.yml collections.sha256 app/pyproject.toml app/uv.lock"
    " CHANGELOG.md\n"
)


@dataclass(frozen=True)
class Served:
    """A collection as Galaxy serves it: its version, the collections it requires, the text of
    its requirements.txt and of its meta/ee-requirements.txt, None for a file it lacks, and the
    files that its FILES.json lists."""

    version: str
    dependencies: tuple[str, ...] = ()
    requirements: str | None = None
    ee_requirements: str | None = None
    files: tuple[str, ...] = ()


def write_tree(directory: Path, collections: Mapping[str, Served]) -> Path:
    """DIRECTORY with COLLECTIONS as NAMESPACE/NAME, as ansible-galaxy writes them."""
    directory.mkdir(parents=True, exist_ok=True)
    for name, served in collections.items():
        namespace, _, short_name = name.partition(".")
        collection = directory / namespace / short_name
        (collection / "meta").mkdir(parents=True)
        info = {
            "namespace": namespace,
            "name": short_name,
            "version": served.version,
            "dependencies": {needed: ">=1.0.0" for needed in served.dependencies},
        }
        (collection / "MANIFEST.json").write_text(json.dumps({"collection_info": info}))
        listed = [{"name": file, "ftype": "file"} for file in served.files]
        (collection / "FILES.json").write_text(json.dumps({"files": listed, "format": 1}))
        if served.requirements is not None:
            (collection / "requirements.txt").write_text(served.requirements)
        if served.ee_requirements is not None:
            (collection / "meta/ee-requirements.txt").write_text(served.ee_requirements)
    return directory


def record(collections: Mapping[str, Served]) -> str:
    """collections.sha256 for COLLECTIONS: the SHA-256 of the FILES.json and the MANIFEST.json
    that write_tree writes for each, a line of sha256sum per file, by path."""
    with tempfile.TemporaryDirectory() as directory:
        written = write_tree(Path(directory), collections)
        files = sorted(written.glob("*/*/*.json"))
        sums = {str(file.relative_to(written)): hashlib.sha256(file.read_bytes()) for file in files}
    return "".join(f"{sum_.hexdigest()}  {path}\n" for path, sum_ in sorted(sums.items()))


def lock_text(packages: Mapping[str, str]) -> str:
    """A uv.lock of PACKAGES, versions by name, as far as collection.py reads one."""
    blocks = (
        f'\n[[package]]\nname = "{name}"\nversion = "{version}"\n'
        for name, version in sorted(packages.items())
    )
    return 'version = 1\nrevision = 3\nrequires-python = ">=3.14"\n' + "".join(blocks)


@dataclass(frozen=True)
class Root:
    """The root of a test's runs, and beside it the stand-ins, their log, the -r file that the
    stand-in of ansible-galaxy keeps, and the directory that the runs get as TMPDIR."""

    path: Path
    scratch: Path

    @property
    def log(self) -> Path:
        return self.scratch / "log"

    @property
    def kept(self) -> Path:
        return self.scratch / "requirements.yml"

    @property
    def temporary(self) -> Path:
        return self.scratch / "tmp"

    def texts(self) -> dict[str, str]:
        """The five files that the tool edits, by path, as they are."""
        return {file: (self.path / file).read_text(encoding="utf-8", newline="") for file in FILES}


def install(stub: str, target: Path) -> None:
    """The stand-in STUB of tests/stubs/ as the executable TARGET."""
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(STUBS / stub, target)
    target.chmod(0o755)


@pytest.fixture
def root(
    tmp_path: Path,
    collections_yml: str,
    pyproject_toml: str,
    changelog_md: str,
    locked_packages: dict[str, str],
    listed: dict[str, Served],
) -> Root:
    """A root with the two scripts, the five files, app/.python-version and the stand-ins; its
    collections.sha256 records the six collections as Galaxy serves them."""
    made = Root(tmp_path / "root", tmp_path / "scratch")
    made.path.mkdir()
    for script in ("collection.py", "collection_text.py"):
        shutil.copy(REPOSITORY / script, made.path / script)
    texts = {
        "collections.yml": collections_yml,
        "collections.sha256": record(listed),
        "app/pyproject.toml": pyproject_toml,
        "app/uv.lock": lock_text(locked_packages),
        "CHANGELOG.md": changelog_md,
        "app/.python-version": "3.14\n",
    }
    for file, text in texts.items():
        (made.path / file).parent.mkdir(parents=True, exist_ok=True)
        (made.path / file).write_text(text, encoding="utf-8")
    install("ansible-galaxy", made.path / "build/galaxy/venv/bin/ansible-galaxy")
    install("make", made.scratch / "bin/make")
    install("uv", made.scratch / "bin/uv")
    made.temporary.mkdir()
    return made


@pytest.fixture
def listed(
    galaxy: dict[str, tuple[str, tuple[str, ...]]],
    utils_requirements: str,
    docker_ee_requirements: str,
) -> dict[str, Served]:
    """The six collections of collections.yml as Galaxy serves them."""
    served = {name: Served(version, needs) for name, (version, needs) in galaxy.items()}
    return served | {
        "ansible.posix": Served("2.2.2", requirements=""),
        "community.docker": Served("5.4.2", (FILTERING,), ee_requirements=docker_ee_requirements),
        "ansible.utils": Served("6.1.1", requirements=utils_requirements),
    }


def tree(root: Root, collections: Mapping[str, Served]) -> str:
    """A new directory beside the root with COLLECTIONS in it."""
    return str(write_tree(Path(tempfile.mkdtemp(prefix="tree-", dir=root.scratch)), collections))


def stubs(
    root: Root,
    *,
    newest: Mapping[str, Served] | None = None,
    fetched: Mapping[str, Served] | None = None,
    lock: Mapping[str, str] | None = None,
    **variables: str,
) -> dict[str, str]:
    """The settings of the stand-ins: the collections that Galaxy serves to the probe (NEWEST) and
    to the resolve (FETCHED), the packages of the lock that uv writes (none: the lock stays), and
    VARIABLES such as STUB_FAIL."""
    settings = {
        "STUB_NEWEST": tree(root, newest or {}),
        "STUB_FETCHED": tree(root, fetched or {}),
    }
    if lock is not None:
        path = Path(tempfile.mkdtemp(prefix="lock-", dir=root.scratch)) / "uv.lock"
        path.write_text(lock_text(lock), encoding="utf-8")
        settings["STUB_LOCK"] = str(path)
    return settings | variables


def environment(root: Root, settings: Mapping[str, str]) -> dict[str, str]:
    """The caller's environment with the stand-ins first on PATH and their SETTINGS."""
    path = f"{root.scratch / 'bin'}{os.pathsep}{os.environ['PATH']}"
    inherited = {name: value for name, value in os.environ.items() if not name.startswith("STUB_")}
    own = {"STUB_LOG": str(root.log), "STUB_KEPT": str(root.kept), "TMPDIR": str(root.temporary)}
    return inherited | {"PATH": path} | own | dict(settings)


@dataclass(frozen=True)
class Done:
    """A run of the tool: its exit status, its output and the commands that the stand-ins logged."""

    status: int
    stdout: str
    stderr: str
    commands: list[str]


def logged(root: Root) -> list[str]:
    """The commands of the log, with the tool's temporary directory written WORK."""
    if not root.log.exists():
        return []
    work = re.escape(str(root.temporary)) + r"/[^/\s]+"
    return [re.sub(work, "WORK", line) for line in root.log.read_text().splitlines()]


def run(
    root: Root,
    settings: Mapping[str, str],
    *arguments: str,
    answer: str | None = None,
    cwd: Path | None = None,
) -> Done:
    """Runs the tool of ROOT with ARGUMENTS, from ROOT or CWD, with ANSWER on stdin, else
    /dev/null. Its temporary directory must be gone when it ends."""
    root.log.unlink(missing_ok=True)
    done = subprocess.run(
        [sys.executable, str(root.path / "collection.py"), *arguments],
        cwd=cwd or root.path,
        env=environment(root, settings),
        input=answer,
        stdin=subprocess.DEVNULL if answer is None else None,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert list(root.temporary.iterdir()) == [], "the temporary directory was left behind"
    return Done(done.returncode, done.stdout, done.stderr, logged(root))


# The add of x.y, which requires the listed ansible.utils and the unlisted z.w
X_Y = Served("1.0.0", ("ansible.utils", "z.w"), requirements="foo>=1\n")
Z_W = Served("2.0.0", requirements="bar\n")
NEW_PACKAGES = {"bar": "2.0", "foo": "1.0"}
ADDED_ENTRIES = (
    "  - name: x.y\n    version: 1.0.0\n"
    "  # required by x.y; listed so that its version is pinned\n"
    "  - name: z.w\n    version: 2.0.0\n"
)
ADDED_LIBRARIES = '    "bar",  # z.w\n    "foo>=1",  # x.y\n'
ADDED_CHANGELOG = (
    "- The collection x.y 1.0.0, packed into the executable, with the Python\n"
    "  library foo from its `requirements.txt`.\n"
    "- The collection z.w 2.0.0, which x.y requires, with the Python library bar\n"
    "  from its `requirements.txt`.\n"
)


def adding(
    root: Root,
    listed: Mapping[str, Served],
    locked: Mapping[str, str],
    **variables: str,
) -> dict[str, str]:
    """The settings of the stand-ins for the add of x.y."""
    return stubs(
        root,
        newest={"x.y": X_Y},
        fetched={**listed, "x.y": X_Y, "z.w": Z_W},
        lock={**locked, **NEW_PACKAGES},
        **variables,
    )


def added(
    before: Mapping[str, str], listed: Mapping[str, Served], locked: Mapping[str, str]
) -> dict[str, str]:
    """The five files after the add of x.y."""
    pyproject = before["app/pyproject.toml"]
    return {
        "collections.yml": before["collections.yml"] + ADDED_ENTRIES,
        "collections.sha256": record({**listed, "x.y": X_Y, "z.w": Z_W}),
        "app/pyproject.toml": pyproject.replace(
            '    "jsonschema",', ADDED_LIBRARIES + '    "jsonschema",'
        ),
        "app/uv.lock": lock_text({**locked, **NEW_PACKAGES}),
        "CHANGELOG.md": before["CHANGELOG.md"] + ADDED_CHANGELOG,
    }


@pytest.mark.parametrize(
    ("arguments", "probed"),
    [((), [probe("x.y")]), (("--version", "1.0.0"), [])],
    ids=["newest", "version given"],
)
def test_add_answered_y_writes_the_five_files_after_the_five_commands(
    root: Root,
    listed: dict[str, Served],
    locked_packages: dict[str, str],
    arguments: tuple[str, ...],
    probed: list[str],
) -> None:
    before = root.texts()
    done = run(root, adding(root, listed, locked_packages), "add", "x.y", *arguments, answer="y\n")
    assert done.status == 0, done.stderr
    assert done.stderr == ""
    assert root.texts() == added(before, listed, locked_packages)
    assert done.commands == [VENV, *probed, RESOLVE, LOCK, SMOKE]
    assert (
        root.kept.read_text() == before["collections.yml"] + "  - name: x.y\n    version: 1.0.0\n"
    )
    assert done.stdout.endswith(DONE)


@pytest.mark.parametrize("answer", ["yes\n", "Y\n", " y \n"])
def test_yes_is_also_an_answer_y(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str], answer: str
) -> None:
    before = root.texts()
    done = run(root, adding(root, listed, locked_packages), "add", "x.y", answer=answer)
    assert done.status == 0, done.stderr
    assert root.texts() == added(before, listed, locked_packages)


def test_the_plan_comes_before_the_question_and_the_lock_after_it(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    done = run(root, adding(root, listed, locked_packages), "add", "x.y", answer="y\n")
    out = done.stdout
    positions = [
        out.index("The changes:\n--- collections.yml\n+++ collections.yml\n"),
        out.index("+  # required by x.y; listed so that its version is pinned\n"),
        out.index("--- collections.sha256\n+++ collections.sha256\n"),
        out.index("  x/y/MANIFEST.json\n+"),
        out.index("--- app/pyproject.toml\n+++ app/pyproject.toml\n"),
        out.index('+    "foo>=1",  # x.y\n'),
        out.index(CLOSING),
        # a newline ends the line of the question, which a terminal would end by echoing the answer
        out.index(QUESTION + "\napp/uv.lock\n  add     bar 2.0\n  add     foo 1.0\n"),
        out.index("--- CHANGELOG.md\n+++ CHANGELOG.md\n"),
        out.index("+- The collection z.w 2.0.0, which x.y requires"),
        out.index(DONE),
    ]
    assert positions == sorted(positions)


REMOVE_DOCKER_YML = """\
The changes:
--- collections.yml
+++ collections.yml
@@ -6,9 +6,7 @@
   - name: community.crypto
     version: 3.7.0
-  - name: community.docker
-    version: 5.4.2
   - name: community.general
     version: 14.1.0
-  # required by community.docker and community.general; listed so that its version is pinned
+  # required by community.general; listed so that its version is pinned
   - name: community.library_inventory_filtering_v1
     version: 1.1.5
"""
REMOVE_DOCKER_NOTE = """\
Not touched: "dependencies" of app/pyproject.toml (ansible-core, requests); remove by hand what\
 only community.docker needed.
"""


def remove_docker_sums(listed: Mapping[str, Served]) -> str:
    """The diff of collections.sha256 in the plan of the removal of community.docker: its two
    lines, the 7th and the 8th of the record, with two lines of context on each side."""
    lines = record(listed).splitlines(keepends=True)
    assert all("  community/docker/" in line for line in lines[6:8])
    hunk = [f" {line}" for line in lines[4:6]] + [f"-{line}" for line in lines[6:8]]
    hunk += [f" {line}" for line in lines[8:10]]
    return "--- collections.sha256\n+++ collections.sha256\n@@ -5,6 +5,4 @@\n" + "".join(hunk)


def test_a_dry_run_of_remove_prints_the_plan_and_changes_nothing(
    root: Root, listed: dict[str, Served]
) -> None:
    before = root.texts()
    done = run(root, stubs(root, fetched=listed), "remove", "community.docker", "--dry-run")
    assert (done.status, done.stderr) == (0, "")
    plan = REMOVE_DOCKER_YML + remove_docker_sums(listed) + REMOVE_DOCKER_NOTE
    assert done.stdout == plan + CLOSING + DRY_RUN
    assert done.commands == [VENV, RESOLVE]
    assert root.texts() == before


# ansible.utils 6.2.0, whose requirements.txt drops textfsm and adds pyparsing
UTILS_6_2 = Served("6.2.0", requirements="jsonschema\nttp\nxmltodict\nnetaddr>=0.10.1\npyparsing\n")
UPDATED_CHANGELOG = (
    "\n### Changed\n\n"
    "- The collection ansible.utils 6.2.0, updated from 6.1.1, with the Python\n"
    "  library pyparsing from its `requirements.txt`.\n"
    "\n### Removed\n\n"
    "- The Python library textfsm, which no packed collection requires any more.\n"
)


@pytest.mark.parametrize("operation", ["add", "update", "remove"])
def test_a_dry_run_needs_galaxy_only_and_shows_no_lock(
    root: Root, listed: dict[str, Served], operation: str
) -> None:
    scenarios = {
        "add": (("add", "x.y"), {"x.y": X_Y}, {**listed, "x.y": X_Y, "z.w": Z_W}),
        "update": (
            ("update", "ansible.utils"),
            {"ansible.utils": UTILS_6_2},
            {**listed, "ansible.utils": UTILS_6_2},
        ),
        "remove": (("remove", "community.docker"), {}, listed),
    }
    arguments, newest, fetched = scenarios[operation]
    before = root.texts()
    done = run(root, stubs(root, newest=newest, fetched=fetched), *arguments, "--dry-run")
    assert (done.status, done.stderr) == (0, "")
    assert done.stdout.startswith("The changes:\n--- collections.yml\n")
    assert "\n--- collections.sha256\n+++ collections.sha256\n" in done.stdout
    assert done.stdout.endswith(CLOSING + DRY_RUN)
    assert QUESTION not in done.stdout
    assert "app/uv.lock\n" not in done.stdout
    assert "--- CHANGELOG.md" not in done.stdout
    probed = [probe(arguments[1])] if newest else []
    assert done.commands == [VENV, *probed, RESOLVE]
    assert root.texts() == before


@pytest.mark.parametrize(
    "answer", ["n\n", "\n", "yess\n", ""], ids=["no", "empty line", "other", "end of input"]
)
def test_any_other_answer_changes_nothing(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str], answer: str
) -> None:
    before = root.texts()
    done = run(root, adding(root, listed, locked_packages), "add", "x.y", answer=answer)
    assert (done.status, done.stderr) == (1, "collection.py: nothing was changed\n")
    assert done.stdout.endswith(CLOSING + QUESTION + "\n")
    assert done.commands == [VENV, probe("x.y"), RESOLVE]
    assert root.texts() == before


def test_update_regenerates_the_extra_and_records_the_libraries(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    before = root.texts()
    lock = {name: v for name, v in locked_packages.items() if name != "textfsm"} | {
        "pyparsing": "3.3"
    }
    settings = stubs(
        root,
        newest={"ansible.utils": UTILS_6_2},
        fetched={**listed, "ansible.utils": UTILS_6_2},
        lock=lock,
    )
    done = run(root, settings, "update", "ansible.utils", answer="y\n")
    assert done.status == 0, done.stderr
    pinned = before["collections.yml"].replace("    version: 6.1.1\n", "    version: 6.2.0\n")
    assert root.texts() == {
        "collections.yml": pinned,
        "collections.sha256": record({**listed, "ansible.utils": UTILS_6_2}),
        "app/pyproject.toml": before["app/pyproject.toml"].replace(
            '    "textfsm",  # ansible.utils\n', '    "pyparsing",  # ansible.utils\n'
        ),
        "app/uv.lock": lock_text(lock),
        "CHANGELOG.md": before["CHANGELOG.md"] + UPDATED_CHANGELOG,
    }
    assert done.commands == [VENV, probe("ansible.utils"), RESOLVE, LOCK, SMOKE]
    assert root.kept.read_text() == pinned
    assert "app/uv.lock\n  add     pyparsing 3.3\n  remove  textfsm 2.1.2\n" in done.stdout


def test_an_update_that_finds_the_pinned_release_newest_ends_at_once(
    root: Root, listed: dict[str, Served]
) -> None:
    before = root.texts()
    done = run(
        root,
        stubs(root, newest={"ansible.utils": listed["ansible.utils"]}),
        "update",
        "ansible.utils",
    )
    assert (done.status, done.stderr) == (0, "")
    assert done.stdout == "Nothing to change: ansible.utils 6.1.1 is the newest release.\n"
    assert done.commands == [VENV, probe("ansible.utils")]
    assert root.texts() == before


def test_an_update_to_the_pinned_version_runs_no_tool(root: Root) -> None:
    before = root.texts()
    done = run(root, {}, "update", "ansible.utils", "--version", "6.1.1")
    assert (done.status, done.stderr) == (0, "")
    assert done.stdout == "Nothing to change: collections.yml pins ansible.utils 6.1.1.\n"
    assert done.commands == []
    assert root.texts() == before


def test_remove_takes_its_orphan_and_its_libraries_and_undoes_an_add(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    start = root.texts()
    assert run(root, adding(root, listed, locked_packages), "add", "x.y", answer="y\n").status == 0
    after_add = root.texts()
    fetched = {**listed, "x.y": X_Y, "z.w": Z_W}
    settings = stubs(root, fetched=fetched, lock=locked_packages)
    done = run(root, settings, "remove", "x.y", answer="y\n")
    assert done.status == 0, done.stderr
    assert done.commands == [VENV, RESOLVE, LOCK, SMOKE]
    assert root.kept.read_text() == after_add["collections.yml"]
    end = root.texts()
    assert {file: end[file] for file in FILES[:4]} == {file: start[file] for file in FILES[:4]}
    assert end["CHANGELOG.md"] == after_add["CHANGELOG.md"] + (
        "\n### Removed\n\n"
        "- The collection x.y 1.0.0, no longer packed into the executable.\n"
        "- The collection z.w 2.0.0, no longer packed into the executable.\n"
        "- The Python libraries bar and foo, which no packed collection requires any\n"
        "  more.\n"
    )
    assert "app/uv.lock\n  remove  bar 2.0\n  remove  foo 1.0\n" in done.stdout


def test_remove_of_a_required_collection_is_refused(root: Root, listed: dict[str, Served]) -> None:
    before = root.texts()
    done = run(root, stubs(root, fetched=listed), "remove", FILTERING, answer="y\n")
    assert done.status == 1
    message = f"{FILTERING} is required by community.docker and community.general"
    assert done.stderr == f"collection.py: {message}\n"
    assert done.commands == [VENV, RESOLVE]
    assert root.texts() == before


def test_a_removal_that_takes_an_fs_package_out_of_the_lock_is_refused_after_the_lock(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    before = root.texts()
    leaving = {"attrs", "jsonschema", "jsonschema-specifications", "netaddr", "referencing"}
    leaving |= {"rpds-py", "textfsm", "ttp", "xmltodict"}
    lock = {name: v for name, v in locked_packages.items() if name not in leaving}
    done = run(
        root, stubs(root, fetched=listed, lock=lock), "remove", "ansible.utils", answer="y\n"
    )
    assert done.status == 1
    assert done.stderr == (
        "collection.py: app/pyproject.toml: fs-packages names ttp, which these changes take out"
        " of app/uv.lock; take it out of fs-packages, then run again\n"
    )
    assert done.stdout.endswith(QUESTION + "\n")
    assert done.commands == [VENV, RESOLVE, LOCK]
    assert root.texts() == before


@pytest.mark.parametrize(
    ("file", "old", "new", "arguments", "message"),
    [
        (
            "collections.yml",
            "  - name: ansible.posix\n    version: 2.2.2\n",
            "  - {name: ansible.posix, version: 2.2.2}\n",
            ("add", "x.y"),
            "collections.yml, line 4: '  - {name: ansible.posix, version: 2.2.2}' is not in the"
            " form this tool edits: ",
        ),
        (
            None,
            "",
            "",
            ("add", "ansible.posix"),
            'collections.yml already lists ansible.posix; use "update" to change its version\n',
        ),
        (None, "", "", ("update", "x.y"), "collections.yml does not list x.y\n"),
        (None, "", "", ("remove", "x.y"), "collections.yml does not list x.y\n"),
        (
            "app/pyproject.toml",
            'extras = ["collections"]\n',
            "",
            ("add", "x.y"),
            'app/pyproject.toml has no extra "collections" in the form this tool writes, named by'
            " extras under [tool.fsbpyr]\n",
        ),
        (
            "CHANGELOG.md",
            "## [Unreleased]\n",
            "## [0.1.0]\n",
            ("add", "x.y"),
            'CHANGELOG.md has no "## [Unreleased]"\n',
        ),
        ("app/uv.lock", "version = 1\n", "version = \n", ("add", "x.y"), "app/uv.lock: "),
        (
            "collections.yml",
            "# The collections",
            "\udcff The collections",
            ("add", "x.y"),
            "collections.yml: 'utf-8' codec can't decode byte 0xff",
        ),
        (
            "collections.sha256",
            "  community/library_inventory_filtering_v1/MANIFEST.json\n",
            "  community/library_inventory_filtering_v1/MANIFEST.json\n# a comment\n",
            ("add", "x.y"),
            "collections.sha256: '# a comment' is no line of sha256sum for a FILES.json or a"
            " MANIFEST.json\n",
        ),
        (
            "collections.sha256",
            "  ansible/posix/",
            "  ansible/posiz/",
            ("update", "ansible.utils"),
            "collections.sha256 does not record the collections of collections.yml: lines"
            " missing for ansible.posix; lines for ansible.posiz, which collections.yml does not"
            " list\n",
        ),
    ],
    ids=[
        "collections.yml in another form",
        "add of a listed one",
        "update of an unlisted one",
        "remove of an unlisted one",
        "no extra",
        "no Unreleased",
        "a lock that is no TOML",
        "not UTF-8",
        "collections.sha256 in another form",
        "collections.sha256 of other collections",
    ],
)
def test_a_file_that_the_tool_cannot_edit_stops_it_before_any_tool(
    root: Root,
    file: str | None,
    old: str,
    new: str,
    arguments: tuple[str, ...],
    message: str,
) -> None:
    if file is not None:
        path = root.path / file
        text = path.read_text(encoding="utf-8")
        assert old in text
        path.write_bytes(text.replace(old, new).encode("utf-8", "surrogateescape"))
    before = {path: (root.path / path).read_bytes() for path in FILES}
    done = run(root, {}, *arguments)
    assert done.status == 1
    assert done.stderr.startswith(f"collection.py: {message}")
    assert done.stderr.count("\n") == 1
    assert done.commands == []
    assert {path: (root.path / path).read_bytes() for path in FILES} == before


def test_a_missing_file_is_one_line(root: Root) -> None:
    (root.path / "CHANGELOG.md").unlink()
    done = run(root, {}, "add", "x.y")
    assert done.status == 1
    assert done.stderr == "collection.py: [Errno 2] No such file or directory: 'CHANGELOG.md'\n"
    assert done.commands == []


@pytest.mark.parametrize(
    "arguments",
    [
        (),
        ("add",),
        ("move", "a.b"),
        ("add", "Ansible.Utils"),
        ("add", "a.b", "--version", "1.2"),
        ("remove", "a.b", "--version", "1.0.0"),
        ("add", "a.b", "--yes"),
    ],
    ids=["nothing", "no name", "no operation", "name", "version", "version of remove", "option"],
)
def test_a_wrong_command_line_is_a_usage_error(root: Root, arguments: tuple[str, ...]) -> None:
    done = run(root, {}, *arguments)
    assert done.status == 2
    assert "usage: collection.py" in done.stderr
    assert done.commands == []


@pytest.mark.parametrize(
    ("fail", "answer", "commands", "message"),
    [
        ("venv", None, [VENV], "make failed with exit status 2"),
        ("probe", None, [VENV, probe("x.y")], "ansible-galaxy failed with exit status 1"),
        (
            "resolve",
            None,
            [VENV, probe("x.y"), RESOLVE],
            "ansible-galaxy failed with exit status 1",
        ),
        ("lock", "y\n", [VENV, probe("x.y"), RESOLVE, LOCK], "uv failed with exit status 1"),
    ],
)
def test_a_tool_that_fails_before_the_writes_leaves_the_files_as_they_were(
    root: Root,
    listed: dict[str, Served],
    locked_packages: dict[str, str],
    fail: str,
    answer: str | None,
    commands: list[str],
    message: str,
) -> None:
    before = root.texts()
    settings = adding(root, listed, locked_packages, STUB_FAIL=fail)
    done = run(root, settings, "add", "x.y", answer=answer)
    assert done.status == 1
    assert done.stderr.endswith(f"\ncollection.py: {message}\n")
    assert "Traceback" not in done.stderr
    assert done.commands == commands
    assert root.texts() == before


def test_other_content_for_a_pin_that_the_run_keeps_stops_it_before_the_plan(
    root: Root, listed: dict[str, Served]
) -> None:
    before = root.texts()
    posix = Served("2.2.2", requirements="", files=("plugins/modules/other.py",))
    fetched = {**listed, "ansible.posix": posix, "x.y": X_Y, "z.w": Z_W}
    done = run(root, stubs(root, newest={"x.y": X_Y}, fetched=fetched), "add", "x.y")
    assert (done.status, done.stdout) == (1, "")
    assert done.stderr == (
        "collection.py: Ansible Galaxy served other content for ansible.posix 2.2.2 than"
        " collections.sha256 records; nothing was changed\n"
    )
    assert done.commands == [VENV, probe("x.y"), RESOLVE]
    assert root.texts() == before


def test_a_failed_smoke_test_leaves_the_changes_and_says_how_to_undo_them(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    before = root.texts()
    settings = adding(root, listed, locked_packages, STUB_FAIL="smoke")
    done = run(root, settings, "add", "x.y", answer="y\n")
    assert done.status == 1
    assert done.stderr.endswith(f"\ncollection.py: make smoke failed with exit status 2; {LEFT}")
    assert DONE not in done.stdout
    assert done.commands == [VENV, probe("x.y"), RESOLVE, LOCK, SMOKE]
    assert root.texts() == added(before, listed, locked_packages)


def signalled(
    root: Root, settings: Mapping[str, str], signum: int, answer: str | None = None
) -> tuple[int, str]:
    """Runs the add of x.y with ANSWER on stdin, else /dev/null, and sends it SIGNUM once a
    stand-in sleeps. Returns its exit status and its stderr; its temporary directory must go."""
    sleeping = root.scratch / "sleeping"
    process = subprocess.Popen(
        [sys.executable, str(root.path / "collection.py"), "add", "x.y"],
        cwd=root.path,
        env=environment(root, {**settings, "STUB_SLEEPING": str(sleeping)}),
        stdin=subprocess.DEVNULL if answer is None else subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    if process.stdin is not None:
        process.stdin.write(answer or "")
        process.stdin.close()
    deadline = time.monotonic() + 30
    while not sleeping.exists() and process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    process.send_signal(signum)
    _, stderr = process.communicate(timeout=30)
    assert list(root.temporary.iterdir()) == []
    return process.returncode, stderr


@pytest.mark.parametrize(
    ("signum", "status"),
    [(signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)],
    ids=["SIGTERM", "SIGINT", "SIGHUP"],
)
def test_a_signal_while_a_tool_runs_ends_the_run_and_leaves_the_files(
    root: Root,
    listed: dict[str, Served],
    locked_packages: dict[str, str],
    signum: int,
    status: int,
) -> None:
    before = root.texts()
    settings = adding(root, listed, locked_packages, STUB_SLEEP="30")
    assert signalled(root, settings, signum) == (status, "")
    assert root.texts() == before


@pytest.mark.parametrize(
    ("step", "signum", "status"),
    [
        ("smoke", signal.SIGTERM, 143),
        ("smoke", signal.SIGINT, 130),
        ("smoke", signal.SIGHUP, 129),
    ],
    ids=["SIGTERM", "SIGINT", "SIGHUP"],
)
def test_a_signal_after_the_writes_leaves_the_changes_and_says_how_to_undo_them(
    root: Root,
    listed: dict[str, Served],
    locked_packages: dict[str, str],
    step: str,
    signum: int,
    status: int,
) -> None:
    before = root.texts()
    settings = adding(root, listed, locked_packages, STUB_HANG=step)
    message = f"collection.py: interrupted; {LEFT}"
    assert signalled(root, settings, signum, "y\n") == (status, message)
    assert root.texts() == added(before, listed, locked_packages)


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write a read-only file")
def test_a_write_that_fails_puts_back_the_files_written_before_it(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    (root.path / "CHANGELOG.md").chmod(0o444)
    before = root.texts()
    done = run(root, adding(root, listed, locked_packages), "add", "x.y", answer="y\n")
    assert done.status == 1
    assert done.stderr == (
        "collection.py: [Errno 13] Permission denied: 'CHANGELOG.md'; collections.yml,"
        " collections.sha256, app/pyproject.toml, app/uv.lock and CHANGELOG.md are as they"
        " were\n"
    )
    assert done.commands == [VENV, probe("x.y"), RESOLVE, LOCK]
    assert root.texts() == before


def read_until(process: subprocess.Popen[bytes], text: str) -> str:
    """The output of PROCESS as it comes, up to TEXT, its end, or 30 seconds."""
    assert process.stdout is not None
    out = b""
    deadline = time.monotonic() + 30
    while not out.endswith(text.encode()) and time.monotonic() < deadline:
        if select.select([process.stdout], [], [], 0.1)[0]:
            chunk = os.read(process.stdout.fileno(), 4096)
            if not chunk:
                break
            out += chunk
    return out.decode()


def test_a_file_that_another_run_wrote_while_the_tool_asked_is_not_overwritten(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str]
) -> None:
    process = subprocess.Popen(
        [sys.executable, str(root.path / "collection.py"), "add", "x.y"],
        cwd=root.path,
        env=environment(root, adding(root, listed, locked_packages)),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert read_until(process, QUESTION).endswith(CLOSING + QUESTION)
    # what another run that ended in the meantime wrote
    for file, line in (
        ("collections.yml", "  - name: o.p\n    version: 1.0.0\n"),
        ("CHANGELOG.md", "- The collection o.p 1.0.0, packed into the executable.\n"),
    ):
        with (root.path / file).open("a", encoding="utf-8") as opened:
            opened.write(line)
    before = root.texts()
    _, stderr = process.communicate(b"y\n", timeout=60)
    assert process.returncode == 1
    assert stderr.decode() == (
        "collection.py: collections.yml and CHANGELOG.md changed after this run read them;"
        " nothing was written, run again\n"
    )
    assert logged(root) == [VENV, probe("x.y"), RESOLVE, LOCK]
    assert root.texts() == before
    assert list(root.temporary.iterdir()) == []


def test_the_plan_names_what_is_not_added_and_what_is_not_read(
    root: Root, listed: dict[str, Served]
) -> None:
    x_y = Served(
        "1.0.0",
        requirements="foo>=1\nbaz @ https://example.com/baz.whl\n-r more.txt\nansible-core>=2\n",
        ee_requirements="requests>=2\ndocker\n-r other.txt\nparamiko; python_version >= '3'\n"
        "PyYAML\nDocker\n",
    )
    settings = stubs(root, newest={"x.y": x_y}, fetched={**listed, "x.y": x_y})
    done = run(root, settings, "add", "x.y", "--dry-run")
    assert (done.status, done.stderr) == (0, "")
    assert (
        "Not added, from the requirements.txt of x.y 1.0.0:\n"
        "  'baz @ https://example.com/baz.whl' (a URL)\n"
        "  '-r more.txt' (an option line)\n"
        "  'ansible-core>=2' (Ansible itself)\n"
        "Not read: meta/ee-requirements.txt of x.y 1.0.0 names docker and paramiko, which"
        " app/uv.lock does not have\n" + CLOSING
    ) in done.stdout
    # community.docker has such a file too, but this run neither adds nor updates it
    assert "community.docker 5.4.2" not in done.stdout


def test_the_tool_works_in_its_own_directory_wherever_it_is_started(
    root: Root, listed: dict[str, Served], locked_packages: dict[str, str], tmp_path: Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    before = root.texts()
    done = run(
        root, adding(root, listed, locked_packages), "add", "x.y", answer="y\n", cwd=elsewhere
    )
    assert done.status == 0, done.stderr
    assert root.texts() == added(before, listed, locked_packages)
    assert list(elsewhere.iterdir()) == []


def make_environment() -> dict[str, str]:
    """The caller's environment without the settings of a make that runs the tests."""
    return {
        name: value
        for name, value in os.environ.items()
        if name not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL", "NAME", "VERSION", "DRY_RUN"}
    }


@pytest.mark.parametrize(
    ("arguments", "command"),
    [
        (
            ("collection-add", "NAME=a.b", "VERSION=1.0.0", "DRY_RUN=1"),
            "add a.b --version 1.0.0 --dry-run",
        ),
        (("collection-update", "NAME=a.b"), "update a.b"),
        (("collection-remove", "NAME=a.b", "DRY_RUN=no"), "remove a.b --dry-run"),
        (("collection-remove", "NAME=a.b", "VERSION=1.0.0"), "remove a.b --version 1.0.0"),
    ],
    ids=["add", "update", "remove", "version of remove"],
)
def test_the_make_targets_start_the_tool_with_their_variables(
    arguments: tuple[str, ...], command: str
) -> None:
    done = subprocess.run(
        ["make", "-n", "--no-print-directory", *arguments],
        cwd=REPOSITORY,
        env=make_environment(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == f"./collection.py {command}\n"


def test_the_variables_of_the_make_targets_stay_out_of_the_tool_s_environment(
    tmp_path: Path,
) -> None:
    shutil.copy(REPOSITORY / "Makefile", tmp_path / "Makefile")
    (tmp_path / "app").mkdir()
    (tmp_path / "app/.python-version").write_text("3.14\n")
    stand_in = tmp_path / "collection.py"
    stand_in.write_text('#!/bin/sh\necho "$*"\nenv | grep -E "^(NAME|VERSION|DRY_RUN)=" || true\n')
    stand_in.chmod(0o755)
    done = subprocess.run(
        ["make", "--no-print-directory", "collection-update", "NAME=a.b", "VERSION=1.0.0"],
        cwd=tmp_path,
        env=make_environment() | {"DRY_RUN": "1"},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert (done.returncode, done.stderr) == (0, "")
    command = "update a.b --version 1.0.0 --dry-run"
    assert done.stdout == f"./collection.py {command}\n{command}\n"
