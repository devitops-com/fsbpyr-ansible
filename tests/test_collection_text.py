"""collection_text.py, the text of the files that collection.py edits: every case of the forms it
reads and writes, without files, tools or network. The repository's own files are only read."""

import difflib
import json
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path

import pytest
from packaging.requirements import Requirement

import collection_text
from collection_text import Entry, Failure, Manifest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize("name", ["ansible.utils", "community.library_inventory_filtering_v1"])
def test_a_collection_name_is_namespace_dot_collection(name: str) -> None:
    assert collection_text.NAME_PATTERN.fullmatch(name)


@pytest.mark.parametrize("name", ["Ansible.Utils", "a.b.c", "a"])
def test_other_names_are_refused(name: str) -> None:
    assert not collection_text.NAME_PATTERN.fullmatch(name)


@pytest.mark.parametrize("version", ["6.1.0", "7.0.0-beta.1"])
def test_a_version_is_exact(version: str) -> None:
    assert collection_text.VERSION_PATTERN.fullmatch(version)


@pytest.mark.parametrize("version", ["1.2", ">=1.0.0"])
def test_a_range_or_a_short_version_is_refused(version: str) -> None:
    assert not collection_text.VERSION_PATTERN.fullmatch(version)


@pytest.mark.parametrize(
    ("names", "text"), [(["a"], "a"), (["a", "b"], "a and b"), (["a", "b", "c"], "a, b and c")]
)
def test_listing_joins_names_as_a_sentence_does(names: list[str], text: str) -> None:
    assert collection_text.listing(names) == text


HEAD_ENTRIES = [
    Entry("ansible.posix", "2.2.2"),
    Entry("community.crypto", "3.7.0"),
    Entry("community.docker", "5.4.2"),
    Entry("community.general", "14.1.0"),
    Entry(
        "community.library_inventory_filtering_v1",
        "1.1.5",
        ("community.docker", "community.general"),
    ),
    Entry("ansible.utils", "6.1.1"),
]


def test_read_collections_reads_the_six_entries(collections_yml: str) -> None:
    assert collection_text.read_collections(collections_yml) == HEAD_ENTRIES


@pytest.mark.parametrize(
    ("text", "entries"),
    [
        ("collections:\n  - name: a.b\n    version: 1.0.0", [Entry("a.b", "1.0.0")]),
        (
            "collections:\n  - name: a.b\n    version: 1.0.0\n\n  # the next one\n\n"
            "  - name: c.d\n    version: 2.0.0\n",
            [Entry("a.b", "1.0.0"), Entry("c.d", "2.0.0")],
        ),
        (
            "collections:\n  # required by a.b, because it said so\n  - name: c.d\n"
            "    version: 2.0.0\n",
            [Entry("c.d", "2.0.0")],
        ),
        (
            "collections:\n  # required by a.b, c.d and e.f; listed so that its version is pinned\n"
            "  - name: g.h\n    version: 7.0.0-beta.1\n",
            [Entry("g.h", "7.0.0-beta.1", ("a.b", "c.d", "e.f"))],
        ),
        (
            "# a marker that is not directly above its entry is a comment\ncollections:\n"
            "  # required by a.b; listed so that its version is pinned\n\n"
            "  - name: c.d\n    version: 2.0.0\n",
            [Entry("c.d", "2.0.0")],
        ),
        (
            "collections:\n"
            "  # required by the site playbook; listed so that its version is pinned\n"
            "  - name: c.d\n    version: 2.0.0\n",
            [Entry("c.d", "2.0.0")],
        ),
    ],
    ids=[
        "no final newline",
        "comment and blank lines",
        "another comment",
        "marker",
        "apart",
        "no collection named",
    ],
)
def test_read_collections_accepts_the_form_it_writes(text: str, entries: list[Entry]) -> None:
    assert collection_text.read_collections(text) == entries


@pytest.mark.parametrize(
    "text",
    [
        "collections:\n  - a.b\n",
        "collections:\n  - name: a.b\n    version: 1.0.0\nroles:\n  - name: x.y\n",
        "collections:\n  - {name: a.b, version: 1.0.0}\n",
        "collections:\n  - name: 'a.b'\n    version: 1.0.0\n",
        'collections:\n  - name: a.b\n    version: "1.0.0"\n',
        "collections:\n  - name: a.b\n    version: >=1.0.0\n",
        "collections:\n  - name: a.b\n",
        "collections:\n  - name: a.b\n  - name: c.d\n    version: 1.0.0\n",
        "collections:\n  - version: 1.0.0\n    name: a.b\n",
        "collections:\n  - name: a.b\n    version: 1.0.0\n    source: https://galaxy.example\n",
        "collections:\n    - name: a.b\n      version: 1.0.0\n",
        "collections: []\n",
        "collections:\n",
        "- name: a.b\n  version: 1.0.0\n",
        "collections:\n  - name: a.b\n    version: 1.0.0\n  - name: a.b\n    version: 2.0.0\n",
        "collections:\n  - name: A.b\n    version: 1.0.0\n",
        "collections:\n\t- name: a.b\n\t  version: 1.0.0\n",
        "collections:\n  - name: a.b\n    version: 1.0.0\n\t# a comment\n",
        "collections:\n  - name: a.b  # a comment\n    version: 1.0.0\n",
        "roles: []\ncollections:\n  - name: a.b\n    version: 1.0.0\n",
        "collections:\n  - name: 1.5\n    version: 1.0.0\n",
        "# \x07\ncollections:\n  - name: a.b\n    version: 1.0.0\n",
        "",
    ],
    ids=[
        "plain string",
        "roles after the list",
        "flow style",
        "quoted name",
        "quoted version",
        "range",
        "no version line",
        "no version before the next",
        "version before name",
        "source",
        "four spaces",
        "empty flow list",
        "no entry",
        "top-level list",
        "name twice",
        "capital letter",
        "tab",
        "tab before a comment",
        "comment after the name",
        "a key before",
        "a name that YAML reads as a number",
        "a character that YAML refuses",
        "empty file",
    ],
)
def test_read_collections_refuses_every_other_form_in_one_line(text: str) -> None:
    with pytest.raises(Failure) as failure:
        collection_text.read_collections(text)
    assert str(failure.value).startswith("collections.yml")
    assert "\n" not in str(failure.value)


