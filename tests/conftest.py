"""Fixtures shared by the tests of collection_text.py and collection.py: the files that the tool
edits, as they were at HEAD f464fec with app/pyproject.toml migrated to the extra "collections"
and with the first collections.sha256, the packages of app/uv.lock, and what Ansible Galaxy
serves for the collections they list. They are copies, so that a test keeps its meaning when the
repository's own files change. And git, for the tests that make repositories."""

import os
import shutil
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

COLLECTIONS_YML = """\
# The collections packed into the executable, in the format of ansible-galaxy's requirements file.
# "make build" fetches what this file lists from Ansible Galaxy.
collections:
  - name: ansible.posix
    version: 2.2.2
  - name: community.crypto
    version: 3.7.0
  - name: community.docker
    version: 5.4.2
  - name: community.general
    version: 14.1.0
  # required by community.docker and community.general; listed so that its version is pinned
  - name: community.library_inventory_filtering_v1
    version: 1.1.5
  - name: ansible.utils
    version: 6.1.1
"""

# What the build first fetched from Galaxy for those collections
COLLECTIONS_SHA256 = """\
eee7305c743f018a8afc4390d4b6c7bb22fa406545f3387c5de5e8bba58ad73b  ansible/posix/FILES.json
1824aa70a8d190a17680471554c0d6db16bb6bc3dda10e9f85c57adbe93c5bab  ansible/posix/MANIFEST.json
b62a489d0c02f0b7b630f3afd0c340940fb6ba6af80f4ed5c27744614affb609  ansible/utils/FILES.json
20b4e50f65b1421d495b1e3e15ba1080ce4756389b64af1a4a491f10a1747622  ansible/utils/MANIFEST.json
fc1da396dd7cfb3155d984c4a94b96d97fb15af750a998b27bf4a40010984eed  community/crypto/FILES.json
ca9c1a010c52d9be66fde0f4347f2076f16d54c5c60283f7aa500f61520234ad  community/crypto/MANIFEST.json
acabee575e1f33c02ea20bd0573d62b4d67ae3d420c1969096443b8a48c763cb  community/docker/FILES.json
7a18ba96618216575c0067ef0bf4141214355607bbee349483b16f057fca699a  community/docker/MANIFEST.json
d9ac90b2eeae7f92aa143d5e5824382e151ccd8ba7b68f1c977daf082872732d  community/general/FILES.json
2f36138955c924f30ab6aa643721c5104f3e795672de621953f9693860ec0014  community/general/MANIFEST.json
d091b2f604ef4325c79f7d8da416c91c03686fabdfec30360e5b7c05c5f91f80  \
community/library_inventory_filtering_v1/FILES.json
54250b53c47a747513146ea8c2b01260d0c69d6ded09b27929fb7c1a6e624168  \
community/library_inventory_filtering_v1/MANIFEST.json
"""

PYPROJECT_TOML = """\
[project]
name = "fsbpyr-ansible"
version = "0.1.0"
requires-python = ">=3.14"
dependencies = [
    "ansible-core==2.22.1",
    "requests>=2.34.2",
]

[project.optional-dependencies]
# Written by collection.py from the requirements.txt of the collections of collections.yml; each
# line names the collections that require it. A library added by hand belongs in "dependencies".
collections = [
    "jsonschema",  # ansible.utils
    "netaddr>=0.10.1",  # ansible.utils
    "textfsm",  # ansible.utils
    "ttp",  # ansible.utils
    "xmltodict",  # ansible.utils
]

[project.scripts]
ansible = "fsbpyr_ansible:adhoc"
ansible-config = "fsbpyr_ansible:config"
ansible-console = "fsbpyr_ansible:console"
ansible-doc = "fsbpyr_ansible:doc"
ansible-galaxy = "fsbpyr_ansible:galaxy"
ansible-inventory = "fsbpyr_ansible:inventory"
ansible-playbook = "fsbpyr_ansible:playbook"
ansible-pull = "fsbpyr_ansible:pull"
ansible-vault = "fsbpyr_ansible:vault"

[build-system]
requires = ["uv_build>=0.14.0,<0.15.0"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-root = ""

[tool.fsbpyr]
extras = ["collections"]
fs-packages = ["ansible", "fsbpyr_ansible", "ttp"]
interpreter-reexec = true
python-interpreter = true
"""

