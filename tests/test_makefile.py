"""Rules of the Makefile, run with the real make on a copy of it in a root of its own, with the
stand-ins of tests/stubs/ first on PATH: the fetch of the collections, with the stand-in of
ansible-galaxy, and its comparison with collections.sha256; and the record of a build, with the
stand-ins of fsbpyr and uv, in a git repository, in a tree that "git archive" wrote and in a copy
without .git."""

import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

import collection_text

REPOSITORY = Path(__file__).resolve().parent.parent
STUBS = REPOSITORY / "tests/stubs"
# Found before the stand-ins come first on PATH, as one of them is a make
MAKE = shutil.which("make") or "make"
COLLECTIONS = "app/fsbpyr_ansible/ansible_collections"
FETCHED_SUMS = "build/galaxy/fetched.sha256"
RECORD = "app/fsbpyr_ansible/build-record.txt"
# The lines of the record that the stand-ins of fsbpyr and uv give
TOOLS = "fsbpyr 9.9.9-standin\nuv 9.9.9\n"
FETCH = "ansible-galaxy collection install --no-cache -r collections.yml -p build/galaxy/fetched"
MESSAGE = (
    'The fetched collections are not those that collections.sha256 records: "diff'
    ' collections.sha256 build/galaxy/fetched.sha256" shows the difference. Either Ansible Galaxy'
    " served other content for a pinned version, or collections.yml was changed without"
    ' collection.py. Nothing was put into the app; see "The content of the collections" in'
    " README.md."
)
# What Galaxy serves in the tests, versions by name
SERVED = {
    "ansible.posix": "2.2.2",
    "community.general": "14.1.0",
    "community.library_inventory_filtering_v1": "1.1.5",
}


def write_tree(directory: Path, collections: Mapping[str, str]) -> Path:
    """DIRECTORY with COLLECTIONS, versions by name, as NAMESPACE/NAME with a MANIFEST.json and a
    FILES.json each."""
    for name, version in collections.items():
        namespace, _, short_name = name.partition(".")
        collection = directory / namespace / short_name
        collection.mkdir(parents=True)
        info = {"namespace": namespace, "name": short_name, "version": version}
        (collection / "MANIFEST.json").write_text(json.dumps({"collection_info": info}))
        (collection / "FILES.json").write_text(json.dumps({"files": [{"name": name}]}))
    return directory