def test_a_refusal_names_the_line_and_the_form() -> None:
    text = "collections:\n  - name: a.b\n    version: 1.0.0\nroles:\n"
    with pytest.raises(Failure, match=r"^collections.yml, line 4: 'roles:' .*  - name: "):
        collection_text.read_collections(text)


def test_a_refusal_that_no_line_explains_names_the_form() -> None:
    text = "collections:\n  - name: 1.5\n    version: 1.0.0\n"
    message = '^collections.yml is not in the form this tool edits: the line "collections:", then'
    with pytest.raises(Failure, match=message):
        collection_text.read_collections(text)


def test_a_name_listed_twice_is_named_with_its_second_line() -> None:
    text = "collections:\n  - name: a.b\n    version: 1.0.0\n  - name: a.b\n    version: 2.0.0\n"
    with pytest.raises(Failure, match=r"^collections.yml, line 4: lists a.b again$"):
        collection_text.read_collections(text)


def test_with_collections_of_its_own_entries_is_the_same_text(collections_yml: str) -> None:
    for text in (collections_yml, (ROOT / "collections.yml").read_text(encoding="utf-8")):
        assert (
            collection_text.with_collections(text, collection_text.read_collections(text)) == text
        )


def test_with_collections_replaces_a_version_in_place(collections_yml: str) -> None:
    wanted = [Entry("ansible.posix", "2.3.0"), *HEAD_ENTRIES[1:]]
    changed = collections_yml.replace("version: 2.2.2\n", "version: 2.3.0\n")
    assert collection_text.with_collections(collections_yml, wanted) == changed


def test_with_collections_deletes_an_entry_with_its_marker(collections_yml: str) -> None:
    wanted = [entry for entry in HEAD_ENTRIES if entry.requirers is None]
    deleted = (
        "  # required by community.docker and community.general; listed so that its version is"
        " pinned\n  - name: community.library_inventory_filtering_v1\n    version: 1.1.5\n"
    )
    assert deleted in collections_yml
    changed = collections_yml.replace(deleted, "")
    assert collection_text.with_collections(collections_yml, wanted) == changed


def test_with_collections_appends_new_entries_with_their_markers(collections_yml: str) -> None:
    wanted = [*HEAD_ENTRIES, Entry("x.y", "1.0.0"), Entry("z.w", "2.0.0", ("a.b", "x.y"))]
    assert collection_text.with_collections(collections_yml, wanted) == collections_yml + (
        "  - name: x.y\n    version: 1.0.0\n"
        "  # required by a.b and x.y; listed so that its version is pinned\n"
        "  - name: z.w\n    version: 2.0.0\n"
    )


def test_with_collections_rewrites_a_marker(collections_yml: str) -> None:
    filtering = Entry("community.library_inventory_filtering_v1", "1.1.5", ("community.general",))
    wanted = [*HEAD_ENTRIES[:4], filtering, HEAD_ENTRIES[5]]
    changed = collections_yml.replace(
        "required by community.docker and community.general;", "required by community.general;"
    )
    assert collection_text.with_collections(collections_yml, wanted) == changed


def test_with_collections_keeps_the_other_comments() -> None:
    text = (
        "# top\ncollections:\n  # first\n  - name: a.b\n    version: 1.0.0\n\n"
        "  # second\n  - name: c.d\n    version: 2.0.0\n# end"
    )
    assert collection_text.with_collections(text, [Entry("c.d", "2.1.0")]) == (
        "# top\ncollections:\n  # first\n\n  # second\n  - name: c.d\n    version: 2.1.0\n# end\n"
    )


def test_a_comment_in_the_form_of_a_marker_that_names_no_collection_stays() -> None:
    comment = "  # required by the site playbook; listed so that its version is pinned\n"
    text = f"collections:\n  - name: a.b\n    version: 1.0.0\n{comment}  - name: c.d\n"
    text += "    version: 2.0.0\n"
    assert collection_text.with_collections(text, [Entry("a.b", "1.0.0")]) == (
        f"collections:\n  - name: a.b\n    version: 1.0.0\n{comment}"
    )


def test_with_collections_refuses_a_text_in_another_form() -> None:
    with pytest.raises(Failure):
        collection_text.with_collections("collections: []\n", [Entry("a.b", "1.0.0")])


FILTERING = "community.library_inventory_filtering_v1"


def test_sum_paths_are_the_files_json_and_the_manifest_json_of_a_collection() -> None:
    assert collection_text.sum_paths(FILTERING) == (
        "community/library_inventory_filtering_v1/FILES.json",
        "community/library_inventory_filtering_v1/MANIFEST.json",
    )


# The sums of two collections, in the order of their paths, and their lines in collections.sha256
SUMS = {
    "ansible/posix/FILES.json": "0" * 64,
    "ansible/posix/MANIFEST.json": "1" * 64,
    "community/library_inventory_filtering_v1/FILES.json": "a" * 64,
    "community/library_inventory_filtering_v1/MANIFEST.json": "f" * 64,
}
SUMS_TEXT = "".join(f"{sum_}  {path}\n" for path, sum_ in SUMS.items())
SUMS_NAMES = ["ansible.posix", FILTERING]


def test_sums_text_writes_a_line_of_sha256sum_per_file_in_the_order_of_the_paths() -> None:
    assert collection_text.sums_text(dict(reversed(SUMS.items()))) == SUMS_TEXT


def test_read_sums_reads_what_sums_text_writes() -> None:
    assert collection_text.read_sums(SUMS_TEXT, SUMS_NAMES) == SUMS


def test_the_record_of_the_six_collections_reads_and_writes_back(
    collections_sha256: str, collections_yml: str
) -> None:
    for record, listing in (
        (collections_sha256, collections_yml),
        ((ROOT / "collections.sha256").read_text(), (ROOT / "collections.yml").read_text()),
    ):
        names = [entry.name for entry in collection_text.read_collections(listing)]
        assert collection_text.sums_text(collection_text.read_sums(record, names)) == record


