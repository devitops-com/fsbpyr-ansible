"""The text of the files that collection.py edits: collections.yml, collections.sha256,
app/pyproject.toml, app/uv.lock and CHANGELOG.md, read and written anew. Nothing here reads a file,
starts a process or uses the network, so that every case can be tested without them. See "Adding,
updating and removing a collection" in docs/collections.md.
"""

import difflib
import json
import re
import textwrap
import tomllib
from collections.abc import Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from typing import Any

import yaml
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name

NAME_PATTERN = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.+-]+)?")
# A comment of requirements.txt, as pip reads it: from a "#" at the start or after a blank
COMMENT_PATTERN = re.compile(r"(^|\s)#.*")
# Requirements of requirements.txt that are never added, by canonical name
ANSIBLE_ITSELF = frozenset({"ansible", "ansible-core", "ansible-base"})
# The entries of CHANGELOG.md are wrapped at this column, as the file is
CHANGELOG_WIDTH = 77


class Failure(Exception):
    """An error that is reported in one line, without a traceback."""


@dataclass(frozen=True)
class Entry:
    """A collection of collections.yml. The requirers are the collections that require it, for an
    entry listed only for them; None for an entry that the maintainer chose."""

    name: str
    version: str
    requirers: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Manifest:
    """What the MANIFEST.json of a fetched collection says: its version and the collections it
    requires."""

    version: str
    dependencies: frozenset[str]


def listing(names: Sequence[str]) -> str:
    """NAMES as a sentence names them: "a", "a and b", "a, b and c"."""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


# collections.yml is edited as lines, so that its comments stay; it must be in the one form that
# the tool writes, which these lines describe.
TOP_LINE = "collections:"
NAME_LINE = re.compile(r"  - name: (\S+)")
VERSION_LINE = re.compile(r"    version: (\S+)")
MARKER_LINE = re.compile(r"  # required by (.+); listed so that its version is pinned")
# A comment or a blank line; a tab is refused, as YAML refuses it in indentation
OTHER_LINE = re.compile(r" *(#.*)?")
COLLECTIONS_FORM = (
    'the line "collections:", then for each collection "  - name: NAMESPACE.COLLECTION" '
    'directly followed by "    version: X.Y.Z", and comment and blank lines'
)


@dataclass(frozen=True)
class Block:
    """An entry of collections.yml and its lines, from START, its marker or its name line, to END,
    the line after its version line."""

    entry: Entry
    start: int
    end: int


def form_failure(number: int | None = None, line: str = "") -> Failure:
    """The refusal of collections.yml, at the line NUMBER when one is known. The file may come
    from anyone, so the line is shown with repr()."""
    where = f"collections.yml, line {number}: {line!r}" if number else "collections.yml"
    return Failure(f"{where} is not in the form this tool edits: {COLLECTIONS_FORM}")


def entry_block(lines: Sequence[str], index: int, name: str) -> Block:
    """The entry whose name line, LINES[INDEX], names NAME. A comment in the form of the marker
    directly above it marks it only when it names collections; else it is an ordinary comment."""
    if not NAME_PATTERN.fullmatch(name):
        raise form_failure(index + 1, lines[index])
    number = min(index + 2, len(lines))  # the version line, or the name line when it is the last
    version = VERSION_LINE.fullmatch(lines[number - 1])
    if version is None or not VERSION_PATTERN.fullmatch(version[1]):
        raise form_failure(number, lines[number - 1])
    marker = MARKER_LINE.fullmatch(lines[index - 1])
    requirers = tuple(re.split(", | and ", marker[1])) if marker else None
    if requirers and not all(NAME_PATTERN.fullmatch(requirer) for requirer in requirers):
        requirers = None
    start = index if requirers is None else index - 1
    return Block(Entry(name, version[1], requirers), start, index + 2)


def check_entries(text: str, blocks: Sequence[Block]) -> None:
    """Fails for a name listed twice, for no entry, and when YAML reads TEXT otherwise than the
    lines say: one comparison refuses every form that the lines alone would miss."""
    names = [block.entry.name for block in blocks]
    for index, block in enumerate(blocks):
        if block.entry.name in names[:index]:
            raise Failure(f"collections.yml, line {block.end - 1}: lists {names[index]} again")
    try:
        loaded = yaml.safe_load(text)
    except yaml.YAMLError:
        loaded = None
    listed = [{"name": block.entry.name, "version": block.entry.version} for block in blocks]
    if not blocks or loaded != {"collections": listed}:
        raise form_failure()


