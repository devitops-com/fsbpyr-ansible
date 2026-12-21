#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = ["packaging", "pyyaml"]
#
# [tool.uv]
# python-downloads = "never"
# ///
"""Adds a collection of Ansible Galaxy to collections.yml, pinned at the version it resolves to,
with the collections it requires and the Python libraries of its requirements.txt, adds it to
CHANGELOG.md and runs "make smoke". It never commits. See "Adding a collection" in README.md.

    ./add_collection.py --name NAMESPACE.COLLECTION [--version X.Y.Z]
"""

import argparse
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import textwrap
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import yaml
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

PROG = Path(__file__).name
ROOT = Path(__file__).resolve().parent

NAME_PATTERN = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.+-]+)?")
# A comment of requirements.txt, as pip reads it: from a "#" at the start or after a blank
COMMENT_PATTERN = re.compile(r"(^|\s)#.*")
# Requirements of requirements.txt that are never added, by canonical name
ANSIBLE_ITSELF = frozenset({"ansible", "ansible-core", "ansible-base"})

COLLECTIONS_YML = Path("collections.yml")
CHANGELOG_MD = Path("CHANGELOG.md")
# The files the script changes: restored as they were when it fails before "make smoke"
CHANGED_FILES = (COLLECTIONS_YML, Path("app/pyproject.toml"), Path("app/uv.lock"), CHANGELOG_MD)
CHANGED_LIST = " ".join(map(str, CHANGED_FILES))
# ansible-galaxy of the locked ansible-core, which the Makefile makes; it writes under build/galaxy
GALAXY = "build/galaxy/venv/bin/ansible-galaxy"
GALAXY_ENV = {
    "ANSIBLE_HOME": str(ROOT / "build/galaxy/home"),
    "ANSIBLE_LOCAL_TEMP": str(ROOT / "build/galaxy/tmp"),
}
# The entries go at the end of this section of CHANGELOG.md, in lines of at most 77 columns
UNRELEASED = "## [Unreleased]"
ADDED = "### Added"
CHANGELOG_WIDTH = 77


class Failure(Exception):
    """An error that is reported in one line, without a traceback."""


@dataclass(frozen=True)
class Collection:
    """A collection to add, at the version it resolved to. The requirer is a collection that
    requires it, None for the collection named on the command line."""

    name: str
    version: str
    requirer: str | None = None


def tool_environment(**variables: str) -> dict[str, str]:
    """The environment of the tools the script runs: the caller's, plus VARIABLES. "uv run"
    activates the script's own venv, so its VIRTUAL_ENV and its directory on PATH are left out."""
    venv = os.environ.get("VIRTUAL_ENV")
    venv_bin = os.path.join(venv, "bin") if venv else None
    path = os.pathsep.join(d for d in os.environ["PATH"].split(os.pathsep) if d != venv_bin)
    inherited = {name: value for name, value in os.environ.items() if name != "VIRTUAL_ENV"}
    return inherited | {"PATH": path} | variables


def run(command: list[str], **variables: str) -> None:
    """Runs a tool; when it fails, CalledProcessError is raised."""
    subprocess.run(command, check=True, env=tool_environment(**variables))


def parse_arguments() -> argparse.Namespace:
    """Step 1: the name of the collection and the version, if one is given."""
    parser = argparse.ArgumentParser(prog=PROG)
    parser.add_argument(
        "--name", required=True, metavar="NAMESPACE.COLLECTION", help="the collection to add"
    )
    parser.add_argument(
        "--version", metavar="X.Y.Z", help="the release to add (default: the newest)"
    )
    arguments = parser.parse_args()
    if not NAME_PATTERN.fullmatch(arguments.name):
        parser.error(f"not a collection name: {arguments.name}")
    if arguments.version is not None and not VERSION_PATTERN.fullmatch(arguments.version):
        parser.error(f"not a version: {arguments.version}")
    return arguments


def listed_names() -> set[str]:
    """The names of the collections that collections.yml lists."""
    listed = yaml.safe_load(COLLECTIONS_YML.read_text(encoding="utf-8"))
    return {entry["name"] for entry in listed["collections"]}