@pytest.mark.parametrize(
    "line",
    [
        "0" * 63 + "  ansible/utils/FILES.json",
        "A" * 64 + "  ansible/utils/FILES.json",
        "0" * 64 + " ansible/utils/FILES.json",
        "0" * 64 + "  ansible/utils/plugins/FILES.json",
        "0" * 64 + "  ansible/utils/GALAXY.yml",
        "0" * 64 + "  ansible/utils/FILES.json\r",
        "# a comment",
        "",
    ],
    ids=[
        "a short sum",
        "capitals",
        "one space",
        "a deeper path",
        "another file",
        "a carriage return",
        "a comment",
        "a blank line",
    ],
)
def test_read_sums_refuses_a_line_that_is_no_line_of_sha256sum_for_the_two_files(
    line: str,
) -> None:
    message = f"collections.sha256: {line!r} is no line of sha256sum for a FILES.json or a"
    with pytest.raises(Failure, match=f"^{re.escape(message)} MANIFEST.json$"):
        collection_text.read_sums(SUMS_TEXT + line + "\n", SUMS_NAMES)


DIFFERS = "collections.sha256 does not record the collections of collections.yml: "


@pytest.mark.parametrize(
    ("text", "names", "message"),
    [
        (SUMS_TEXT, [*SUMS_NAMES, "ansible.utils"], "lines missing for ansible.utils"),
        (
            SUMS_TEXT.replace("0" * 64 + "  ansible/posix/FILES.json\n", ""),
            SUMS_NAMES,
            "lines missing for ansible.posix",
        ),
        (
            SUMS_TEXT,
            ["ansible.posix"],
            f"lines for {FILTERING}, which collections.yml does not list",
        ),
        (
            SUMS_TEXT,
            ["ansible.posix", "ansible.utils"],
            f"lines missing for ansible.utils; lines for {FILTERING}, which collections.yml"
            " does not list",
        ),
        ("", ["ansible.posix"], "lines missing for ansible.posix"),
    ],
    ids=["a collection without lines", "one line less", "an unlisted one", "both", "empty"],
)
def test_read_sums_wants_the_two_lines_of_each_listed_collection_and_no_other(
    text: str, names: list[str], message: str
) -> None:
    with pytest.raises(Failure, match=f"^{re.escape(DIFFERS + message)}$"):
        collection_text.read_sums(text, names)


def test_read_sums_refuses_a_path_recorded_twice() -> None:
    line = "1" * 64 + "  ansible/posix/MANIFEST.json\n"
    message = "collections.sha256 records ansible/posix/MANIFEST.json twice"
    with pytest.raises(Failure, match=f"^{re.escape(message)}$"):
        collection_text.read_sums(SUMS_TEXT + line, SUMS_NAMES)


def test_changed_content_names_the_collections_with_a_sum_that_differs() -> None:
    fetched = SUMS | {f"{FILTERING.replace('.', '/')}/MANIFEST.json": "e" * 64}
    assert collection_text.changed_content(SUMS, fetched, SUMS_NAMES) == [FILTERING]
    assert collection_text.changed_content(SUMS, SUMS, SUMS_NAMES) == []


@pytest.mark.parametrize(
    ("operation", "name", "message"),
    [
        ("add", "ansible.posix", 'collections.yml already lists ansible.posix; use "update"'),
        ("update", "x.y", "collections.yml does not list x.y"),
        ("remove", "x.y", "collections.yml does not list x.y"),
    ],
)
def test_check_request_refuses_what_cannot_be_done(operation: str, name: str, message: str) -> None:
    with pytest.raises(Failure, match=f"^{re.escape(message)}"):
        collection_text.check_request(operation, name, HEAD_ENTRIES)


@pytest.mark.parametrize(
    ("operation", "name"),
    [("add", "x.y"), ("update", "ansible.posix"), ("remove", "ansible.posix")],
)
def test_check_request_lets_the_others_pass(operation: str, name: str) -> None:
    collection_text.check_request(operation, name, HEAD_ENTRIES)


Served = Mapping[str, tuple[str, tuple[str, ...]]]


def manifests(served: Served, changes: Served | None = None) -> dict[str, Manifest]:
    """The manifests of what Galaxy SERVED, with CHANGES added or in place."""
    both = {**served, **(changes or {})}
    return {name: Manifest(version, frozenset(needs)) for name, (version, needs) in both.items()}


def test_add_of_one_that_requires_a_listed_collection_appends_it_alone(galaxy: Served) -> None:
    fetched = manifests(galaxy, {"ansible.netcommon": ("8.8.1", ("ansible.utils",))})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "add", "ansible.netcommon")
    assert final == [*HEAD_ENTRIES, Entry("ansible.netcommon", "8.8.1")]


def test_add_of_one_that_requires_an_unlisted_collection_appends_both(galaxy: Served) -> None:
    fetched = manifests(galaxy, {"x.y": ("1.0.0", ("z.w",)), "z.w": ("2.0.0", ())})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "add", "x.y")
    assert final == [*HEAD_ENTRIES, Entry("x.y", "1.0.0"), Entry("z.w", "2.0.0", ("x.y",))]


def test_a_fetched_collection_that_nothing_requires_is_not_listed(galaxy: Served) -> None:
    fetched = manifests(galaxy, {"x.y": ("1.0.0", ()), "s.s": ("1.0.0", ())})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "add", "x.y")
    assert final == [*HEAD_ENTRIES, Entry("x.y", "1.0.0")]


def test_update_changes_one_version(galaxy: Served) -> None:
    fetched = manifests(galaxy, {"community.general": ("14.2.0", (FILTERING,))})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "update", "community.general")
    assert final == [*HEAD_ENTRIES[:3], Entry("community.general", "14.2.0"), *HEAD_ENTRIES[4:]]


