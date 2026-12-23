"""README.md, the documents of docs/ and CHANGELOG.md state the versions that app/uv.lock and
collections.yml pin, and the install loop links the commands of app/pyproject.toml."""

import re
import tomllib
from pathlib import Path

import expected
import pytest

ROOT = Path(__file__).resolve().parent.parent
VERSION = r"\d+(?:\.\d+)+"
# README.md and the documents of docs/, as paths from the root
DOCUMENTS = ["README.md", *sorted(f"docs/{path.name}" for path in ROOT.glob("docs/*.md"))]


def pinned() -> dict[str, str]:
    """The pinned version of each distribution of app/uv.lock and collection of collections.yml,
    by name. The app's own entry, which has no registry source, is left out."""
    packages = tomllib.loads((ROOT / "app/uv.lock").read_text())["package"]
    versions = {p["name"]: p["version"] for p in packages if "registry" in p["source"]}
    versions.update({n: v for n, v in expected.collections(ROOT / "collections.yml") if v})
    return versions


PINNED = pinned()


def prose(document: str) -> str:
    """The text of the Markdown file DOCUMENT, a path from the root, with its whitespace collapsed,
    without its code blocks and code spans: they quote commands and their output, such as that of a
    run with --version of another release. The marks of emphasis go too, and of a link its target,
    so that "**ansible-core** 2.22.1" and "[ansible-core](URL) 2.22.1" read as a name and a
    version; an underscore within a word, as in a collection's name, stays."""
    text = (ROOT / document).read_text()
    text = re.sub(r"^```.*?^```", " ", text, flags=re.DOTALL | re.MULTILINE)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"\[([^]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\*+|(?<!\w)_+|_+(?!\w)", "", text)
    return " ".join(text.split())


def stated(text: str, name: str) -> set[str]:
    """The versions that TEXT states directly after NAME, as in "ansible-core 2.22.1"."""
    pattern = rf"(?<![\w.-]){re.escape(name)} ({VERSION})(?![\w-])"
    return set(re.findall(pattern, text, re.IGNORECASE))


@pytest.mark.parametrize("name", sorted(PINNED))
@pytest.mark.parametrize("document", DOCUMENTS)
def test_document_states_no_other_version(document: str, name: str) -> None:
    assert stated(prose(document), name) <= {PINNED[name]}


def test_readme_states_the_ansible_core_version() -> None:
    assert stated(prose("README.md"), "ansible-core") == {PINNED["ansible-core"]}


@pytest.mark.parametrize(
    "name", ["ansible-core", *(n for n, v in expected.collections(ROOT / "collections.yml") if v)]
)
def test_changelog_states_the_pinned_version(name: str) -> None:
    assert PINNED[name] in stated(prose("CHANGELOG.md"), name)


def test_the_install_loop_stands_once_and_links_every_command() -> None:
    scripts = tomllib.loads((ROOT / "app/pyproject.toml").read_text())["project"]["scripts"]
    text = "\n".join((ROOT / document).read_text() for document in DOCUMENTS)
    loops = re.findall(r"for c in (.*); do ln -sf (.*); done", text)
    links = 'fsbpyr-ansible "$DEST/$c"'
    assert [(sorted(names.split()), what) for names, what in loops] == [(sorted(scripts), links)]
