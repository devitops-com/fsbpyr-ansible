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
  `fsbpyr-ansible COMMAND`. `ansible-test` is not included. In the second
  form a command sees its link beside the executable as `sys.argv[0]`, as
  through the link, so `ansible-pull` finds `ansible` and `ansible-playbook`
  there from any working directory.
- Modules on the implicit localhost run with the executable as their Python
  interpreter, with and without pipelining, and need no other Python on the
  controller. A host of an inventory, also with the local connection, does
  so with `ansible_python_interpreter: "{{ ansible_playbook_python }}"`.
- The commands set `FSBPYR_MAX_INSTANCES` to 4096 in their environment when
  the caller set none, so the modules they start on localhost, each a copy
  of the executable, are not refused at fsbpyr's default limit of copies
  per user, 64 or more. A value the caller set is kept.
- A command refuses to start, with status 70 and one line on stderr that
  says what to do, when cryptography's compiled library does not load: from
  a cache on a file system mounted `noexec`, or without `libgcc_s.so.1`.
  Ansible itself would go on without it, and `ansible-vault` would stop.
- The commands start with no locale variable set and with `LANG=C`: as
  CPython does in a venv (PEP 538), when `LC_ALL` is not set, the C locale
  is coerced to the first of `C.UTF-8`, `C.utf8` and `UTF-8` that the C
  library accepts.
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
- The Python library requests 2.34.2, with certifi, charset-normalizer,
  idna and urllib3, for community.docker: its module `docker_host_info` and
  its inventory plugin `docker_containers` get as far as the Docker daemon.
  Its modules and inventory plugin for swarms, nodes, configs and secrets
  need the Docker SDK for Python, which is not inside.
- `collections.yml` lists the packed collections. `make build` fetches them
  from Ansible Galaxy when the file or `app/uv.lock` changes.
- `collection.py add|update|remove NAME [--version X.Y.Z] [--dry-run]` adds
  a collection to `collections.yml`, pins a listed one at another release or
  removes one, with the collections that it requires or that nothing
  requires any more. It pins the version given or the newest, and the other
  pins do not move. It shows the changes to `collections.yml` and
  `app/pyproject.toml` and asks; after the answer `y` it runs `uv lock`,
  shows the changes to `app/uv.lock` and the entries here, writes the four
  files and runs `make smoke`. It does not commit. `make collection-add`,
  `make collection-update` and `make collection-remove` start it with
  `NAME`, `VERSION` and `DRY_RUN`.
- The Python libraries of the `requirements.txt` of the packed collections
  are the extra `collections` of `app/pyproject.toml`, which `collection.py`
  writes anew on every run and fsbpyr packs. `dependencies` holds
  ansible-core and the libraries added by hand.
- `make smoke` builds the executable and runs the checks of `tests/smoke.sh`
  on localhost, one of them for each collection that `collections.yml` lists.
  It prints one line per check and last `N of M checks passed`, writes the
  result to `build/smoke/junit.xml` too, and exits with status 0 when no
  check failed, 1 when one did and 2 when it stopped before the first.
- The smoke checks run without the caller's variables named `ANSIBLE_*`,
  `FSBPYR_*`, `GIT_*`, `DOCKER_*`, `XDG_*` and `LC_*`, and `LANG`,
  `LANGUAGE`, `NO_COLOR` and `FORCE_COLOR`, each of which changes what they
  test. Ansible reads an empty `ansible.cfg`, and the home, the cache and the
  temporary files are in `build/smoke`, or under `TEST_STATE`, which each run
  replaces, so that the first start into an empty cache is tested every
  time. Each check reads `/dev/null`. One that takes more than
  `CHECK_TIMEOUT` seconds, 120 unless the environment sets it, is ended with
  all that it started and fails with status 124; what a check leaves running
  is ended when it ends.
- `tests/smoke.sh` takes the versions it expects from `app/uv.lock` and
  `collections.yml`, which the executable reads with `tests/expected.py`, and
  stops with one line on an entry that names no `namespace.collection`. It
  needs bash 4.4, coreutils, grep and sed, and git for two checks, which are
  skipped without it, and runs on a repository mounted read-only.
- `make lint` checks the Python files with ruff and ty and the shell scripts
  of `tests/` with shellcheck, together with the files they source, at the
  versions the Makefile pins. uvx fetches them from PyPI at their first use.
- `make pytest` runs the tests of `tests/lib.sh`, `tests/expected.py`,
  `collection_text.py` and `collection.py` with pytest, at the version the
  Makefile pins. `make check` runs `make lint`, `make pytest` and
  `make smoke`.
- The executable also runs a Python file or a program on a pipe given to it,
  for whoever may start it. See the security note in the README before you
  write a sudo rule for it.
- The collection ansible.utils 6.1.1, packed into the executable, with the
  Python libraries jsonschema, textfsm, ttp, xmltodict and netaddr from its
  `requirements.txt`. ttp is unpacked into the cache at its first import,
  because it reads files next to its own module, so the parser
  `ansible.utils.ttp` works.