def test_update_of_a_marked_entry_keeps_its_marker(galaxy: Served) -> None:
    fetched = manifests(galaxy, {FILTERING: ("1.2.0", ())})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "update", FILTERING)
    assert final[4] == Entry(FILTERING, "1.2.0", ("community.docker", "community.general"))


def test_update_to_a_release_without_the_requirement_rewrites_the_marker(galaxy: Served) -> None:
    fetched = manifests(galaxy, {"community.general": ("15.0.0", ())})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "update", "community.general")
    assert final == [
        *HEAD_ENTRIES[:3],
        Entry("community.general", "15.0.0"),
        Entry(FILTERING, "1.1.5", ("community.docker",)),
        HEAD_ENTRIES[5],
    ]


def test_remove_rewrites_the_marker_of_what_it_required(galaxy: Served) -> None:
    final = collection_text.plan_collections(
        HEAD_ENTRIES, manifests(galaxy), "remove", "community.docker"
    )
    assert final == [
        *HEAD_ENTRIES[:2],
        HEAD_ENTRIES[3],
        Entry(FILTERING, "1.1.5", ("community.general",)),
        HEAD_ENTRIES[5],
    ]


def test_remove_takes_what_nothing_else_requires_with_it(galaxy: Served) -> None:
    fetched = manifests(galaxy, {"community.general": ("14.1.0", ())})
    final = collection_text.plan_collections(HEAD_ENTRIES, fetched, "remove", "community.docker")
    assert final == [*HEAD_ENTRIES[:2], HEAD_ENTRIES[3], HEAD_ENTRIES[5]]


def test_remove_of_a_collection_that_nothing_requires_takes_only_it(galaxy: Served) -> None:
    final = collection_text.plan_collections(
        HEAD_ENTRIES, manifests(galaxy), "remove", "ansible.utils"
    )
    assert final == HEAD_ENTRIES[:5]


def test_remove_of_a_required_collection_is_refused(galaxy: Served) -> None:
    message = f"^{FILTERING} is required by community.docker and community.general$"
    with pytest.raises(Failure, match=message):
        collection_text.plan_collections(HEAD_ENTRIES, manifests(galaxy), "remove", FILTERING)


def test_remove_takes_a_chain_of_two_orphans() -> None:
    listed = [
        Entry("k.k", "1.0.0"),
        Entry("a.a", "1.0.0"),
        Entry("m.m", "1.0.0", ("a.a",)),
        Entry("n.n", "1.0.0", ("m.m",)),
    ]
    served = {"k.k": ("1.0.0", ()), "a.a": ("1.0.0", ("m.m",)), "m.m": ("1.0.0", ("n.n",))}
    fetched = manifests({**served, "n.n": ("1.0.0", ())})
    assert collection_text.plan_collections(listed, fetched, "remove", "a.a") == listed[:1]


def test_an_entry_of_the_maintainer_that_nothing_requires_stays() -> None:
    listed = [Entry("x.x", "1.0.0"), Entry("y.y", "1.0.0")]
    fetched = manifests({"x.x": ("1.0.0", ("y.y",)), "y.y": ("1.0.0", ())})
    assert collection_text.plan_collections(listed, fetched, "remove", "x.x") == listed[1:]


def test_an_orphan_that_requires_the_removed_collection_does_not_stop_it() -> None:
    listed = [Entry("k.k", "1.0.0"), Entry("x.x", "1.0.0"), Entry("m.m", "1.0.0", ("x.x",))]
    served = {"k.k": ("1.0.0", ()), "x.x": ("1.0.0", ("m.m",)), "m.m": ("1.0.0", ("x.x",))}
    assert (
        collection_text.plan_collections(listed, manifests(served), "remove", "x.x") == listed[:1]
    )


@pytest.mark.parametrize(
    "listed",
    [[Entry("x.x", "1.0.0")], [Entry("x.x", "1.0.0"), Entry("m.m", "1.0.0", ("x.x",))]],
    ids=["the only entry", "with the orphan it leaves"],
)
def test_a_removal_that_would_leave_no_collection_is_refused(listed: list[Entry]) -> None:
    # read_collections refuses a collections.yml without an entry, so the tool would not run again
    served = {"x.x": ("1.0.0", ("m.m",)), "m.m": ("1.0.0", ())}
    with pytest.raises(Failure, match=r"^collections.yml would list no collection without x.x$"):
        collection_text.plan_collections(listed, manifests(served), "remove", "x.x")


@pytest.mark.parametrize(
    ("operation", "name", "changes", "left_out", "message"),
    [
        ("add", "q.missing", {}, "", "ansible-galaxy did not fetch q.missing"),
        ("add", "x.y", {"x.y": ("1.0.0", ())}, "ansible.posix", "did not fetch ansible.posix"),
        (
            "add",
            "x.y",
            {"x.y": ("1.0.0", ()), "ansible.posix": ("2.3.0", ())},
            "",
            "ansible-galaxy fetched ansible.posix 2.3.0, collections.yml pins 2.2.2",
        ),
        ("update", "ansible.utils", {}, "ansible.utils", "did not fetch ansible.utils"),
    ],
    ids=["named not fetched", "listed not fetched", "listed at another version", "updated"],
)
def test_plan_collections_wants_the_fetch_that_was_asked_for(
    galaxy: Served, operation: str, name: str, changes: Served, left_out: str, message: str
) -> None:
    fetched = {key: value for key, value in manifests(galaxy, changes).items() if key != left_out}
    with pytest.raises(Failure, match=message):
        collection_text.plan_collections(HEAD_ENTRIES, fetched, operation, name)


def requirements_of(text: str) -> list[str]:
    """What the lines of a requirements.txt give: a requirement as text, or why it is skipped."""
    parsed = map(collection_text.parse_requirement, collection_text.logical_lines(text))
    return [str(requirement) for requirement in parsed]