@contextmanager
def restored_on_failure(backup: Path) -> Generator[None]:
    """Copies the files the script changes into BACKUP, and copies them back when the block
    fails or is interrupted."""
    for file in CHANGED_FILES:
        (backup / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(file, backup / file)
    try:
        yield
    except BaseException:
        for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(signum, signal.SIG_IGN)  # a second signal must not stop the restore
        for file in CHANGED_FILES:
            shutil.copy2(backup / file, file)
        print(f"{PROG}: failed; {CHANGED_LIST} are as they were", file=sys.stderr)
        raise


def resolve(name: str, version: str | None, work: Path) -> Path:
    """Step 2: resolves the collection together with those that collections.yml lists, with the
    ansible-galaxy of the locked ansible-core, into WORK. Returns the directory that holds the
    fetched collections as NAMESPACE/NAME."""
    run(["make", "--no-print-directory", GALAXY])
    requirements = work / "requirements.yml"
    entry = f"  - name: {name}\n" + (f"    version: {version}\n" if version else "")
    requirements.write_text(COLLECTIONS_YML.read_text(encoding="utf-8") + entry, encoding="utf-8")
    fetched = work / "fetched"
    run(
        [
            GALAXY,
            "collection",
            "install",
            "--no-cache",
            "-r",
            str(requirements),
            "-p",
            str(fetched),
        ],
        **GALAXY_ENV,
    )
    return fetched / "ansible_collections"


def read_manifests(fetched: Path) -> dict[str, dict]:
    """The collection_info of the MANIFEST.json of each fetched collection, by name. The files
    are downloads, so names and versions must match the patterns of the arguments."""
    manifests = {}
    for path in fetched.glob("*/*/MANIFEST.json"):
        info = json.loads(path.read_text(encoding="utf-8"))["collection_info"]
        name = f"{info['namespace']}.{info['name']}"
        if not (NAME_PATTERN.fullmatch(name) and VERSION_PATTERN.fullmatch(info["version"])):
            raise Failure(f"{path}: unexpected collection name or version")
        manifests[name] = info
    return manifests


def collections_to_add(fetched: Path, name: str, listed: set[str]) -> list[Collection]:
    """The collection named, then those it requires that collections.yml does not list yet, by
    name. The requirer of each is a fetched collection that requires it: the named one if it
    does."""
    manifests = read_manifests(fetched)
    dependencies = {n: info.get("dependencies") or {} for n, info in manifests.items()}
    required = []
    for other, info in sorted(manifests.items()):
        if other == name or other in listed:
            continue
        requirers = sorted(n for n, needed in dependencies.items() if other in needed)
        requirer = name if name in requirers or not requirers else requirers[0]
        required.append(Collection(other, info["version"], requirer))
    return [Collection(name, manifests[name]["version"]), *required]


def append_to_collections_yml(added: list[Collection]) -> None:
    """Step 3: appends the collections to collections.yml, as text, so that its comments stay."""
    with COLLECTIONS_YML.open("a", encoding="utf-8") as file:
        for collection in added:
            if collection.requirer:
                file.write(
                    f"  # required by {collection.requirer}; listed so that its version is pinned\n"
                )
            file.write(f"  - name: {collection.name}\n    version: {collection.version}\n")
            print(f"collections.yml: added {collection.name} {collection.version}")


def skip_reason(line: str) -> str | None:
    """Why a line of requirements.txt, without its comment, is not added; None when it is."""
    if line.startswith("-"):
        return "an option line"
    if not line.isprintable():
        return "not a plain requirement"
    try:
        requirement = Requirement(line)
    except InvalidRequirement:
        return "not a plain requirement"
    if requirement.url:
        return "a URL"
    if canonicalize_name(requirement.name) in ANSIBLE_ITSELF:
        return "Ansible itself"
    return None


def read_requirements(path: Path, collection: str) -> list[Requirement]:
    """The requirements of a collection's requirements.txt that are added. Comments and blank
    lines are skipped; every other line skipped is printed. The file is a download, so lines are
    printed with repr()."""
    kept = []
    with path.open(encoding="utf-8", errors="replace") as file:
        for raw_line in file:
            line = COMMENT_PATTERN.sub("", raw_line).strip()
            if not line:
                continue
            if reason := skip_reason(line):
                print(f"skipped ({reason}) from {collection}: {line!r}", file=sys.stderr)
            else:
                kept.append(Requirement(line))
    return kept


def add_python_libraries(
    added: list[Collection], fetched: Path, work: Path
) -> dict[str, list[str]]:
    """Step 4: adds the libraries of the requirements.txt of each collection added to
    app/pyproject.toml and app/uv.lock, with uv add. Returns the names of each collection's
    libraries, in the order of its requirements.txt."""
    requirements = {}
    for collection in added:
        namespace, _, short_name = collection.name.partition(".")
        path = fetched / namespace / short_name / "requirements.txt"
        if path.is_file():
            requirements[collection.name] = read_requirements(path, collection.name)
    lines = sorted({str(requirement) for kept in requirements.values() for requirement in kept})
    if lines:
        print("app/pyproject.toml: adding", *(f"  {line}" for line in lines), sep="\n")
        file = work / "requirements.txt"
        file.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")
        run(
            ["uv", "add", "--project", "app", "--no-sync", "-r", str(file)],
            UV_PYTHON_DOWNLOADS="never",
        )
    else:
        print("app/pyproject.toml: no Python library to add")
    return {name: [requirement.name for requirement in kept] for name, kept in requirements.items()}


def entry_lines(collection: Collection, libraries: list[str]) -> list[str]:
    """The CHANGELOG.md entry of a collection added, as wrapped lines."""
    text = f"The collection {collection.name} {collection.version}"
    if collection.requirer:
        text += f", which {collection.requirer} requires"
    else:
        text += ", packed into the executable"
    if len(libraries) == 1:
        text += f", with the Python library {libraries[0]} from its `requirements.txt`"
    elif libraries:
        names = ", ".join(libraries[:-1]) + " and " + libraries[-1]
        text += f", with the Python libraries {names} from its `requirements.txt`"
    return textwrap.wrap(
        text + ".",
        width=CHANGELOG_WIDTH,
        initial_indent="- ",
        subsequent_indent="  ",
        break_long_words=False,
        break_on_hyphens=False,
    )


def next_heading(lines: list[str], start: int, prefix: str) -> int:
    """The index of the first line after START that starts with PREFIX, else len(lines)."""
    following = range(start + 1, len(lines))
    return next((i for i in following if lines[i].startswith(prefix)), len(lines))


def with_entries(changelog: str, entries: list[str]) -> str:
    """The text of CHANGELOG.md with the lines of ENTRIES at the end of "### Added" under
    "## [Unreleased]", before the blank lines that end that section."""
    lines = changelog.removesuffix("\n").split("\n")
    try:
        unreleased = lines.index(UNRELEASED)
        added = lines.index(ADDED, unreleased, next_heading(lines, unreleased, "## "))
    except ValueError:
        raise Failure(f'CHANGELOG.md has no "{ADDED}" under "{UNRELEASED}"') from None
    end = next_heading(lines, added, "#")
    while lines[end - 1] == "":
        end -= 1
    return "\n".join(lines[:end] + entries + lines[end:]) + "\n"


def add_changelog_entries(added: list[Collection], libraries: dict[str, list[str]]) -> None:
    """Step 5: one entry in CHANGELOG.md per collection added."""
    entries = [
        line
        for collection in added
        for line in entry_lines(collection, libraries.get(collection.name, []))
    ]
    CHANGELOG_MD.write_text(
        with_entries(CHANGELOG_MD.read_text(encoding="utf-8"), entries), encoding="utf-8"
    )
    print("CHANGELOG.md: added", *entries, sep="\n")


def smoke() -> None:
    """Step 6: builds and tests the executable. A failure leaves the changes in place."""
    if subprocess.run(["make", "smoke"], check=False, env=tool_environment()).returncode != 0:
        raise Failure(
            "make smoke failed; the changes are left in place. To undo them:\n"
            f"  git checkout -- {CHANGED_LIST}"
        )
    print("Done: review the changes with git diff; nothing is committed.")


def main() -> None:
    """The steps of "Adding a collection" in README.md."""
    os.chdir(ROOT)
    arguments = parse_arguments()
    listed = listed_names()
    if arguments.name in listed:
        raise Failure(f"collections.yml already lists {arguments.name}")
    with tempfile.TemporaryDirectory() as temporary:
        work = Path(temporary)
        with restored_on_failure(work / "backup"):
            fetched = resolve(arguments.name, arguments.version, work)
            added = collections_to_add(fetched, arguments.name, listed)
            append_to_collections_yml(added)
            libraries = add_python_libraries(added, fetched, work)
            add_changelog_entries(added, libraries)
    smoke()


def exit_on_signal(signum: int, _frame: object) -> None:
    """Ends the script by an exception, as Ctrl-C does, so that the files are restored."""
    sys.exit(128 + signum)


if __name__ == "__main__":
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(line_buffering=True)  # in order with the output of the tools
    for handled in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(handled, exit_on_signal)
    try:
        main()
    except Failure as failure:
        sys.exit(f"{PROG}: {failure}")
    except subprocess.CalledProcessError as error:
        sys.exit(f"{PROG}: {Path(error.cmd[0]).name} failed with exit status {error.returncode}")
    except KeyboardInterrupt:
        sys.exit(130)
