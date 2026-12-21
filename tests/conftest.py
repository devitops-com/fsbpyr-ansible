"""Fixtures shared by the tests of collection_text.py and collection.py: the files that the tool
edits, as they were at HEAD f464fec with app/pyproject.toml migrated to the extra "collections",
the packages of app/uv.lock, and what Ansible Galaxy serves for the collections they list. They
are copies, so that a test keeps its meaning when the repository's own files change."""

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