@pytest.mark.parametrize(
    ("text", "requirements"),
    [
        (
            "foo==1.0 \\\n    --hash=sha256:aaaa\nbar==2 --hash=sha256:bbbb\n",
            ["foo==1.0", "bar==2"],
        ),
        ("foo>=1,\\\n<2\n", ["foo<2,>=1"]),
        ("# the parser \\\nfoo==1\n  # another \\\nbar\n", ["foo==1", "bar"]),
        ("foo \\\n# a comment \\\nbar\nbaz \\", ["foo", "bar", "baz"]),
        ("\ufefffoo\r\nbar\r\n", ["foo", "bar"]),
        (
            "# the parsers\n\nfoo  # for the parser\n   \nbaz @ https://example.com/b.whl#x\n",
            [
                "foo",
                "a URL",
            ],
        ),
        ("-r other.txt\n-e .\n--index-url https://example.com\n", ["an option line"] * 3),
        ("ansible-core>=2.15\nAnsible_Core\nansible\nansible-base\n", ["Ansible itself"] * 4),
        ("foo >=\nfoo\x07bar\n", ["not a plain requirement"] * 2),
        (
            'foo[bar,baz]>=1; python_version >= "3.8"\n',
            ['foo[bar,baz]>=1; python_version >= "3.8"'],
        ),
    ],
    ids=[
        "hashes",
        "continued",
        "a comment line with a backslash",
        "a comment line ends a continued line, and so does the end",
        "BOM and CRLF",
        "comments",
        "options",
        "Ansible itself",
        "broken",
        "extras and marker",
    ],
)
def test_requirements_txt_is_read_as_pip_reads_it(text: str, requirements: list[str]) -> None:
    assert requirements_of(text) == requirements


def test_parse_requirement_returns_the_requirement() -> None:
    requirement = collection_text.parse_requirement("netaddr>=0.10.1")
    assert isinstance(requirement, Requirement)
    assert (requirement.name, str(requirement.specifier)) == ("netaddr", ">=0.10.1")


def test_the_requirements_of_ansible_utils_are_its_five_lines(utils_requirements: str) -> None:
    assert requirements_of(utils_requirements) == utils_requirements.splitlines()


def test_libraries_names_the_collections_of_each_requirement() -> None:
    requirements = {
        "b.b": [Requirement("foo"), Requirement("bar>=1"), Requirement("foo")],
        "a.a": [Requirement("foo")],
    }
    assert collection_text.libraries(requirements) == {"foo": ["a.a", "b.b"], "bar>=1": ["b.b"]}


def test_libraries_keeps_two_specifiers_of_one_library_apart() -> None:
    requirements = {"a.a": [Requirement("netaddr>=0.10.1")], "b.b": [Requirement("netaddr>=0.9")]}
    assert collection_text.libraries(requirements) == {
        "netaddr>=0.10.1": ["a.a"],
        "netaddr>=0.9": ["b.b"],
    }


UTILS_BLOCK = """\
collections = [
    "jsonschema",  # ansible.utils
    "netaddr>=0.10.1",  # ansible.utils
    "textfsm",  # ansible.utils
    "ttp",  # ansible.utils
    "xmltodict",  # ansible.utils
]
"""
EXTRA_TABLE = (
    "[project.optional-dependencies]\n"
    "# Written by collection.py from the requirements.txt of the collections of collections.yml;"
    " each\n# line names the collections that require it. A library added by hand belongs in"
    ' "dependencies".\n' + UTILS_BLOCK
)
NOT_IN_FORM = '^app/pyproject.toml has no extra "collections" in the form this tool writes'


def utils_libraries(utils_requirements: str) -> dict[str, list[str]]:
    """The libraries of the extra when ansible.utils 6.1.1 is the only collection that names any."""
    lines = utils_requirements.splitlines()
    return collection_text.libraries({"ansible.utils": [Requirement(line) for line in lines]})


def test_with_libraries_of_the_libraries_of_ansible_utils_is_the_same_text(
    pyproject_toml: str, utils_requirements: str
) -> None:
    assert UTILS_BLOCK in pyproject_toml
    libraries = utils_libraries(utils_requirements)
    assert collection_text.with_libraries(pyproject_toml, libraries) == pyproject_toml


def test_the_repository_s_pyproject_is_in_the_form_that_the_tool_writes() -> None:
    text = (ROOT / "app/pyproject.toml").read_text(encoding="utf-8")
    written = re.findall(r'^    ("[^"]*"),  # (.+)$', text, re.MULTILINE)
    libraries = {json.loads(line): names.split(", ") for line, names in written}
    assert collection_text.with_libraries(text, libraries) == text


def test_with_libraries_writes_one_line_per_requirement_by_name(pyproject_toml: str) -> None:
    libraries = {
        "foo>=1": ["a.a"],
        "netaddr>=0.9": ["c.c"],
        "Bar": ["b.b", "a.a"],
        "netaddr>=0.10.1": ["a.a"],
        "PyYAML": ["b.b"],
    }
    # by the canonical name, pyyaml, which as text, PyYAML, would come first
    block = (
        'collections = [\n    "Bar",  # a.a, b.b\n    "foo>=1",  # a.a\n'
        '    "netaddr>=0.10.1",  # a.a\n    "netaddr>=0.9",  # c.c\n    "PyYAML",  # b.b\n]\n'
    )
    changed = pyproject_toml.replace(UTILS_BLOCK, block)
    assert collection_text.with_libraries(pyproject_toml, libraries) == changed


def test_with_libraries_writes_an_empty_extra_and_back(
    pyproject_toml: str, utils_requirements: str
) -> None:
    empty = collection_text.with_libraries(pyproject_toml, {})
    assert empty == pyproject_toml.replace(UTILS_BLOCK, "collections = []\n")
    libraries = utils_libraries(utils_requirements)
    assert collection_text.with_libraries(empty, libraries) == pyproject_toml


def test_a_requirement_with_quotes_reads_back_equal(pyproject_toml: str) -> None:
    lines = [
        'foo; python_version >= "3.8"',
        str(Requirement("bar; platform_release == 'a\"b'")),
        'baz; platform_release == "\U0001f600"',
    ]
    changed = collection_text.with_libraries(pyproject_toml, {line: ["a.a"] for line in lines})
    extra = tomllib.loads(changed)["project"]["optional-dependencies"]["collections"]
    assert extra == sorted(lines)