def parse_collections(text: str) -> tuple[list[str], list[Block]]:
    """The lines of collections.yml and its entries; Failure for a text in another form."""
    lines = text.removesuffix("\n").split("\n")
    if TOP_LINE not in lines:
        raise form_failure()
    top = lines.index(TOP_LINE)
    for number, line in enumerate(lines[:top], start=1):
        if not OTHER_LINE.fullmatch(line):
            raise form_failure(number, line)
    blocks = []
    index = top + 1
    while index < len(lines):
        if name := NAME_LINE.fullmatch(lines[index]):
            blocks.append(entry_block(lines, index, name[1]))
            index += 2
        elif OTHER_LINE.fullmatch(lines[index]):
            index += 1
        else:
            raise form_failure(index + 1, lines[index])
    check_entries(text, blocks)
    return lines, blocks


def read_collections(text: str) -> list[Entry]:
    """The entries of collections.yml; Failure for a text in another form than the tool writes."""
    return [block.entry for block in parse_collections(text)[1]]


def entry_lines(entry: Entry) -> list[str]:
    """The lines of an entry of collections.yml, with its marker when it has requirers."""
    lines = [f"  - name: {entry.name}", f"    version: {entry.version}"]
    if entry.requirers is None:
        return lines
    marker = f"  # required by {listing(entry.requirers)}; listed so that its version is pinned"
    return [marker, *lines]


def with_collections(text: str, wanted: Sequence[Entry]) -> str:
    """The text of collections.yml with the entries WANTED: a listed one is rewritten in its place,
    one that is not wanted is deleted with its marker, and a new one is appended. Other comments
    stay."""
    lines, blocks = parse_collections(text)
    by_name = {entry.name: entry for entry in wanted}
    written: list[str] = []
    position = 0
    for block in blocks:
        written += lines[position : block.start]
        if block.entry.name in by_name:
            written += entry_lines(by_name[block.entry.name])
        position = block.end
    listed = {block.entry.name for block in blocks}
    appended = [line for entry in wanted if entry.name not in listed for line in entry_lines(entry)]
    return "\n".join([*written, *lines[position:], *appended]) + "\n"


# A line of collections.sha256: the SHA-256 of the FILES.json or the MANIFEST.json of a collection,
# as sha256sum prints it, which the Makefile's fetch rule compares with what it fetched
SUM_LINE = re.compile(r"([0-9a-f]{64})  ([a-z0-9_]+/[a-z0-9_]+/(?:FILES|MANIFEST)\.json)")
SUMS_FAILURE = "collections.sha256 does not record the collections of collections.yml: "


def sum_paths(name: str) -> tuple[str, str]:
    """The paths of the two files of the collection NAME that collections.sha256 records."""
    directory = name.replace(".", "/")
    return f"{directory}/FILES.json", f"{directory}/MANIFEST.json"


def read_sums(text: str, names: Sequence[str]) -> dict[str, str]:
    """The sums of collections.sha256 by path; Failure for a line that is not a line of sha256sum
    for a FILES.json or a MANIFEST.json, and unless the text records the two files of each of
    NAMES, the collections of collections.yml, once and nothing else."""
    sums: dict[str, str] = {}
    lines = text.removesuffix("\n").split("\n") if text else []
    for line in lines:
        if not (match := SUM_LINE.fullmatch(line)):
            raise Failure(
                f"collections.sha256: {line!r} is no line of sha256sum for a FILES.json or a"
                " MANIFEST.json"
            )
        if match[2] in sums:
            raise Failure(f"collections.sha256 records {match[2]} twice")
        sums[match[2]] = match[1]
    wanted = {path for name in names for path in sum_paths(name)}
    missing = [name for name in names if not set(sum_paths(name)) <= sums.keys()]
    others = sorted({path.rpartition("/")[0].replace("/", ".") for path in sums.keys() - wanted})
    parts = [f"lines missing for {listing(missing)}"] if missing else []
    if others:
        parts.append(f"lines for {listing(others)}, which collections.yml does not list")
    if parts:
        raise Failure(SUMS_FAILURE + "; ".join(parts))
    return sums


def sums_text(sums: Mapping[str, str]) -> str:
    """The text of collections.sha256 for SUMS by path: a line of sha256sum per file, in the
    order of the paths, which is that of the bytes, as "LC_ALL=C sort" orders them."""
    return "".join(f"{sums[path]}  {path}\n" for path in sorted(sums))


