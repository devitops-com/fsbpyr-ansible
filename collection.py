#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.14"
# dependencies = ["packaging", "pyyaml"]
#
# [tool.uv]
# python-downloads = "never"
# ///
"""Adds, updates or removes a collection of Ansible Galaxy: collections.yml, the checksums of the
collections in collections.sha256, the Python libraries of their requirements.txt in
app/pyproject.toml, app/uv.lock and CHANGELOG.md. It shows the changes and asks before it writes,
then builds and runs "make smoke". It never commits. See "Adding, updating and removing a
collection" in docs/collections.md.

    ./collection.py add    NAMESPACE.COLLECTION [--version X.Y.Z] [--dry-run]
    ./collection.py update NAMESPACE.COLLECTION [--version X.Y.Z] [--dry-run]
    ./collection.py remove NAMESPACE.COLLECTION [--dry-run]
"""

import argparse
import hashlib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from collection_text import (
    EXTRA,
    NAME_PATTERN,
    VERSION_PATTERN,
    Entry,
    Failure,
    Manifest,
    changed_content,
    changelog_entries,
    check_request,
    diff,
    libraries,
    listing,
    lock_changes,
    locked,
    logical_lines,
    parse_requirement,
    plan_collections,
    read_collections,
    read_sums,
    stranded,
    sum_paths,
    sums_text,
    with_collections,
    with_entries,
    with_libraries,
)

PROG = Path(__file__).name
ROOT = Path(__file__).resolve().parent

COLLECTIONS_YML = Path("collections.yml")
COLLECTIONS_SHA256 = Path("collections.sha256")
PYPROJECT_TOML = Path("app/pyproject.toml")
UV_LOCK = Path("app/uv.lock")
CHANGELOG_MD = Path("CHANGELOG.md")
# The files the tool edits, in the order it writes them
FILES = (COLLECTIONS_YML, COLLECTIONS_SHA256, PYPROJECT_TOML, UV_LOCK, CHANGELOG_MD)
FILES_LISTED = listing([str(file) for file in FILES])
UNDO = "git checkout -- " + " ".join(map(str, FILES))
LEFT = f"the changes are left in place. To undo them:\n  {UNDO}"
# ansible-galaxy of the locked ansible-core, which the Makefile makes; it writes under build/galaxy
GALAXY = "build/galaxy/venv/bin/ansible-galaxy"
GALAXY_ENV = {
    "ANSIBLE_HOME": str(ROOT / "build/galaxy/home"),
    "ANSIBLE_LOCAL_TEMP": str(ROOT / "build/galaxy/tmp"),
}
CLOSING = (
    'app/uv.lock and CHANGELOG.md are not shown: they follow from "uv lock", which runs only'
    ' after the answer "y".'
)
QUESTION = 'Apply these changes and run "make smoke"? [y/N] '
SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)


@dataclass(frozen=True)
class Request:
    """What the command line asks for; the version is None when none is given."""

    operation: str
    name: str
    version: str | None
    dry_run: bool


@dataclass(frozen=True)
class Staged:
    """A run as far as the resolve makes it, before the lock: the entries of collections.yml
    before and after, the requirements of the final collections, the new texts of collections.yml,
    collections.sha256 and app/pyproject.toml, the notes of the plan, and the fetched
    collections."""

    listed: Sequence[Entry]
    final: Sequence[Entry]
    requirements: Mapping[str, Sequence[Requirement]]
    texts: Mapping[Path, str]
    notes: Sequence[str]
    fetched: Path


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


def parse_arguments() -> Request:
    """Step 1: the operation, the name of the collection and the version, if one is given."""
    parser = argparse.ArgumentParser(prog=PROG)
    operations = parser.add_subparsers(dest="operation", required=True, metavar="OPERATION")
    for operation, purpose in (
        ("add", "add a collection that collections.yml does not list"),
        ("update", "pin a listed collection at another release"),
        ("remove", "remove a listed collection"),
    ):
        command = operations.add_parser(operation, help=purpose)
        command.add_argument("name", metavar="NAMESPACE.COLLECTION")
        if operation == "remove":
            command.set_defaults(version=None)
        else:
            command.add_argument("--version", metavar="X.Y.Z", help="the release (default: newest)")
        command.add_argument("--dry-run", action="store_true", help="show the plan, change nothing")
    arguments = parser.parse_args()
    if not NAME_PATTERN.fullmatch(arguments.name):
        parser.error(f"not a collection name: {arguments.name}")
    if arguments.version is not None and not VERSION_PATTERN.fullmatch(arguments.version):
        parser.error(f"not a version: {arguments.version}")
    return Request(arguments.operation, arguments.name, arguments.version, arguments.dry_run)