# The dependencies of app/pyproject.toml before the migration, at HEAD f464fec
HEAD_DEPENDENCIES = "".join(
    f'    "{line}",\n'
    for line in [
        "ansible-core==2.22.1",
        "jsonschema>=4.26.0",
        "netaddr>=0.10.1",
        "requests>=2.34.2",
        "textfsm>=2.1.2",
        "ttp>=0.10.1",
        "xmltodict>=1.1.1",
    ]
)


@pytest.mark.parametrize(
    "replacements",
    [
        [
            ('    "ansible-core==2.22.1",\n    "requests>=2.34.2",\n', HEAD_DEPENDENCIES),
            (EXTRA_TABLE + "\n", ""),
            ('extras = ["collections"]\n', ""),
        ],
        [('extras = ["collections"]\n', 'extras = ["docs"]\n')],
        [('extras = ["collections"]\n', "")],
        [(UTILS_BLOCK, 'collections = ["jsonschema", "ttp"]\n')],
        [(UTILS_BLOCK, UTILS_BLOCK.replace("    ", "  "))],
        [(UTILS_BLOCK, "collections = [  ]\n")],
        [
            (EXTRA_TABLE, "[project.optional-dependencies]\n"),
            ("[tool.fsbpyr]\n", f"[tool.other]\n{UTILS_BLOCK}\n[tool.fsbpyr]\n"),
        ],
        [("[tool.fsbpyr]\n", "[tool.other]\ncollections = []\n\n[tool.fsbpyr]\n")],
        [("[project.scripts]\n", "[project.scripts\n")],
    ],
    ids=[
        "before the migration",
        "extras without collections",
        "no extras",
        "one line",
        "indented by two",
        "empty with blanks",
        "under another table",
        "two blocks",
        "not TOML",
    ],
)
def test_with_libraries_refuses_another_form(
    pyproject_toml: str, replacements: list[tuple[str, str]]
) -> None:
    text = pyproject_toml
    for old, new in replacements:
        assert old in text
        text = text.replace(old, new)
    with pytest.raises(Failure, match=NOT_IN_FORM):
        collection_text.with_libraries(text, {"ttp": ["ansible.utils"]})


def test_locked_gives_the_version_of_each_package() -> None:
    lock = (
        'version = 1\n\n[[package]]\nname = "a"\nversion = "1.0"\n\n'
        '[[package]]\nname = "b"\nversion = "2.0"\n\n[[package]]\nname = "b"\nversion = "3.0"\n'
    )
    assert collection_text.locked(lock) == {"a": "1.0", "b": "2.0, 3.0"}


def test_locked_reads_the_repository_s_lock() -> None:
    packages = collection_text.locked((ROOT / "app/uv.lock").read_text(encoding="utf-8"))
    assert packages["ansible-core"] == "2.22.1"


def test_lock_changes_has_one_line_per_package_that_changes() -> None:
    old = {"a": "1.0", "b": "2.0", "c": "1", "e": "2.0"}
    new = {"a": "1.1", "c": "1", "d": "4.0", "e": "2.0, 3.0"}
    assert collection_text.lock_changes(old, new) == [
        "  update  a 1.0 -> 1.1",
        "  remove  b 2.0",
        "  add     d 4.0",
        "  update  e 2.0 -> 2.0, 3.0",
    ]


def test_lock_changes_of_the_same_lock_is_empty() -> None:
    assert collection_text.lock_changes({"a": "1.0"}, {"a": "1.0"}) == []


LOCKED = {"ansible-core": "2.22.1", "fsbpyr-ansible": "0.1.0", "ttp": "0.10.1", "foo-bar": "1.0"}


def test_stranded_names_an_fs_package_that_leaves_the_lock(pyproject_toml: str) -> None:
    new = {name: version for name, version in LOCKED.items() if name != "ttp"}
    assert collection_text.stranded(pyproject_toml, LOCKED, new) == ["ttp"]


def test_stranded_is_empty_when_the_packages_stay(pyproject_toml: str) -> None:
    assert collection_text.stranded(pyproject_toml, LOCKED, LOCKED) == []


@pytest.mark.parametrize("entry", ["foo_bar.templates", "Foo_Bar"])
def test_an_fs_package_matches_by_its_first_part_and_canonical_name(
    pyproject_toml: str, entry: str
) -> None:
    text = pyproject_toml.replace('"ttp"]', f'"ttp", "{entry}"]')
    new = {name: version for name, version in LOCKED.items() if name != "foo-bar"}
    assert collection_text.stranded(text, LOCKED, new) == [entry]


UTILS_LINES = ["jsonschema", "textfsm", "ttp", "xmltodict", "netaddr>=0.10.1"]
UTILS_EXTRA = sorted(UTILS_LINES)  # as app/pyproject.toml lists them
OLD_LOCK = {
    "ansible-core": "2.22.1",
    "jsonschema": "4.26.0",
    "netaddr": "1.3.0",
    "requests": "2.34.2",
    "textfsm": "2.1.2",
    "ttp": "0.10.1",
    "xmltodict": "1.1.1",
}


def requirement_list(*lines: str) -> list[Requirement]:
    """The requirements of LINES, as a requirements.txt gives them."""
    return [Requirement(line) for line in lines]


def unwrapped(entries: dict[str, list[str]]) -> dict[str, list[str]]:
    """The entries by heading, each joined into one line without its "- "."""
    joined = {heading: "\n".join(lines).removeprefix("- ") for heading, lines in entries.items()}
    return {
        heading: [" ".join(entry.split()) for entry in text.split("\n- ")]
        for heading, text in joined.items()
    }


def entries_of(
    final: list[Entry],
    requirements: dict[str, list[Requirement]],
    new_lock: dict[str, str] | None = None,
) -> dict[str, list[str]]:
    """The CHANGELOG.md entries, unwrapped, when HEAD_ENTRIES with the libraries of ansible.utils
    in the extra become FINAL, and the lock becomes NEW_LOCK."""
    entries = collection_text.changelog_entries(
        HEAD_ENTRIES, final, requirements, UTILS_EXTRA, OLD_LOCK, new_lock or OLD_LOCK
    )
    assert all(len(line) <= 77 for lines in entries.values() for line in lines)
    return unwrapped(entries)


