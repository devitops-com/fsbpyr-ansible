"""The pure functions of app/fsbpyr_ansible/version.py, the command fsbpyr-ansible-version. The
file is loaded by its path: importing the package would run its start-up code."""

import importlib.util
import json
import platform
import re
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

VERSION_PY = Path(__file__).resolve().parent.parent / "app/fsbpyr_ansible/version.py"
spec = importlib.util.spec_from_file_location("fsbpyr_ansible_version", VERSION_PY)
assert spec is not None and spec.loader is not None
version = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version)

COMMIT = "7da6168618081a88f9989b65914a837776f5a98a"
# archived-commit.txt as git keeps it, in a tree that "git archive" did not write
NOT_ARCHIVED = "commit $Format:%H$\nsource $Format:%(describe)$\n"


def test_record_reads_the_lines_with_and_without_a_value() -> None:
    text = f"commit {COMMIT}\nsource \nmodified no\nno value\nfsbpyr 0.35.0-7c1e9fd7\nalone\n"
    assert version.record(text) == {
        "commit": COMMIT,
        "source": "",
        "modified": "no",
        "no": "value",
        "fsbpyr": "0.35.0-7c1e9fd7",
    }


@pytest.mark.parametrize(
    ("text", "lines"),
    [
        (f"commit {COMMIT}\nsource v0.1.0\nmodified no\n", ["source v0.1.0", "modified no"]),
        (
            f"commit {COMMIT}\nsource v0.1.0-1-ge40d457\nmodified yes\n",
            ["source v0.1.0-1-ge40d457", "modified yes"],
        ),
        (f"commit {COMMIT}\nsource \nmodified no\n", ["modified no"]),
        (f"commit {COMMIT}\nsource \n", ["modified unknown"]),
        (f"commit {COMMIT}\nsource v0.1.0\n", ["source v0.1.0", "modified unknown"]),
        (f"commit {COMMIT}\nsource $Format:%(describe)$\nmodified no\n", ["modified no"]),
        (f"commit {COMMIT}\nmodified maybe\n", ["modified unknown"]),
    ],
    ids=[
        "at a tag",
        "after a tag",
        "no tag",
        "archive, no tag",
        "archive at a tag",
        "source not filled in",
        "modified neither yes nor no",
    ],
)
def test_source_names_the_commit_of_the_record(text: str, lines: list[str]) -> None:
    """LINES are the expected lines but that of the commit, which comes before "modified"."""
    expected = [*lines[:-1], f"commit {COMMIT}", lines[-1]]
    assert version.source(version.record(text)) == expected


@pytest.mark.parametrize(
    "text",
    [NOT_ARCHIVED, NOT_ARCHIVED + "modified no\n", "", "commit 7da61686\nmodified no\n"],
    ids=["not filled in", "not filled in, modified no", "empty", "a short commit"],
)
def test_source_without_a_commit_knows_nothing(text: str) -> None:
    assert version.source(version.record(text)) == ["commit unknown", "modified unknown"]


@dataclass(frozen=True)
class Distribution:
    """What distributions() reads of a distribution of importlib.metadata."""

    name: str
    version: str


def test_distributions_gives_one_sorted_line_per_distribution_but_the_project(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # in reverse order, with the project under two spellings and a distribution twice
    found = [
        *[Distribution(f"library-{letter}", "1.0") for letter in "zyxwvutsrqponmlk"],
        Distribution("fsbpyr_ansible", "0.1.0"),
        Distribution("Ansible_Core", "2.22.1"),
        Distribution("ansible-core", "2.22.1"),
        Distribution("fsbpyr-ansible", "0.1.0"),
    ]
    monkeypatch.setattr(version, "metadata", SimpleNamespace(distributions=lambda: found))
    assert version.distributions() == [
        "distribution ansible-core 2.22.1",
        *[f"distribution library-{letter} 1.0" for letter in "klmnopqrstuvwxyz"],
    ]


def test_runtime_names_cpython_and_the_six_libraries_with_their_versions() -> None:
    lines = version.runtime()
    names = [line.split()[1] for line in lines]
    assert names == ["cpython", "expat", "libmpdec", "openssl", "sqlite", "zlib", "zstd"]
    assert lines[0] == f"runtime cpython {platform.python_version()}"
    for line in lines:
        assert re.fullmatch(r"runtime [a-z]+ [0-9]\S*", line), line


def test_collections_gives_one_sorted_line_per_manifest(tmp_path: Path) -> None:
    for name, release in [("community.general", "14.1.0"), ("ansible.posix", "2.2.2")]:
        namespace, _, short_name = name.partition(".")
        collection = tmp_path / "ansible_collections" / namespace / short_name
        collection.mkdir(parents=True)
        info = {"namespace": namespace, "name": short_name, "version": release}
        (collection / "MANIFEST.json").write_text(json.dumps({"collection_info": info}))
    assert version.collections(tmp_path) == [
        "collection ansible.posix 2.2.2",
        "collection community.general 14.1.0",
    ]