def changed_content(
    recorded: Mapping[str, str], fetched: Mapping[str, str], names: Sequence[str]
) -> list[str]:
    """The collections of NAMES whose FILES.json or MANIFEST.json has another sum in FETCHED than
    in RECORDED."""
    return [
        name for name in names if any(recorded.get(p) != fetched.get(p) for p in sum_paths(name))
    ]


def check_request(operation: str, name: str, listed: Sequence[Entry]) -> None:
    """Fails for an add of a listed collection and for an update or removal of an unlisted one,
    before any tool runs."""
    names = {entry.name for entry in listed}
    if operation == "add" and name in names:
        raise Failure(f'collections.yml already lists {name}; use "update" to change its version')
    if operation != "add" and name not in names:
        raise Failure(f"collections.yml does not list {name}")


def requirers_of(
    name: str, kept: Sequence[str], manifests: Mapping[str, Manifest]
) -> tuple[str, ...]:
    """The collections of KEPT that require NAME, by name."""
    return tuple(sorted(other for other in kept if name in manifests[other].dependencies))


def check_fetched(
    listed: Sequence[Entry], manifests: Mapping[str, Manifest], operation: str, name: str
) -> None:
    """Fails when ansible-galaxy did not fetch a collection that it was asked for, or fetched a
    pinned one at another version, which the plan would otherwise write unnoticed."""
    asked = [entry.name for entry in listed] + ([name] if operation == "add" else [])
    if missing := [other for other in asked if other not in manifests]:
        raise Failure(f"ansible-galaxy did not fetch {listing(missing)}")
    for entry in listed:
        fetched = manifests[entry.name].version
        if entry.name != name and fetched != entry.version:
            pinned = f"collections.yml pins {entry.version}"
            raise Failure(f"ansible-galaxy fetched {entry.name} {fetched}, {pinned}")


def without_orphans(
    kept: Sequence[str], marked: Set[str], manifests: Mapping[str, Manifest]
) -> list[str]:
    """KEPT without the MARKED collections that no kept collection requires, again and again,
    since each one taken out may leave another without a requirer."""
    remaining = list(kept)
    while True:
        orphans = {
            n for n in remaining if n in marked and not requirers_of(n, remaining, manifests)
        }
        if not orphans:
            return remaining
        remaining = [other for other in remaining if other not in orphans]


def plan_collections(
    listed: Sequence[Entry], manifests: Mapping[str, Manifest], operation: str, name: str
) -> list[Entry]:
    """The entries of the new collections.yml: the listed ones in their order, then NAME for add,
    then the fetched ones that are not listed, by name; without NAME for remove, and without the
    marked entries that nothing kept requires. Versions come from the fetched MANIFEST.json."""
    check_fetched(listed, manifests, operation, name)
    names = [entry.name for entry in listed]
    unlisted = sorted(other for other in manifests if other not in names and other != name)
    candidates = [*names, *([name] if operation == "add" else []), *unlisted]
    if operation == "remove":
        candidates.remove(name)
    marked = {entry.name for entry in listed if entry.requirers is not None} | set(unlisted)
    kept = without_orphans(candidates, marked, manifests)
    if operation == "remove" and (requiring := requirers_of(name, kept, manifests)):
        raise Failure(f"{name} is required by {listing(requiring)}")
    if not kept:
        # read_collections refuses a list without an entry, so the tool would not run on it again
        raise Failure(f"collections.yml would list no collection without {name}")
    return [
        Entry(other, manifests[other].version, requirers_of(other, kept, manifests))
        if other in marked
        else Entry(other, manifests[other].version)
        for other in kept
    ]


# From the first blank before a "-", the options of a requirement line, such as --hash
OPTIONS_PATTERN = re.compile(r"\s+-.*")
# A line of requirements.txt that holds only a comment, which pip never continues on the next
COMMENT_LINE = re.compile(r"\s*#")


def logical_lines(text: str) -> list[str]:
    """The lines of a requirements.txt, joined as pip's join_lines joins them: a line that ends with
    a backslash continues on the next, unless it holds only a comment, which also ends a line that
    is continued. Then comments and blank lines are left out."""
    joined, continued = [], ""
    for line in text.removeprefix("\ufeff").splitlines():
        if COMMENT_LINE.match(line):
            joined.append(f"{continued} {line}")
            continued = ""
        elif line.endswith("\\"):
            continued += line.strip("\\")
        else:
            joined.append(continued + line)
            continued = ""
    lines = (COMMENT_PATTERN.sub("", line).strip() for line in [*joined, continued])
    return [line for line in lines if line]


