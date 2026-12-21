# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added

- `fsbpyr-ansible`: ansible-core 2.22.1 as one executable file for Linux on
  x86-64 with glibc 2.34 or later. It contains CPython 3.14.11 and the locked
  dependencies of ansible-core.
- The commands `ansible`, `ansible-config`, `ansible-console`, `ansible-doc`,
  `ansible-galaxy`, `ansible-inventory`, `ansible-playbook`, `ansible-pull`
  and `ansible-vault`, started through a link of that name or as
  `fsbpyr-ansible COMMAND`. `ansible-test` is not included.
- Modules on localhost run with the executable as their Python interpreter,
  with and without pipelining. The controller needs no other Python.
- cryptography's `DSA is deprecated` warning, which ansible-core triggers at
  every command start, is not shown. Other warnings are.
- `make build` writes the executable and one link per command to `dist/`. It
  needs fsbpyr 0.35.0 or later, uv and make.
- `app/.python-version` chooses the CPython minor version, 3.14, of the
  executable and of the venv in which the build runs `ansible-galaxy`.
- The collections ansible.posix 2.2.2, community.crypto 3.7.0,
  community.docker 5.4.2, community.general 14.1.0 and
  community.library_inventory_filtering_v1 1.1.5, packed into the executable.
  Ansible finds them after its configured collection paths, so collections
  installed the usual way take precedence.
- `collections.yml` lists the packed collections. `make build` fetches them
  from Ansible Galaxy when the file or `app/uv.lock` changes.
- `add_collection.py --name NAMESPACE.COLLECTION [--version X.Y.Z]` adds a
  collection to `collections.yml`, pinned at the newest release or at the
  version given, with the collections it requires. It adds the Python
  libraries of its `requirements.txt` to `app/pyproject.toml` and
  `app/uv.lock`, adds an entry here and runs `make smoke`. It does not commit.
- `make smoke` builds the executable and runs the checks of `tests/smoke.sh`
  on localhost, one of them for each collection that `collections.yml` lists.
- `make lint` checks the Python files with ruff and ty and `tests/smoke.sh`
  with shellcheck, at the versions the Makefile pins. uvx fetches them from
  PyPI at their first use.
- The executable also runs a Python file or a program on a pipe given to it,
  for whoever may start it. See the security note in the README before you
  write a sudo rule for it.
- The collection ansible.utils 6.1.1, packed into the executable, with the
  Python libraries jsonschema, textfsm, ttp, xmltodict and netaddr from its
  `requirements.txt`.