ADDED = "The collection x.y 1.0.0, packed into the executable"


@pytest.mark.parametrize(
    ("lines", "text"),
    [
        ([], f"{ADDED}."),
        (["foo>=1"], f"{ADDED}, with the Python library foo from its `requirements.txt`."),
        (
            ["foo>=1", "Bar"],
            f"{ADDED}, with the Python libraries foo and Bar from its `requirements.txt`.",
        ),
        (
            ["foo>=1", "Bar", "baz[x]; python_version >= '3.8'"],
            f"{ADDED}, with the Python libraries foo, Bar and baz from its `requirements.txt`.",
        ),
    ],
)
def test_an_added_entry_names_the_libraries_that_enter_the_lock(
    lines: list[str], text: str
) -> None:
    new_lock = OLD_LOCK | {"foo": "1.0", "bar": "2.0", "baz": "3.0"}
    final = [*HEAD_ENTRIES, Entry("x.y", "1.0.0")]
    assert entries_of(final, {"x.y": requirement_list(*lines)}, new_lock) == {"Added": [text]}


def test_a_library_already_locked_or_not_locked_or_named_twice_is_named_once_or_not() -> None:
    lines = ["requests>=2", "foo", "netaddr>=0.9", "gone", "foo<2"]
    new_lock = OLD_LOCK | {"foo": "1.0"}
    final = [*HEAD_ENTRIES, Entry("x.y", "1.0.0")]
    assert entries_of(final, {"x.y": requirement_list(*lines)}, new_lock) == {
        "Added": [f"{ADDED}, with the Python library foo from its `requirements.txt`."]
    }


@pytest.mark.parametrize(
    ("requirers", "which"),
    [(("x.y",), "which x.y requires"), (("a.a", "x.y"), "which a.a and x.y require")],
)
def test_an_entry_listed_for_others_names_them(requirers: tuple[str, ...], which: str) -> None:
    final = [*HEAD_ENTRIES, Entry("x.y", "1.0.0"), Entry("z.w", "2.0.0", requirers)]
    assert entries_of(final, {}) == {"Added": [f"{ADDED}.", f"The collection z.w 2.0.0, {which}."]}


def test_adding_ansible_utils_gives_the_entry_that_the_changelog_has(changelog_md: str) -> None:
    old_lock = {
        name: version for name, version in OLD_LOCK.items() if name in {"ansible-core", "requests"}
    }
    entries = collection_text.changelog_entries(
        HEAD_ENTRIES[:5],
        HEAD_ENTRIES,
        {"ansible.utils": requirement_list(*UTILS_LINES)},
        [],
        old_lock,
        OLD_LOCK,
    )
    assert entries == {"Added": changelog_md.splitlines()[-3:]}


def test_an_update_is_changed_and_its_dropped_library_removed() -> None:
    lines = ["jsonschema", "textfsm", "xmltodict", "netaddr>=0.10.1", "pyparsing"]
    new_lock = {name: version for name, version in OLD_LOCK.items() if name != "ttp"}
    final = [*HEAD_ENTRIES[:5], Entry("ansible.utils", "6.2.0")]
    requirements = {"ansible.utils": requirement_list(*lines)}
    assert entries_of(final, requirements, new_lock | {"pyparsing": "3.0"}) == {
        "Changed": [
            "The collection ansible.utils 6.2.0, updated from 6.1.1, with the Python library"
            " pyparsing from its `requirements.txt`."
        ],
        "Removed": ["The Python library ttp, which no packed collection requires any more."],
    }


def test_a_removal_names_the_orphan_too() -> None:
    final = [*HEAD_ENTRIES[:2], HEAD_ENTRIES[3], HEAD_ENTRIES[5]]
    requirements = {"ansible.utils": requirement_list(*UTILS_LINES)}
    entries = collection_text.changelog_entries(
        HEAD_ENTRIES, final, requirements, UTILS_EXTRA, OLD_LOCK, OLD_LOCK
    )
    assert entries == {
        "Removed": [
            "- The collection community.docker 5.4.2, no longer packed into the",
            "  executable.",
            "- The collection community.library_inventory_filtering_v1 1.1.5, no longer",
            "  packed into the executable.",
        ]
    }


@pytest.mark.parametrize(
    ("still_locked", "names"),
    [
        (set(), "libraries jsonschema, netaddr, textfsm, ttp and xmltodict"),
        ({"jsonschema", "netaddr"}, "libraries textfsm, ttp and xmltodict"),
        ({"jsonschema", "netaddr", "textfsm", "ttp"}, "library xmltodict"),
    ],
)
def test_the_libraries_that_leave_are_removed_in_one_entry(
    still_locked: set[str], names: str
) -> None:
    leaving = {"jsonschema", "netaddr", "textfsm", "ttp", "xmltodict"} - still_locked
    new_lock = {name: version for name, version in OLD_LOCK.items() if name not in leaving}
    assert entries_of(HEAD_ENTRIES[:5], {}, new_lock) == {
        "Removed": [
            "The collection ansible.utils 6.1.1, no longer packed into the executable.",
            f"The Python {names}, which no packed collection requires any more.",
        ]
    }


def test_a_library_that_stays_in_the_extra_is_not_removed() -> None:
    final = [*HEAD_ENTRIES, Entry("x.y", "1.0.0")]
    requirements = {"ansible.utils": requirement_list(*UTILS_LINES)}
    # as for a library whose marker no platform meets, which a lock might leave out
    new_lock = {name: version for name, version in OLD_LOCK.items() if name != "ttp"}
    assert entries_of(final, requirements, new_lock) == {"Added": [f"{ADDED}."]}


