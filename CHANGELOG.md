# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [0.1.0] - 2026-12-23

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
  needs fsbpyr 0.35.0 or later, uv, a CPython 3.14 that uv finds, as the build
  downloads none, make and coreutils, and git in a clone.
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
  from Ansible Galaxy when the file, `collections.sha256` or `app/uv.lock`
  changes.
- `collection.py add|update|remove NAME [--version X.Y.Z] [--dry-run]` adds
  a collection to `collections.yml`, pins a listed one at another release or
  removes one, with the collections that it requires or that nothing
  requires any more. It pins the version given or the newest, and the other
  pins do not move. It shows the changes to `collections.yml`,
  `collections.sha256` and `app/pyproject.toml` and asks; after the answer
  `y` it runs `uv lock`, shows the changes to `app/uv.lock` and the entries
  here, writes the five files and runs `make smoke`. It does not commit.
  `make collection-add`, `make collection-update` and
  `make collection-remove` start it with `NAME`, `VERSION` and `DRY_RUN`.
- The Python libraries of the `requirements.txt` of the packed collections
  are the extra `collections` of `app/pyproject.toml`, which `collection.py`
  writes anew on every run and fsbpyr packs. `dependencies` holds
  ansible-core and the libraries added by hand.
- `make smoke` builds the executable and runs the checks of `tests/smoke.sh`
  on localhost, one of them for each collection that `collections.yml` lists.
  It prints one line per check and last `N of M checks passed`, and writes
  the result to `build/smoke/junit.xml` too. `tests/smoke.sh` exits with
  status 0 when no check failed, 1 when one did and 2 when it stopped before
  the first; `make smoke` exits with status 2 for any failure.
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
  of `tests/`, `tests/containers/` and `tests/stubs/`, but not
  `tests/vm/run.sh`, with shellcheck, together with the files they source, at
  the versions the Makefile pins. uvx fetches them from PyPI at their first
  use.
- `make pytest` runs the tests of `tests/lib.sh`, `tests/expected.py`,
  `collection_text.py`, `collection.py`, `app/fsbpyr_ansible/version.py`,
  `release.py` and the fetch of the collections and the record of a build
  in the Makefile with pytest, at the version the Makefile pins, and
  `tests/test_docs.py`, which checks that `README.md` and the documents of
  `docs/` state no other version than the one that `app/uv.lock` or
  `collections.yml` pins, that `README.md` states that of ansible-core, that
  `CHANGELOG.md` states those of ansible-core and the collections, and that
  the install loop stands once in `README.md` and `docs/` together and links
  every command.
  `make check` runs `make lint`, `make pytest`, `make smoke` and
  `make reproducible`.
- The executable also runs a Python file or a program on a pipe given to it,
  for whoever may start it. See the security note in `docs/operation.md`
  before you write a sudo rule for it.
- The collection ansible.utils 6.1.1, packed into the executable, with the
  Python libraries jsonschema, textfsm, ttp, xmltodict and netaddr from its
  `requirements.txt`. ttp is unpacked into the cache at its first import,
  because it reads files next to its own module, so the parser
  `ansible.utils.ttp` works.
- `make smoke` also checks the usage of `fsbpyr-ansible`, a Python file and
  a program on a pipe run by it, a link of another name, that `PYTHONPATH`
  and `PYTHONWARNINGS` have no effect, the exit statuses of a failed task, a
  playbook that is no YAML, a wrong vault password and SIGINT, four first
  starts into one empty cache, the restoring of a file changed in the cache,
  a play with 8 forks at the default limit of copies and at
  `FSBPYR_MAX_INSTANCES=4`, the `ansible.cfg` of a world-writable directory,
  `no_log`, `encrypt_string` with a vault ID, `rekey` to a password script,
  `ansible-console`, a collection of `ANSIBLE_COLLECTIONS_PATH` before the
  packed one, modules of community.crypto, the doc fragment of
  community.library_inventory_filtering_v1, a call of each Python library
  of `app/pyproject.toml` and the output of `fsbpyr-ansible-version`: 91
  checks with the current collections.
- `make smoke` fails for a collection of `collections.yml` that no check of
  `tests/smoke.sh` runs a plugin of, and for a Python library of
  `app/pyproject.toml` that `tests/smoke/libraries.py` does not call, with a
  line that names the file to edit. `collection.py add` ends with a failed
  `make smoke`, its changes left in place, until a check of the collection
  and a call of each library it brings are written.
- `make reproducible` builds the executable a second time and fails when the
  two files differ.