def parse_requirement(line: str) -> Requirement | str:
    """The requirement of a logical line of requirements.txt, without its options; or, as text,
    why the line is skipped. The file is a download, so only a plain PEP 508 line is taken."""
    if line.startswith("-"):
        return "an option line"
    plain = OPTIONS_PATTERN.sub("", line)
    if not plain.isprintable():
        return "not a plain requirement"
    try:
        requirement = Requirement(plain)
    except InvalidRequirement:
        return "not a plain requirement"
    if requirement.url:
        return "a URL"
    if canonicalize_name(requirement.name) in ANSIBLE_ITSELF:
        return "Ansible itself"
    return requirement


def libraries(requirements: Mapping[str, Sequence[Requirement]]) -> dict[str, list[str]]:
    """The lines of the extra "collections", each with the collections that require it, from the
    REQUIREMENTS of each collection. A library named with two specifiers is two lines, which uv
    intersects, so that no constraint is merged by hand."""
    lines = {str(requirement) for listed in requirements.values() for requirement in listed}
    return {
        line: sorted(name for name, listed in requirements.items() if line in map(str, listed))
        for line in lines
    }


EXTRA = "collections"
# The block of the extra, as the tool writes it; the tool replaces it as a whole
EXTRA_BLOCK = re.compile(
    r"^collections = \[\n(?:    .*\n)*\]\n|^collections = \[\]\n", re.MULTILINE
)
EXTRA_FAILURE = (
    'app/pyproject.toml has no extra "collections" in the form this tool writes, named by extras'
    " under [tool.fsbpyr]"
)


def library_order(line: str) -> tuple[str, str]:
    """The lines of the extra are sorted by the canonical name of the library, then as text."""
    return canonicalize_name(Requirement(line).name), line


def extra_block(libraries: Mapping[str, Sequence[str]]) -> str:
    """The block of the extra: one line per requirement, with the collections that require it.
    A JSON string is a TOML string, but not with ensure_ascii: TOML refuses its surrogate pairs."""
    if not libraries:
        return "collections = []\n"
    lines = [
        f"    {json.dumps(line, ensure_ascii=False)},  # {', '.join(sorted(libraries[line]))}\n"
        for line in sorted(libraries, key=library_order)
    ]
    return "collections = [\n" + "".join(lines) + "]\n"


def with_extra(document: dict[str, Any], lines: list[str]) -> dict[str, Any] | None:
    """DOCUMENT, a parsed pyproject.toml, with LINES as its extra; None when it has no extra
    "collections" or [tool.fsbpyr] does not pack it."""
    project = document.get("project", {})
    extras = project.get("optional-dependencies", {})
    packed = document.get("tool", {}).get("fsbpyr", {}).get("extras", [])
    if EXTRA not in extras or EXTRA not in packed:
        return None
    return document | {"project": project | {"optional-dependencies": extras | {EXTRA: lines}}}


def with_libraries(pyproject: str, libraries: Mapping[str, Sequence[str]]) -> str:
    """The text of app/pyproject.toml with LIBRARIES as its extra "collections". The parsed files
    are compared, so that a match of the block anywhere else is refused, not written."""
    if len(EXTRA_BLOCK.findall(pyproject)) != 1:
        raise Failure(EXTRA_FAILURE)
    changed = EXTRA_BLOCK.sub(lambda _: extra_block(libraries), pyproject)
    try:
        before, after = tomllib.loads(pyproject), tomllib.loads(changed)
    except tomllib.TOMLDecodeError:
        raise Failure(EXTRA_FAILURE) from None
    expected = with_extra(before, sorted(libraries, key=library_order))
    if expected is None or after != expected:
        raise Failure(EXTRA_FAILURE)
    return changed


def locked(lock: str) -> dict[str, str]:
    """The version of each package of a uv.lock, by name; the versions of a package that is
    locked at several, for different markers, joined with ", "."""
    versions: dict[str, list[str]] = {}
    for package in tomllib.loads(lock).get("package", []):
        # "?" for a package without a version, so that the summary is printed in any case
        versions.setdefault(package["name"], []).append(package.get("version", "?"))
    return {name: ", ".join(found) for name, found in versions.items()}