def sums(tree: Path) -> dict[str, str]:
    """The SHA-256 of the FILES.json and the MANIFEST.json of each collection of TREE, by path."""
    paths = [*tree.glob("*/*/FILES.json"), *tree.glob("*/*/MANIFEST.json")]
    return {str(p.relative_to(tree)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def record(tree: Path) -> str:
    """The text of collections.sha256 for TREE: a line of sha256sum per file, by path."""
    return "".join(f"{sum_}  {path}\n" for path, sum_ in sorted(sums(tree).items()))


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """A root with the Makefile, the repository's .gitignore, .gitattributes and
    archived-commit.txt, the app's package, the files that the fetch depends on and the stand-in
    of ansible-galaxy as the venv's, written last, so that make finds the venv up to date."""
    made = tmp_path / "root"
    texts = {
        "app/fsbpyr_ansible/__init__.py": "",
        "app/.python-version": "3.14\n",
        "app/uv.lock": "version = 1\n",
        "collections.yml": "collections:\n  - name: ansible.posix\n    version: 2.2.2\n",
    }
    for file, text in texts.items():
        (made / file).parent.mkdir(parents=True, exist_ok=True)
        (made / file).write_text(text)
    for file in ["Makefile", ".gitignore", ".gitattributes", "archived-commit.txt"]:
        shutil.copy(REPOSITORY / file, made / file)
    galaxy = made / "build/galaxy/venv/bin/ansible-galaxy"
    galaxy.parent.mkdir(parents=True)
    shutil.copy(STUBS / "ansible-galaxy", galaxy)
    return made


@pytest.fixture
def served(tmp_path: Path) -> Path:
    """The tree of collections that the stand-in of ansible-galaxy fetches: those of SERVED."""
    return write_tree(tmp_path / "served", SERVED)


def make(root: Path, *arguments: str, **variables: str) -> subprocess.CompletedProcess[str]:
    """The real make with ARGUMENTS in ROOT, with the stand-ins first on PATH and VARIABLES in its
    environment. It runs without the settings of a make that runs the tests, and git without the
    configuration of the user and of the system and without the caller's variables named GIT_*."""
    inherited = {
        name: value
        for name, value in os.environ.items()
        if name not in {"MAKEFLAGS", "MFLAGS", "MAKELEVEL"}
        and not name.startswith(("STUB_", "GIT_"))
    }
    own = {
        "PATH": f"{STUBS}{os.pathsep}{os.environ['PATH']}",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "STUB_LOG": str(root.parent / "log"),
        "STUB_KEPT": str(root.parent / "requirements.yml"),
    }
    return subprocess.run(
        [MAKE, "--no-print-directory", *arguments],
        cwd=root,
        env=inherited | own | variables,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def fetch(root: Path, served: Path) -> subprocess.CompletedProcess[str]:
    """make of the fetched collections in ROOT, with SERVED as what Galaxy serves."""
    return make(root, COLLECTIONS, STUB_FETCHED=str(served))


def files(tree: Path) -> list[str]:
    """The files below TREE, by path."""
    return sorted(str(path.relative_to(tree)) for path in tree.rglob("*") if path.is_file())


def test_a_fetch_that_collections_sha256_records_is_put_into_the_app(
    root: Path, served: Path
) -> None:
    (root / "collections.sha256").write_text(record(served))
    done = fetch(root, served)
    assert (done.returncode, done.stderr) == (0, "")
    assert files(root / COLLECTIONS) == files(served)
    assert (root / FETCHED_SUMS).read_text() == record(served)
    assert (root.parent / "log").read_text() == f"{FETCH}\n"


def test_the_record_that_collection_py_writes_is_the_one_that_the_fetch_compares(
    root: Path, served: Path
) -> None:
    (root / "collections.sha256").write_text(collection_text.sums_text(sums(served)))
    done = fetch(root, served)
    assert (done.returncode, done.stderr) == (0, "")
    assert (root / FETCHED_SUMS).read_text() == (root / "collections.sha256").read_text()


def other_files_json(tree: Path) -> None:
    (tree / "ansible/posix/FILES.json").write_text('{"files": []}')


def other_manifest_json(tree: Path) -> None:
    (tree / "community/general/MANIFEST.json").write_text('{"collection_info": {}}')


def one_more(tree: Path) -> None:
    write_tree(tree, {"community.crypto": "3.7.0"})


def one_less(tree: Path) -> None:
    shutil.rmtree(tree / "community/library_inventory_filtering_v1")


@pytest.mark.parametrize(
    "change",
    [other_files_json, other_manifest_json, one_more, one_less],
    ids=["another FILES.json", "another MANIFEST.json", "a collection more", "one less"],
)
def test_a_fetch_that_collections_sha256_does_not_record_stops_the_build(
    root: Path, served: Path, change: Callable[[Path], None]
) -> None:
    recorded = record(served)
    (root / "collections.sha256").write_text(recorded)
    change(served)
    done = fetch(root, served)
    assert done.returncode == 2
    assert MESSAGE in done.stderr.splitlines()
    assert not (root / COLLECTIONS).exists()
    # what was fetched is kept, so that its diff with the record shows the change
    assert (root / FETCHED_SUMS).read_text() == record(served) != recorded


def changed_after_the_fetch(root: Path, file: str) -> None:
    """Moves the times of the fetched collections of ROOT and of what make fetches them from a
    minute back, each after what it is made from, then gives FILE the present time, as an edit
    after the fetch would."""
    past = time.time_ns() - 60 * 10**9
    for source in ["app/.python-version", "app/uv.lock", "collections.yml", "collections.sha256"]:
        os.utime(root / source, ns=(past, past))
    for made in ["build/galaxy/venv/bin/ansible-galaxy", COLLECTIONS]:
        past += 10**9
        os.utime(root / made, ns=(past, past))
    os.utime(root / file)


@pytest.mark.parametrize("file", ["collections.yml", "collections.sha256"])
def test_a_change_of_the_list_or_of_its_record_fetches_again(
    root: Path, served: Path, file: str
) -> None:
    (root / "collections.sha256").write_text(record(served))
    assert fetch(root, served).returncode == 0
    # up to date: no second fetch
    assert fetch(root, served).returncode == 0
    assert (root.parent / "log").read_text() == f"{FETCH}\n"
    changed_after_the_fetch(root, file)
    done = fetch(root, served)
    assert (done.returncode, done.stderr) == (0, "")
    assert (root.parent / "log").read_text() == f"{FETCH}\n{FETCH}\n"


def unchanged(tree: Path) -> None:
    """Galaxy serves what it served before."""


@pytest.mark.parametrize(
    ("variables", "change"),
    [({"STUB_FAIL": "resolve"}, unchanged), ({}, other_files_json)],
    ids=["ansible-galaxy fails", "the check fails"],
)
def test_a_fetch_that_fails_takes_the_earlier_collections_out_of_the_app(
    root: Path, served: Path, variables: dict[str, str], change: Callable[[Path], None]
) -> None:
    (root / "collections.sha256").write_text(record(served))
    assert fetch(root, served).returncode == 0
    changed_after_the_fetch(root, "collections.yml")
    change(served)
    done = make(root, COLLECTIONS, STUB_FETCHED=str(served), **variables)
    assert done.returncode == 2
    assert not (root / COLLECTIONS).exists()


# The targets that name no file, and the record, which is written anew at every build
PHONY = [
    *["build", "smoke", "lint", "pytest", "reproducible", "check", "images", "containers"],
    *["scale", "audit", "release", "clean"],
    *["collection-add", "collection-update", "collection-remove", RECORD],
]


def test_the_targets_that_name_no_file_are_phony(root: Path) -> None:
    database = make(root, "--print-data-base", "--question", ".PHONY").stdout
    assert f".PHONY: {' '.join(PHONY)}" in database.splitlines()


def test_release_runs_release_py_on_the_python_of_the_venv(root: Path) -> None:
    done = make(root, "--dry-run", "release")
    assert (done.returncode, done.stdout, done.stderr) == (
        0,
        "build/galaxy/venv/bin/python release.py\n",
        "",
    )


def test_clean_removes_what_the_build_and_the_tests_write(root: Path) -> None:
    sources = [file for file in files(root) if not file.startswith("build/")]
    for file in ["dist/fsbpyr-ansible", f"{COLLECTIONS}/ansible/posix/FILES.json", RECORD]:
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).touch()
    (root / ".ruff_cache").mkdir()
    done = make(root, "clean")
    assert (done.returncode, done.stderr) == (0, "")
    assert files(root) == sources
    assert not (root / ".ruff_cache").exists()


@pytest.fixture
def repository(root: Path, git: Callable[..., str]) -> Path:
    """ROOT as a git repository on main, with one commit of its files but those that the
    .gitignore names."""
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "first")
    return root


def built_record(root: Path, *arguments: str, **variables: str) -> str:
    """The record that make with ARGUMENTS and VARIABLES writes in ROOT, which must succeed
    without a line on stderr."""
    done = make(root, *arguments, RECORD, **variables)
    assert (done.returncode, done.stderr) == (0, "")
    return (root / RECORD).read_text()


def test_the_record_of_a_clean_repository(repository: Path, git: Callable[..., str]) -> None:
    head = git(repository, "rev-parse", "HEAD").strip()
    assert built_record(repository) == f"commit {head}\nsource \nmodified no\n{TOOLS}"


def test_an_annotated_tag_names_the_source(repository: Path, git: Callable[..., str]) -> None:
    git(repository, "tag", "-a", "v0.1.0", "-m", "fsbpyr-ansible 0.1.0")
    assert "\nsource v0.1.0\n" in built_record(repository)
    git(repository, "commit", "-q", "--allow-empty", "-m", "second")
    later = git(repository, "describe").strip()
    assert later.startswith("v0.1.0-1-g")
    assert f"\nsource {later}\n" in built_record(repository)


def test_a_lightweight_tag_is_no_source(repository: Path, git: Callable[..., str]) -> None:
    git(repository, "tag", "v0.1.0")
    assert "\nsource \n" in built_record(repository)


def changed_file(root: Path) -> None:
    (root / "app/fsbpyr_ansible/__init__.py").write_text("# changed\n")


def untracked_file(root: Path) -> None:
    (root / "x").touch()


def ignored_files(root: Path) -> None:
    for file in ["dist/fsbpyr-ansible", "app/fsbpyr_ansible/__pycache__/x.pyc", f"{COLLECTIONS}/x"]:
        (root / file).parent.mkdir(parents=True, exist_ok=True)
        (root / file).touch()


def untracked_file_not_shown(root: Path) -> None:
    """An untracked file in a repository whose configuration has git status not show them."""
    with (root / ".git/config").open("a") as config:
        config.write("[status]\n\tshowUntrackedFiles = no\n")
    (root / "app/fsbpyr_ansible/x.py").touch()


@pytest.mark.parametrize(
    ("change", "modified"),
    [
        (changed_file, "yes"),
        (untracked_file, "yes"),
        (untracked_file_not_shown, "yes"),
        (ignored_files, "no"),
    ],
    ids=["a changed file", "an untracked file", "status.showUntrackedFiles=no", "ignored files"],
)
def test_modified_is_what_git_status_shows_at_each_make(
    repository: Path, change: Callable[[Path], None], modified: str
) -> None:
    assert "\nmodified no\n" in built_record(repository)
    change(repository)
    assert f"\nmodified {modified}\n" in built_record(repository)


def test_a_tree_from_git_archive_has_the_commit_and_the_tag(
    repository: Path, git: Callable[..., str], tmp_path: Path
) -> None:
    git(repository, "tag", "-a", "v0.1.0", "-m", "fsbpyr-ansible 0.1.0")
    head = git(repository, "rev-parse", "HEAD").strip()
    git(repository, "archive", "-o", str(tmp_path / "archive.tar"), "v0.1.0")
    with tarfile.open(tmp_path / "archive.tar") as archive:
        archive.extractall(tmp_path / "unpacked", filter="data")
    assert built_record(tmp_path / "unpacked") == f"commit {head}\nsource v0.1.0\n{TOOLS}"


def test_a_copy_without_git_has_archived_commit_txt_as_it_is(root: Path) -> None:
    assert built_record(root) == (REPOSITORY / "archived-commit.txt").read_text() + TOOLS


def test_the_record_names_the_fsbpyr_of_the_build(root: Path, tmp_path: Path) -> None:
    other = tmp_path / "other-fsbpyr"
    other.write_text("#!/bin/sh\necho 0.36.0-0123abcd\n")
    other.chmod(0o755)
    assert built_record(root, f"FSBPYR={other}").endswith("\nfsbpyr 0.36.0-0123abcd\nuv 9.9.9\n")


def test_the_git_variables_of_the_caller_do_not_change_the_record(
    repository: Path, git: Callable[..., str], tmp_path: Path
) -> None:
    """As in a git hook, whose GIT_DIR names the repository of the hook."""
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q", "-b", "main")
    git(other, "commit", "-q", "--allow-empty", "-m", "other")
    (other / "untracked").touch()
    head = git(repository, "rev-parse", "HEAD").strip()
    variables = {
        "GIT_DIR": str(other / ".git"),
        "GIT_WORK_TREE": str(other),
        "GIT_INDEX_FILE": str(other / ".git/index"),
    }
    expected = f"commit {head}\nsource \nmodified no\n{TOOLS}"
    assert built_record(repository, **variables) == expected