def read_text(path: Path) -> str:
    """A file as it is: no newline is translated, so that writing the text back gives the file."""
    try:
        return path.read_text(encoding="utf-8", newline="")
    except UnicodeDecodeError as error:
        raise Failure(f"{path}: {error}") from None


def write_text(path: Path, text: str) -> None:
    """Writes TEXT into PATH as it is."""
    path.write_text(text, encoding="utf-8", newline="")


def packages(lock: str) -> dict[str, str]:
    """The versions of the packages of app/uv.lock, or of the lock that replaces it, by name."""
    try:
        return locked(lock)
    except tomllib.TOMLDecodeError as error:
        raise Failure(f"{UV_LOCK}: {error}") from None


def checked(old: Mapping[Path, str], request: Request) -> list[Entry]:
    """Step 2: the entries of collections.yml, when the five files are in the form that the tool
    edits and the request fits them; else Failure, before any tool runs."""
    listed = read_collections(old[COLLECTIONS_YML])
    read_sums(old[COLLECTIONS_SHA256], [entry.name for entry in listed])
    check_request(request.operation, request.name, listed)
    with_libraries(old[PYPROJECT_TOML], {})
    with_entries(old[CHANGELOG_MD], {})
    packages(old[UV_LOCK])
    return listed


def collection_directory(tree: Path, name: str) -> Path:
    """The directory of the collection NAME in a TREE of fetched collections."""
    namespace, _, short_name = name.partition(".")
    return tree / namespace / short_name


def read_manifests(fetched: Path) -> dict[str, Manifest]:
    """The version and the required collections of each fetched collection, from its
    MANIFEST.json, by name. The files are downloads, so names and versions must match the
    patterns of the arguments."""
    manifests = {}
    for path in sorted(fetched.glob("*/*/MANIFEST.json")):
        try:
            info = json.loads(path.read_text(encoding="utf-8"))["collection_info"]
            name, version = f"{info['namespace']}.{info['name']}", info["version"]
            dependencies = frozenset(info.get("dependencies") or {})
        except ValueError, KeyError, TypeError, AttributeError:
            raise Failure(f"{path}: not the MANIFEST.json of a collection") from None
        if not (
            NAME_PATTERN.fullmatch(name)
            and isinstance(version, str)
            and VERSION_PATTERN.fullmatch(version)
        ):
            raise Failure(f"{path}: unexpected collection name or version")
        manifests[name] = Manifest(version, dependencies)
    return manifests


def newest(name: str, work: Path) -> str:
    """Step 4: the newest release of NAME, which ansible-galaxy fetches alone into WORK/newest."""
    directory = work / "newest"
    command = ["collection", "install", "--no-cache", "--no-deps", name, "-p", str(directory)]
    run([GALAXY, *command], **GALAXY_ENV)
    manifests = read_manifests(directory / "ansible_collections")
    if name not in manifests:
        raise Failure(f"ansible-galaxy did not fetch {name}")
    return manifests[name].version


def candidate(text: str, listed: Sequence[Entry], name: str, version: str | None) -> str:
    """Step 5: the collections.yml that ansible-galaxy resolves: TEXT with NAME at VERSION, added
    or in its place; TEXT itself for a removal, which has no version."""
    if version is None:
        return text
    pinned = [replace(entry, version=version) if entry.name == name else entry for entry in listed]
    if name not in {entry.name for entry in listed}:
        pinned.append(Entry(name, version))
    return with_collections(text, pinned)


def resolve(text: str, work: Path) -> Path:
    """Step 5: ansible-galaxy of the locked ansible-core fetches TEXT, a collections.yml, with
    every collection it requires, into WORK/fetched. Returns the tree of the fetched collections."""
    requirements = work / "requirements.yml"
    write_text(requirements, text)
    fetched = work / "fetched"
    command = ["collection", "install", "--no-cache", "-r", str(requirements), "-p", str(fetched)]
    run([GALAXY, *command], **GALAXY_ENV)
    return fetched / "ansible_collections"