def lock_changes(old: Mapping[str, str], new: Mapping[str, str]) -> list[str]:
    """The packages that enter, change in or leave app/uv.lock, one line each, by name."""
    lines = []
    for name in sorted(old.keys() | new.keys()):
        if name not in old:
            lines.append(f"  add     {name} {new[name]}")
        elif name not in new:
            lines.append(f"  remove  {name} {old[name]}")
        elif old[name] != new[name]:
            lines.append(f"  update  {name} {old[name]} -> {new[name]}")
    return lines


def stranded(pyproject: str, old: Mapping[str, str], new: Mapping[str, str]) -> list[str]:
    """The entries of fs-packages under [tool.fsbpyr] whose package leaves the lock, OLD to NEW;
    fsbpyr refuses to build with them. An entry names a module, so it matches by its first part,
    which works where the module and the package have one name, as ttp has."""
    leaving = {canonicalize_name(name) for name in old} - {canonicalize_name(name) for name in new}
    entries = tomllib.loads(pyproject).get("tool", {}).get("fsbpyr", {}).get("fs-packages", [])
    return [entry for entry in entries if canonicalize_name(entry.partition(".")[0]) in leaving]


def wrapped(text: str) -> list[str]:
    """An entry of CHANGELOG.md as its lines, wrapped as the file is; a name is never broken."""
    return textwrap.wrap(
        text,
        width=CHANGELOG_WIDTH,
        initial_indent="- ",
        subsequent_indent="  ",
        break_long_words=False,
        break_on_hyphens=False,
    )


def python_libraries(names: Sequence[str]) -> str:
    """The words that name the libraries NAMES: Python library a, Python libraries a and b."""
    return f"Python {'library' if len(names) == 1 else 'libraries'} {listing(names)}"


def first_names(names: Iterable[str]) -> list[str]:
    """NAMES without a later one of the same canonical name, as the first one is written."""
    found: dict[str, str] = {}
    for name in names:
        found.setdefault(canonicalize_name(name), name)
    return list(found.values())


def new_libraries(requirements: Sequence[Requirement], old: Set[str], new: Set[str]) -> str:
    """The end of an entry that names the libraries of REQUIREMENTS, in their order, whose
    canonical name is in the new lock, NEW, and not in the old one, OLD; empty for none."""
    names = [requirement.name for requirement in requirements]
    entering = [name for name in names if canonicalize_name(name) in new - old]
    if not entering:
        return ""
    return f", with the {python_libraries(first_names(entering))} from its `requirements.txt`"


def added_text(entry: Entry, libraries: str) -> str:
    """The entry of a collection added, ending in LIBRARIES."""
    if entry.requirers is None:
        return (
            f"The collection {entry.name} {entry.version}, packed into the executable{libraries}."
        )
    verb = "requires" if len(entry.requirers) == 1 else "require"
    which = f"which {listing(entry.requirers)} {verb}"
    return f"The collection {entry.name} {entry.version}, {which}{libraries}."


def removed_libraries(
    old_extra: Sequence[str],
    requirements: Mapping[str, Sequence[Requirement]],
    new_locked: Mapping[str, str],
) -> list[str]:
    """The libraries of the old extra that neither the new extra nor the new lock has. One that
    stays in the lock for another reason, such as "dependencies", is not removed."""
    extra = {canonicalize_name(r.name) for listed in requirements.values() for r in listed}
    kept = extra | {canonicalize_name(name) for name in new_locked}
    names = [Requirement(line).name for line in old_extra]
    return first_names(name for name in names if canonicalize_name(name) not in kept)


def changelog_entries(
    listed: Sequence[Entry],
    final: Sequence[Entry],
    requirements: Mapping[str, Sequence[Requirement]],
    old_extra: Sequence[str],
    old_locked: Mapping[str, str],
    new_locked: Mapping[str, str],
) -> dict[str, list[str]]:
    """The entries of CHANGELOG.md, as wrapped lines by heading, for the change from LISTED to
    FINAL. REQUIREMENTS are those of the final collections, which make the new extra."""
    before = {entry.name: entry for entry in listed}
    old = {canonicalize_name(name) for name in old_locked}
    new = {canonicalize_name(name) for name in new_locked}
    ends = {
        entry.name: new_libraries(requirements.get(entry.name, []), old, new) for entry in final
    }
    added = [added_text(entry, ends[entry.name]) for entry in final if entry.name not in before]
    changed = [
        f"The collection {entry.name} {entry.version}, updated from {before[entry.name].version}"
        f"{ends[entry.name]}."
        for entry in final
        if entry.name in before and entry.version != before[entry.name].version
    ]
    kept = {entry.name for entry in final}
    removed = [
        f"The collection {entry.name} {entry.version}, no longer packed into the executable."
        for entry in listed
        if entry.name not in kept
    ]
    if gone := removed_libraries(old_extra, requirements, new_locked):
        removed.append(
            f"The {python_libraries(gone)}, which no packed collection requires any more."
        )
    texts = {"Added": added, "Changed": changed, "Removed": removed}
    return {
        heading: [line for text in entries for line in wrapped(text)]
        for heading, entries in texts.items()
        if entries
    }