# The first lines of CHANGELOG.md and two of its entries, the second one shortened.
CHANGELOG_MD = """\
# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `make build` writes the executable and one link per command to `dist/`. It
  needs fsbpyr 0.35.0 or later, uv and make.
- The collection ansible.utils 6.1.1, packed into the executable, with the
  Python libraries jsonschema, textfsm, ttp, xmltodict and netaddr from its
  `requirements.txt`.
"""

# The version and the required collections of the MANIFEST.json of each listed collection
GALAXY = {
    "ansible.posix": ("2.2.2", ()),
    "community.crypto": ("3.7.0", ()),
    "community.docker": ("5.4.2", ("community.library_inventory_filtering_v1",)),
    "community.general": ("14.1.0", ("community.library_inventory_filtering_v1",)),
    "community.library_inventory_filtering_v1": ("1.1.5", ()),
    "ansible.utils": ("6.1.1", ()),
}

# The requirements.txt of ansible.utils 6.1.1, the only one of the six that names a library
UTILS_REQUIREMENTS = "jsonschema\ntextfsm\nttp\nxmltodict\nnetaddr>=0.10.1\n"

# The meta/ee-requirements.txt of community.docker 5.4.2, without its licence comment
DOCKER_EE_REQUIREMENTS = """\
docker
urllib3
requests
paramiko
pyyaml

# We assume that EEs are not based on Windows, and have Python >= 3.5.
# pywin32 ; sys_platform == 'win32'
"""

# The packages of app/uv.lock and their versions, after the migration to the extra "collections"
LOCKED = {
    "ansible-core": "2.22.1",
    "attrs": "26.1.0",
    "certifi": "2026.11.20",
    "cffi": "2.1.1",
    "charset-normalizer": "3.5.3",
    "cryptography": "51.0.1",
    "fsbpyr-ansible": "0.1.0",
    "idna": "3.22",
    "jinja2": "3.1.6",
    "jsonschema": "4.26.0",
    "jsonschema-specifications": "2025.9.1",
    "markupsafe": "3.0.4",
    "netaddr": "1.3.0",
    "packaging": "26.4",
    "pycparser": "3.12",
    "pyyaml": "6.0.5",
    "referencing": "0.37.0",
    "requests": "2.34.2",
    "resolvelib": "1.2.1",
    "rpds-py": "2026.9.1",
    "textfsm": "2.1.2",
    "ttp": "0.10.1",
    "urllib3": "2.8.1",
    "xmltodict": "1.1.1",
}


@pytest.fixture
def collections_yml() -> str:
    """collections.yml: six collections, the fifth listed because two others require it."""
    return COLLECTIONS_YML


@pytest.fixture
def collections_sha256() -> str:
    """collections.sha256: the SHA-256 of FILES.json and MANIFEST.json of the six collections."""
    return COLLECTIONS_SHA256


@pytest.fixture
def pyproject_toml() -> str:
    """app/pyproject.toml with the libraries of ansible.utils in the extra "collections"."""
    return PYPROJECT_TOML


@pytest.fixture
def changelog_md() -> str:
    """CHANGELOG.md with one heading under "## [Unreleased]"."""
    return CHANGELOG_MD


@pytest.fixture
def galaxy() -> dict[str, tuple[str, tuple[str, ...]]]:
    """By name, the version and the dependencies that Galaxy serves for each listed collection."""
    return dict(GALAXY)


@pytest.fixture
def utils_requirements() -> str:
    """The text of the requirements.txt of ansible.utils 6.1.1."""
    return UTILS_REQUIREMENTS


@pytest.fixture
def docker_ee_requirements() -> str:
    """The text of the meta/ee-requirements.txt of community.docker 5.4.2."""
    return DOCKER_EE_REQUIREMENTS


@pytest.fixture
def locked_packages() -> dict[str, str]:
    """By name, the version of each package of app/uv.lock."""
    return dict(LOCKED)


@pytest.fixture
def git() -> Callable[..., str]:
    """git(DIRECTORY, ARGUMENT..., environment=VARIABLES) runs git in DIRECTORY and gives its
    output. It runs without the configuration of the user and of the system, with fixed names of
    author and committer, and without the caller's variables named GIT_*, such as the GIT_DIR of
    a hook; VARIABLES are added to its environment. The tests that use it are skipped without
    git."""
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    inherited = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    own = {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }

    def run(directory: Path, *arguments: str, environment: Mapping[str, str] | None = None) -> str:
        done = subprocess.run(
            ["git", *arguments],
            cwd=directory,
            env=inherited | own | dict(environment or {}),
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert done.returncode == 0, f"git {' '.join(arguments)}: {done.stderr}"
        return done.stdout

    return run