def requirement_lines(path: Path) -> list[str]:
    """The logical lines of a requirements file of a fetched collection; none without the file.
    The file is a download, so bytes that are no UTF-8 are replaced, not refused."""
    if not path.is_file():
        return []
    return logical_lines(path.read_text(encoding="utf-8-sig", errors="replace"))


def read_requirements(directory: Path) -> tuple[list[Requirement], list[str]]:
    """Step 6: the requirements of the requirements.txt of a fetched collection, and each line
    that is skipped, with why. Lines are shown with repr(), as they come from a download."""
    kept, skipped = [], []
    for line in requirement_lines(directory / "requirements.txt"):
        parsed = parse_requirement(line)
        if isinstance(parsed, str):
            skipped.append(f"{line!r} ({parsed})")
        else:
            kept.append(parsed)
    return kept, skipped


def missing_ee_libraries(directory: Path, present: Mapping[str, str]) -> list[str]:
    """The libraries that the meta/ee-requirements.txt of a fetched collection names and the
    PRESENT lock lacks, as the file first names them. The file is never read into the lock, so a
    line that is no plain requirement is left out."""
    have = {canonicalize_name(name) for name in present}
    missing: dict[str, str] = {}
    for line in requirement_lines(directory / "meta/ee-requirements.txt"):
        parsed = parse_requirement(line)
        if not isinstance(parsed, str) and canonicalize_name(parsed.name) not in have:
            missing.setdefault(canonicalize_name(parsed.name), parsed.name)
    return list(missing.values())


def untouched(pyproject: str, name: str) -> str:
    """The note of a removal on "dependencies", which belong to the maintainer."""
    lines = tomllib.loads(pyproject).get("project", {}).get("dependencies", [])
    names = ", ".join(Requirement(line).name for line in lines)
    named = f" ({names})" if names else ""
    return (
        f'Not touched: "dependencies" of {PYPROJECT_TOML}{named}; remove by hand what only'
        f" {name} needed."
    )


def notes(
    request: Request,
    staged: Staged,
    skipped: Mapping[str, Sequence[str]],
    present: Mapping[str, str],
) -> list[str]:
    """The notes of the plan: for each collection that the run adds or updates, the lines of its
    requirements.txt that are skipped and the libraries of its meta/ee-requirements.txt that the
    PRESENT lock lacks; for a removal, the note on "dependencies"."""
    before = {entry.name: entry.version for entry in staged.listed}
    lines = []
    for entry in staged.final:
        if before.get(entry.name) == entry.version:
            continue
        collection = f"{entry.name} {entry.version}"
        if skipped[entry.name]:
            lines.append(f"Not added, from the requirements.txt of {collection}:")
            lines += [f"  {line}" for line in skipped[entry.name]]
        directory = collection_directory(staged.fetched, entry.name)
        if missing := missing_ee_libraries(directory, present):
            lines.append(
                f"Not read: meta/ee-requirements.txt of {collection} names {listing(missing)},"
                f" which {UV_LOCK} does not have"
            )
    if request.operation == "remove":
        lines.append(untouched(staged.texts[PYPROJECT_TOML], request.name))
    return lines


def content_sums(fetched: Path, names: Sequence[str]) -> dict[str, str]:
    """The SHA-256 of the FILES.json and the MANIFEST.json of each of the collections NAMES in the
    FETCHED tree, by path, as collections.sha256 records them."""
    return {
        path: hashlib.sha256((fetched / path).read_bytes()).hexdigest()
        for name in names
        for path in sum_paths(name)
    }


def new_sums(recorded: str, listed: Sequence[Entry], final: Sequence[Entry], fetched: Path) -> str:
    """Step 6: the new collections.sha256, for the FINAL collections as fetched. A collection that
    the run keeps at its version must have the content that the RECORDED text, collections.sha256,
    records; else Failure."""
    sums = content_sums(fetched, [entry.name for entry in final])
    before = {entry.name: entry.version for entry in listed}
    kept = {entry.name: entry.version for entry in final if before.get(entry.name) == entry.version}
    if changed := changed_content(read_sums(recorded, list(before)), sums, list(kept)):
        pins = listing([f"{name} {kept[name]}" for name in changed])
        raise Failure(
            f"Ansible Galaxy served other content for {pins} than {COLLECTIONS_SHA256} records;"
            " nothing was changed"
        )
    return sums_text(sums)