UNRELEASED = "## [Unreleased]"
# The headings of a release in Keep a Changelog, in their order
HEADINGS = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")
# A link reference of Markdown, such as "[Unreleased]: https://...", which ends a section
LINK_REFERENCE = re.compile(r"\[[^\]]+\]: \S")


@dataclass(frozen=True)
class Part:
    """A part of the section "## [Unreleased]": a "### " heading, empty for the text before the
    first one, and its body without the blank lines around it."""

    heading: str
    body: tuple[str, ...]


def trimmed(lines: Sequence[str]) -> tuple[str, ...]:
    """LINES without the blank lines before and after them."""
    text = "\n".join(lines).strip("\n")
    return tuple(text.split("\n")) if text else ()


def parts_of(lines: Sequence[str]) -> list[Part]:
    """The LINES of a section, as its parts."""
    parts: list[Part] = []
    heading, body = "", []
    for line in lines:
        if line.startswith("### "):
            parts.append(Part(heading, trimmed(body)))
            heading, body = line, []
        else:
            body.append(line)
    return [*parts, Part(heading, trimmed(body))]


def with_heading(parts: Sequence[Part], name: str, entries: Sequence[str]) -> list[Part]:
    """PARTS with ENTRIES at the end of the heading NAME, which is made before the first heading
    that follows it in Keep a Changelog when it is missing, else at the end."""
    heading = f"### {name}"
    index = next((i for i, part in enumerate(parts) if part.heading == heading), None)
    if index is None:
        later = {f"### {other}" for other in HEADINGS[HEADINGS.index(name) + 1 :]}
        at = next((i for i, part in enumerate(parts) if part.heading in later), len(parts))
        return [*parts[:at], Part(heading, tuple(entries)), *parts[at:]]
    found = parts[index]
    return [*parts[:index], Part(heading, (*found.body, *entries)), *parts[index + 1 :]]


def section_lines(parts: Sequence[Part]) -> list[str]:
    """The lines of a section, with one blank line before each heading and each body."""
    lines: list[str] = []
    for part in parts:
        lines += ["", part.heading] if part.heading else []
        lines += ["", *part.body] if part.body else []
    return lines


def with_entries(changelog: str, entries: Mapping[str, Sequence[str]]) -> str:
    """The text of CHANGELOG.md with ENTRIES, lines by heading, at the end of that heading under
    "## [Unreleased]". The section ends at the next "## " heading or a link reference."""
    lines = changelog.removesuffix("\n").split("\n")
    if UNRELEASED not in lines:
        raise Failure(f'CHANGELOG.md has no "{UNRELEASED}"')
    start = lines.index(UNRELEASED) + 1
    ends = (i for i in range(start, len(lines)) if lines[i].startswith("## "))
    references = (i for i in range(start, len(lines)) if LINK_REFERENCE.match(lines[i]))
    end = min(next(ends, len(lines)), next(references, len(lines)))
    parts = parts_of(lines[start:end])
    for name in HEADINGS:
        if entries.get(name):
            parts = with_heading(parts, name, entries[name])
    rest = ["", *lines[end:]] if end < len(lines) else []
    return "\n".join([*lines[:start], *section_lines(parts), *rest]) + "\n"


# A line with its newline, or the last one without it, so that the diff shows a newline added
LINE = re.compile(r".*\n|.+\Z")
NO_NEWLINE = "\\ No newline at end of file"


def diff_parts(line: str) -> list[str]:
    """A line of a diff without its newline; a line that has none is followed by diff's mark."""
    return [line[:-1]] if line.endswith("\n") else [line, NO_NEWLINE]


def diff(path: str, old: str, new: str) -> list[str]:
    """The unified diff of the file PATH from OLD to NEW, with two lines of context and no dates;
    empty when the text is the same."""
    lines = difflib.unified_diff(LINE.findall(old), LINE.findall(new), path, path, n=2)
    return [part for line in lines for part in diff_parts(line)]
