"""README.md and CHANGELOG.md state the versions that app/uv.lock and collections.yml pin."""

import re
import tomllib
from pathlib import Path

import expected
import pytest

ROOT = Path(__file__).resolve().parent.parent
VERSION = r"\d+(?:\.\d+)+"


def pinned() -> dict[str, str]:
    """The pinned version of each distribution of app/uv.lock and collection of collections.yml,
    by name. The app's own entry, which has no registry source, is left out."""
    packages = tomllib.loads((ROOT / "app/uv.lock").read_text())["package"]
    versions = {p["name"]: p["version"] for p in packages if "registry" in p["source"]}
    versions.update({n: v for n, v in expected.collections(ROOT / "collections.yml") if v})
    return versions


PINNED = pinned()


def prose(document: str) -> str:
    """The text of the Markdown file DOCUMENT of the root with its whitespace collapsed, without
    its code blocks and code spans: they quote commands and their output, such as that of a run
    with --version of another release. The marks of emphasis go too, and of a link its target,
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
def test_readme_states_no_other_version(name: str) -> None:
    assert stated(prose("README.md"), name) <= {PINNED[name]}


def test_readme_states_the_ansible_core_version() -> None:
    assert stated(prose("README.md"), "ansible-core") == {PINNED["ansible-core"]}


@pytest.mark.parametrize(
    "name", ["ansible-core", *(n for n, v in expected.collections(ROOT / "collections.yml") if v)]
)
def test_changelog_states_the_pinned_version(name: str) -> None:
    assert PINNED[name] in stated(prose("CHANGELOG.md"), name)


def test_the_install_loop_of_readme_links_every_command() -> None:
    scripts = tomllib.loads((ROOT / "app/pyproject.toml").read_text())["project"]["scripts"]
    loop = r'^for c in (.*); do ln -sf fsbpyr-ansible "\$DEST/\$c"; done$'
    loops = re.findall(loop, (ROOT / "README.md").read_text(), re.MULTILINE)
    assert [sorted(names.split()) for names in loops] == [sorted(scripts)]