def stage(
    request: Request, old: Mapping[Path, str], listed: list[Entry], version: str | None, work: Path
) -> Staged:
    """Steps 5 and 6: resolves the candidate list, plans the entries of collections.yml, records
    the content of the final collections and regenerates the extra "collections" from their
    requirements.txt."""
    fetched = resolve(candidate(old[COLLECTIONS_YML], listed, request.name, version), work)
    final = plan_collections(listed, read_manifests(fetched), request.operation, request.name)
    sums = new_sums(old[COLLECTIONS_SHA256], listed, final, fetched)
    read = {
        entry.name: read_requirements(collection_directory(fetched, entry.name)) for entry in final
    }
    requirements = {name: kept for name, (kept, _) in read.items()}
    texts = {
        COLLECTIONS_YML: with_collections(old[COLLECTIONS_YML], final),
        COLLECTIONS_SHA256: sums,
        PYPROJECT_TOML: with_libraries(old[PYPROJECT_TOML], libraries(requirements)),
    }
    staged = Staged(listed, final, requirements, texts, [], fetched)
    skipped = {name: lines for name, (_, lines) in read.items()}
    return replace(staged, notes=notes(request, staged, skipped, packages(old[UV_LOCK])))


def print_lines(lines: Sequence[str]) -> None:
    """Prints each of LINES; nothing for none."""
    for line in lines:
        print(line)


def print_plan(old: Mapping[Path, str], staged: Staged) -> None:
    """Step 7: the diffs of collections.yml, collections.sha256 and app/pyproject.toml, the notes
    and the line that says what follows from the lock."""
    print("The changes:")
    for path in (COLLECTIONS_YML, COLLECTIONS_SHA256, PYPROJECT_TOML):
        print_lines(diff(str(path), old[path], staged.texts[path]))
    print_lines(staged.notes)
    print(CLOSING)


def confirmed() -> bool:
    """Step 8: whether the answer to the question is y or yes; the end of input is no."""
    try:
        answer = input(QUESTION)
    except EOFError:
        answer = ""
    if not sys.stdin.isatty():
        print()  # ends the line of the question, as a terminal does when it echoes the answer
    return answer.strip().lower() in {"y", "yes"}


def lock(pyproject: str, present: str, work: Path) -> str:
    """Step 9: "uv lock" of the new PYPROJECT beside the PRESENT lock and
    app/.python-version in WORK/app, so that app/ stays as it is when uv fails. uv may build a
    library from its source to learn its requirements, which is why no lock runs before the
    answer. Returns the new lock."""
    app = work / "app"
    app.mkdir()
    write_text(app / "pyproject.toml", pyproject)
    write_text(app / "uv.lock", present)
    shutil.copyfile("app/.python-version", app / ".python-version")
    run(["uv", "lock", "--project", str(app)], UV_PYTHON_DOWNLOADS="never")
    return read_text(app / "uv.lock")


def print_lock_summary(changes: Sequence[str]) -> None:
    """The packages that enter, change in or leave app/uv.lock."""
    if changes:
        print(UV_LOCK)
        print_lines(changes)
    else:
        print(f"{UV_LOCK}: no package is added, updated or removed")


def locked_texts(old: Mapping[Path, str], staged: Staged, work: Path) -> dict[Path, str]:
    """Step 9, after the answer: locks, refuses a lock without a package of fs-packages, which
    fsbpyr would refuse to build, and makes the entries of CHANGELOG.md. Prints the summary of the
    lock and the diff of CHANGELOG.md, and returns the new texts of the five files."""
    pyproject = staged.texts[PYPROJECT_TOML]
    new_lock = lock(pyproject, old[UV_LOCK], work)
    before, after = packages(old[UV_LOCK]), packages(new_lock)
    if names := stranded(pyproject, before, after):
        them = "it" if len(names) == 1 else "them"
        raise Failure(
            f"{PYPROJECT_TOML}: fs-packages names {listing(names)}, which these changes take out"
            f" of {UV_LOCK}; take {them} out of fs-packages, then run again"
        )
    old_extra = tomllib.loads(old[PYPROJECT_TOML])["project"]["optional-dependencies"][EXTRA]
    entries = changelog_entries(
        staged.listed, staged.final, staged.requirements, old_extra, before, after
    )
    changelog = with_entries(old[CHANGELOG_MD], entries)
    print_lock_summary(lock_changes(before, after))
    print_lines(diff(str(CHANGELOG_MD), old[CHANGELOG_MD], changelog))
    return {**old, **staged.texts, UV_LOCK: new_lock, CHANGELOG_MD: changelog}