- `make containers` runs `tests/containers.sh`, which runs `tests/smoke.sh`
  with podman and without a network in Debian 12, Ubuntu 24.04, UBI 9
  minimal and SLE BCI 15.7, as root and as `nobody`, and in Debian 12 with a
  read-only root. It checks that these images have no Python, and that a
  start without a writable cache, with the cache on a `noexec` mount,
  without `libgcc_s.so.1`, on musl and on glibc 2.28 fails with its status
  and line. In an image of its own, `tests/containers/ssh.sh` runs Ansible
  over SSH by key and by password, with pipelining and with become through
  sudo. Without podman or an image the suite exits with status 2.
- `make images` fetches each image of the container suite that podman does
  not have, and builds the one of `tests/containers/Containerfile` when its
  tag, taken from the file's SHA-256, is missing. It never updates an image
  that is there.
- `make scale` runs `tests/scale.sh`, which no other target runs: a play on
  100 hosts at once, two such plays at once, a peak of memory at most 1.3
  times that of the same play in the venv, and a new build of the
  executable that starts, and is moved over a copy of the old one, while a
  play runs. It needs about 7 GB of free memory, and stops before its
  checks with less than 8 GiB available.
- `tests/vm/run.sh dist|venv [NAME]`, which no make target runs, makes two
  VMs with qemu, Debian 13 and Rocky 10, installs Apache with a static page
  and WordPress with an article on both at the same time over SSH, and then
  runs 150 modules at the same moment on the controller, with the executable
  or, to compare with, a venv of the same lock and collections. It needs
  `make build` before, KVM, qemu, cloud-localds, ssh, the network and 14 GB
  of free memory, for the venv also uv, and keeps its state and logs in
  `build/vm`.
- `collections.sha256` records the SHA-256 of `FILES.json` and
  `MANIFEST.json` of each packed collection, and so of each of its files,
  which `ansible-galaxy` checks against `FILES.json`. When the collections
  fetched from Ansible Galaxy differ from it, `make build` puts nothing into
  the app and stops with status 2 and one line; `build/galaxy/fetched.sha256`
  shows the difference. `collection.py` writes the file, and refuses a run in
  which Galaxy serves other content for a pin that the run keeps.
- `fsbpyr-ansible-version`, a tenth command, prints the project's version,
  the commit, its name by the annotated tags, whether the work tree was
  modified, each packed distribution and collection with its version, the
  fsbpyr and uv that built the file, and the versions of CPython and the
  libraries that fsbpyr embeds. `make build` records the source and the
  tools in `app/fsbpyr_ansible/build-record.txt`; a tree from `git archive`
  takes the commit and the tag from `archived-commit.txt`.
- `make audit` runs pip-audit, at the version the Makefile pins, on the
  distributions that `app/uv.lock` pins, and asks PyPI for their known
  vulnerabilities. It is not part of `make check`.
- `make release` checks that the work tree is clean, on `main`, at the
  annotated tag `vX.Y.Z` of the version in `app/pyproject.toml`, and that
  `CHANGELOG.md` has the section of that version, dated as the tag, below
  an empty `## [Unreleased]`. It then fetches the collections anew, runs
  `make check` and `make containers`, and writes to `build/release` the
  notes of the release and the list of what the build packs, as its
  `fsbpyr-ansible-version` prints it, unless the build does not report the
  tag, the commit and `modified no`. It changes no tracked file, makes no
  tag, pushes and publishes nothing, and prints the commands that do.
- `SECURITY.md` says how to report a vulnerability privately, that only the
  latest release is supported, how a fix reaches an executable that each
  user builds, and what the build verifies and what it does not.
- `README.md` is the brief of the project, the quick start and the list of
  the documents in `docs/`: `building.md`, `usage.md`, `operation.md`,
  `contents.md`, `collections.md`, `testing.md` and `maintenance.md`.
- `docs/maintenance.md` says what a release is: the annotated tag `vX.Y.Z`,
  its section here and one attached list of what a build from the tag packs;
  no executable is published. It gives the steps of a release and what its
  version numbers promise, and how the pins are kept current.
  `docs/building.md` says how to build a release and compare the build with
  its list.
- `docs/operation.md` has notes on the cache of a service, a cron job or a
  container, on upgrading an executable by renaming a new file over it, on
  the cache trees of earlier builds, and on what is not supported: Windows
  hosts, programs that import the `ansible` package, musl, glibc below 2.34
  and other machines than x86-64.
