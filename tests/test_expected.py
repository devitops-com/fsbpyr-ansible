"""The forms of collections.yml that tests/expected.py reads, and what it prints."""

import subprocess
import sys
from pathlib import Path

import expected
import pytest

EXPECTED = Path(__file__).resolve().parent / "expected.py"
# ansible-core from PyPI, and the project itself, as uv locks it
CORE = '[[package]]\nname = "ansible-core"\nversion = "2.22.1"\n'
LOCK = (
    f'{CORE}source = {{ registry = "https://pypi.org/simple" }}\n'
    '[[package]]\nname = "fsbpyr-ansible"\nversion = "0.1.0"\nsource = { editable = "." }\n'
)


@pytest.mark.parametrize(
    ("text", "listed"),
    [
        ("collections:\n  - name: a.b\n    version: 1.2.3\n", [("a.b", "1.2.3")]),
        ("collections:\n  - a.b\n  - c.d:2.0.0\n", [("a.b", None), ("c.d", "2.0.0")]),
        ('collections:\n  - {name: "a.b", version: "1.2.3"}\n', [("a.b", "1.2.3")]),
        (
            "collections:\n  - version: 1.2.3\n    name: a.b\nroles:\n  - name: x.y\n",
            [("a.b", "1.2.3")],
        ),
        ('collections:\n  - name: a.b\n    version: ">=1.0.0,<2"\n', [("a.b", None)]),
        ("collections:\n  - name: a.b\n    version: 7.0.0-beta.1\n", [("a.b", "7.0.0-beta.1")]),
        ("# nothing\n", []),
        ("roles:\n  - name: x.y\n", []),
    ],
)
def test_collections_reads_every_form(tmp_path: Path, text: str, listed: list) -> None:
    file = tmp_path / "collections.yml"
    file.write_text(text)
    assert expected.collections(file) == listed


@pytest.mark.parametrize(
    "entry", ["source: https://galaxy.example", "name: https://example.com/a.tar.gz", "[a, b]"]
)
def test_collections_refuses_an_entry_it_cannot_name(tmp_path: Path, entry: str) -> None:
    file = tmp_path / "collections.yml"
    file.write_text(f"collections:\n  - {entry}\n")
    with pytest.raises(ValueError, match="does not name"):
        expected.collections(file)


def test_core_version_is_the_locked_one(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(LOCK)
    assert expected.core_version(lock) == "2.22.1"


@pytest.mark.parametrize(
    "text",
    ["", '[[package]]\nname = "other"\nversion = "1.0"\n', LOCK + LOCK],
    ids=["empty", "without", "twice"],
)
def test_core_version_wants_ansible_core_once(tmp_path: Path, text: str) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(text)
    with pytest.raises(ValueError, match="ansible-core"):
        expected.core_version(lock)


def test_distributions_are_the_packages_from_a_registry(tmp_path: Path) -> None:
    lock = tmp_path / "uv.lock"
    lock.write_text(LOCK)
    assert expected.distributions(lock) == [("ansible-core", "2.22.1")]


def run_expected(root: Path, collections: str) -> subprocess.CompletedProcess[str]:
    """Runs tests/expected.py on ROOT, with LOCK as its app/uv.lock and COLLECTIONS as its
    collections.yml."""
    (root / "app").mkdir()
    (root / "app/uv.lock").write_text(LOCK)
    (root / "collections.yml").write_text(collections)
    return subprocess.run(
        [sys.executable, str(EXPECTED), str(root)], capture_output=True, text=True, check=False
    )


def test_the_pins_are_printed_one_per_line(tmp_path: Path) -> None:
    done = run_expected(tmp_path, "collections:\n  - name: a.b\n    version: 1.2.3\n  - c.d\n")
    assert done.returncode == 0, done.stderr
    assert done.stdout == (
        "core 2.22.1\ndistribution ansible-core 2.22.1\ncollection a.b 1.2.3\ncollection c.d\n"
    )


@pytest.mark.parametrize(
    "text", ["collections:\n  - https://example.com/a.tar.gz\n", "collections: [a.b\n", "- a.b\n"]
)
def test_a_file_it_cannot_read_gives_one_line(tmp_path: Path, text: str) -> None:
    done = run_expected(tmp_path, text)
    assert done.returncode == 1
    assert done.stdout == ""
    assert done.stderr.startswith("tests/expected.py: ")
    assert len(done.stderr.splitlines()) == 1, done.stderr