def restore(path: Path, text: str) -> None:
    """Writes TEXT back into PATH, unless the file still has it, as one does that could not be
    opened for writing."""
    if path.read_bytes() != text.encode("utf-8"):
        write_text(path, text)


def apply(old: Mapping[Path, str], new: Mapping[Path, str]) -> None:
    """Step 10: writes the files whose text changes, in the order of FILES, unless one of the five
    is no longer as the run read it, as when another run wrote it in the meantime. When a write
    fails or a signal comes, the files written so far get their old texts back, with the signals
    ignored so that a second one cannot stop that."""
    if changed := [str(path) for path in FILES if read_text(path) != old[path]]:
        them = "it" if len(changed) == 1 else "them"
        raise Failure(
            f"{listing(changed)} changed after this run read {them}; nothing was written, run again"
        )
    written: list[Path] = []
    try:
        for path in FILES:
            if new[path] != old[path]:
                written.append(path)
                write_text(path, new[path])
    except BaseException as error:
        for signum in SIGNALS:
            signal.signal(signum, signal.SIG_IGN)
        for path in written:
            restore(path, old[path])
        if isinstance(error, OSError):
            raise Failure(f"{error}; {FILES_LISTED} are as they were") from None
        print(f"{PROG}: interrupted; {FILES_LISTED} are as they were", file=sys.stderr)
        raise
    print(f"Wrote {listing([str(path) for path in written])}.")


def finish() -> None:
    """Step 11: "make smoke" builds and tests the executable. Its build fetches the collections of
    the new collections.yml and stops when they are not those that the new collections.sha256
    records. A failure or a signal leaves the changes in place."""
    try:
        run(["make", "smoke"])
    except subprocess.CalledProcessError as error:
        raise Failure(f"make {error.cmd[-1]} {failed(error)}; {LEFT}") from None
    except KeyboardInterrupt, SystemExit:
        print(f"{PROG}: interrupted; {LEFT}", file=sys.stderr)
        raise
    print("Done: review the changes with git diff; nothing is committed.")


def main() -> None:
    """The steps of "Adding, updating and removing a collection" in docs/collections.md."""
    os.chdir(ROOT)
    request = parse_arguments()
    old = {path: read_text(path) for path in FILES}
    listed = checked(old, request)
    pinned = {entry.name: entry.version for entry in listed}.get(request.name)
    if request.operation == "update" and request.version == pinned:
        print(f"Nothing to change: {COLLECTIONS_YML} pins {request.name} {pinned}.")
        return
    with tempfile.TemporaryDirectory(prefix="collection-") as temporary:
        work = Path(temporary)
        run(["make", "--no-print-directory", GALAXY])
        version = request.version
        if version is None and request.operation != "remove":
            version = newest(request.name, work)
            if request.operation == "update" and version == pinned:
                print(f"Nothing to change: {request.name} {version} is the newest release.")
                return
        staged = stage(request, old, listed, version, work)
        print_plan(old, staged)
        if request.dry_run:
            print("Dry run: nothing was changed.")
            return
        if not confirmed():
            raise Failure("nothing was changed")
        apply(old, locked_texts(old, staged, work))
        finish()


def failed(error: subprocess.CalledProcessError) -> str:
    """How a tool failed: its exit status, or the signal that killed it."""
    if error.returncode < 0:
        return f"was killed by signal {-error.returncode}"
    return f"failed with exit status {error.returncode}"


def exit_on_signal(signum: int, _frame: object) -> None:
    """Ends the run by an exception, as Ctrl-C does, so that a tool that runs is killed, the
    temporary directory goes and the files written so far are restored."""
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
        sys.exit(f"{PROG}: {Path(error.cmd[0]).name} {failed(error)}")
    except OSError as error:
        sys.exit(f"{PROG}: {error}")
    except KeyboardInterrupt:
        sys.exit(130)