def test_a_name_longer_than_a_line_is_not_broken() -> None:
    long_name = "a" * 40 + "." + "b" * 40
    final = [
        *HEAD_ENTRIES,
        Entry(long_name, "1.0.0", ("community.library_inventory_filtering_v1",)),
    ]
    entries = collection_text.changelog_entries(HEAD_ENTRIES, final, {}, [], OLD_LOCK, OLD_LOCK)
    assert entries == {
        "Added": [
            "- The collection",
            f"  {long_name}",
            "  1.0.0, which community.library_inventory_filtering_v1 requires.",
        ]
    }


THREE = {"Added": ["- A1."], "Changed": ["- C1."], "Removed": ["- R1."]}
TWO = {"Added": ["- A1."], "Removed": ["- R1."]}
ONE = {"Added": ["- A1."]}


def test_with_entries_adds_three_headings_after_added(changelog_md: str) -> None:
    assert collection_text.with_entries(changelog_md, THREE) == (
        changelog_md + "- A1.\n\n### Changed\n\n- C1.\n\n### Removed\n\n- R1.\n"
    )


def test_the_repository_s_changelog_changes_only_by_the_added_lines() -> None:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert collection_text.with_entries(text, {}) == text
    old, new = text.splitlines(), collection_text.with_entries(text, THREE).splitlines()
    opcodes = difflib.SequenceMatcher(a=old, b=new, autojunk=False).get_opcodes()
    assert {tag for tag, *_ in opcodes} == {"equal", "insert"}
    inserted = {
        line for tag, _, _, start, end in opcodes if tag == "insert" for line in new[start:end]
    }
    assert inserted - {"", "### Added", "### Changed", "### Removed"} == {"- A1.", "- C1.", "- R1."}


@pytest.mark.parametrize(
    ("text", "entries", "changed"),
    [
        (
            "# Changelog\n\n## [Unreleased]\n## [0.1.0] - 2026-12-24\n\n### Added\n\n- X.\n",
            THREE,
            "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- A1.\n\n### Changed\n\n- C1.\n\n"
            "### Removed\n\n- R1.\n\n## [0.1.0] - 2026-12-24\n\n### Added\n\n- X.\n",
        ),
        (
            "## [Unreleased]\n\n### Changed\n\n- c.\n\n### Fixed\n\n- f.\n",
            TWO,
            "## [Unreleased]\n\n### Added\n\n- A1.\n\n### Changed\n\n- c.\n\n### Removed\n\n"
            "- R1.\n\n### Fixed\n\n- f.\n",
        ),
        (
            "## [Unreleased]\n\n### Added\n\n- a.\n\n[Unreleased]: https://example.org/compare\n",
            TWO,
            "## [Unreleased]\n\n### Added\n\n- a.\n- A1.\n\n### Removed\n\n- R1.\n\n"
            "[Unreleased]: https://example.org/compare\n",
        ),
        (
            "## [Unreleased]\n\n### Added\n\n- a.",
            ONE,
            "## [Unreleased]\n\n### Added\n\n- a.\n- A1.\n",
        ),
        (
            "## [Unreleased]\n\n### Added\n### Changed\n\n- c.\n",
            ONE,
            "## [Unreleased]\n\n### Added\n\n- A1.\n\n### Changed\n\n- c.\n",
        ),
        (
            "# Changelog\n\n## [Unreleased]\n",
            ONE,
            "# Changelog\n\n## [Unreleased]\n\n### Added\n\n- A1.\n",
        ),
        (
            "## [Unreleased]\n\nNot released yet.\n\n### Added\n\n- a.\n\n- b.\n",
            ONE,
            "## [Unreleased]\n\nNot released yet.\n\n### Added\n\n- a.\n\n- b.\n- A1.\n",
        ),
    ],
    ids=[
        "next release directly after",
        "only Changed and Fixed",
        "link reference at the end",
        "no final newline",
        "empty Added before another heading",
        "Unreleased last",
        "a paragraph and a blank line between entries",
    ],
)
def test_with_entries_puts_each_entry_at_the_end_of_its_heading(
    text: str, entries: dict[str, list[str]], changed: str
) -> None:
    assert collection_text.with_entries(text, entries) == changed


@pytest.mark.parametrize(
    "text",
    [
        "## [Unreleased]\n\n### Changed\n\n- c.\n\n### Fixed\n\n- f.\n",
        "## [Unreleased]\n\n### Added\n\n- a.\n\n[Unreleased]: https://example.org/compare\n",
        "# Changelog\n\n## [Unreleased]\n",
        "## [Unreleased]\n\nNot released yet.\n\n### Added\n\n- a.\n\n- b.\n",
        "## [Unreleased]\n\n### Added\n\n- a.\n\n## [0.1.0]\n\n### Added\n\n- X.\n",
    ],
)
def test_with_entries_of_no_entry_is_the_same_text(changelog_md: str, text: str) -> None:
    assert collection_text.with_entries(changelog_md, {}) == changelog_md
    assert collection_text.with_entries(text, {}) == text


def test_with_entries_wants_an_unreleased_section() -> None:
    with pytest.raises(Failure, match=r'^CHANGELOG.md has no "## \[Unreleased\]"$'):
        collection_text.with_entries("# Changelog\n\n## [0.1.0]\n\n### Added\n\n- X.\n", ONE)


def test_diff_of_an_unchanged_file_is_empty() -> None:
    assert collection_text.diff("collections.yml", "a\n", "a\n") == []


def test_diff_is_unified_with_two_lines_of_context() -> None:
    old, new = "a\nb\nc\nd\ne\nf\ng\n", "a\nb\nc\nD\ne\nf\ng\n"
    assert collection_text.diff("app/pyproject.toml", old, new) == [
        "--- app/pyproject.toml",
        "+++ app/pyproject.toml",
        "@@ -2,5 +2,5 @@",
        " b",
        " c",
        "-d",
        "+D",
        " e",
        " f",
    ]


def test_diff_shows_a_final_newline_that_is_added() -> None:
    assert collection_text.diff("collections.yml", "a\nb", "a\nb\n") == [
        "--- collections.yml",
        "+++ collections.yml",
        "@@ -1,2 +1,2 @@",
        " a",
        "-b",
        "\\ No newline at end of file",
        "+b",
    ]
