# fsbpyr-ansible

ansible-core 2.22.1 as one executable file for Linux on x86-64. The file
`fsbpyr-ansible` contains CPython 3.14.11, ansible-core and its locked
dependencies and the collections that `collections.yml` lists, and starts all
nine Ansible commands. It is built with
[fsbpyr](https://github.com/devitops-com/fsbpyr), a tool that packs a Python
app, its locked dependencies and CPython into one ELF file. Nothing has been
released yet: you build the file yourself.

## Requirements

- To build: fsbpyr 0.35.0 or later, uv and make. `app/pyproject.toml` uses the
  setting `python-interpreter`, which fsbpyr 0.35.0 introduced; an older
  fsbpyr stops on the unknown key. The first build fetches the locked
  distributions from PyPI unless uv's cache already has them.
- To run: Linux on x86-64 with glibc 2.34 or later and `libgcc_s.so.1`, as
  fsbpyr reports for the built file. No other Python is needed on the
  controller. Hosts reached over SSH need their own Python, as with any
  Ansible.

## Building

```sh
make build                          # dist/fsbpyr-ansible and one link per command
make smoke                          # build, then run tests/smoke.sh
make lint                           # check the Python files and tests/smoke.sh
make clean                          # remove build/, dist/ and the fetched collections
make build FSBPYR=/path/to/fsbpyr   # use another fsbpyr than the one on PATH
```

`make build` writes `dist/fsbpyr-ansible` (50.8 MB with the first five
collections, see [Collections](#collections)) and the links
`dist/ansible`, `dist/ansible-playbook` and so on beside it. At the end it
prints the commands to deploy the file.

`app/.python-version` chooses the CPython minor version, now 3.14, both of
the executable and of the venv in which the build runs `ansible-galaxy`.
`make lint` checks the Python files for that version too. fsbpyr embeds its own patch release of that version: 3.14.11 with fsbpyr
0.35.0. A version outside `requires-python` in `app/pyproject.toml`, now
`>=3.14`, also needs that range changed.

## Running the commands

The nine commands are `ansible`, `ansible-config`, `ansible-console`,
`ansible-doc`, `ansible-galaxy`, `ansible-inventory`, `ansible-playbook`,
`ansible-pull` and `ansible-vault`. Start one through its link, or name it as
the first argument. Each takes its usual options, its own `--help` included.

```sh
dist/ansible-playbook site.yml
dist/fsbpyr-ansible ansible-playbook site.yml
```

`fsbpyr-ansible` has no options of its own. Started on a terminal without a
command, or with a first argument that is no command (`--help` and `--version`
too), it prints its usage and the commands on stderr and exits with status 2.
Two other forms run Python, because of the `python-interpreter` setting (see
the security note): `fsbpyr-ansible PATH [ARGUMENT...]`, with a `/` in PATH,
runs that Python file; `fsbpyr-ansible` alone with a pipe on stdin runs the
program it reads from the pipe, and waits while the pipe stays open.

A link with any other name than the nine commands acts as `fsbpyr-ansible`
does, under its own name. It does not start a command by itself.

## Installing on another machine

Copy `dist/fsbpyr-ansible` to the target and link it by each command's name,
in the same directory. On the target, with `DEST` set to that directory:

```sh
install -m 755 fsbpyr-ansible "$DEST"/fsbpyr-ansible
for c in ansible ansible-config ansible-console ansible-doc ansible-galaxy ansible-inventory ansible-playbook ansible-pull ansible-vault; do ln -sf fsbpyr-ansible "$DEST/$c"; done
```

Or, once the file is in `$DEST`, let it make the links. It makes absolute
links to itself, prints them and exits:

```sh
FSBPYR_INSTALL_LINKS="$DEST" "$DEST"/fsbpyr-ansible
```

Keep the links beside the file. In ansible-core's source, `ansible-pull`
starts `ansible` and `ansible-playbook` from the directory of the command that
was started, and the SSH password helper starts `ansible` from there, or else
from PATH.

To check that the target has the libraries the compiled extensions need:

```sh
FSBPYR_SELFTEST=natives "$DEST"/fsbpyr-ansible
```

On the build machine, with the first five collections, this printed `fsbpyr
selftest: all natives load (4 extensions)` and exited with status 0. The
current build was built and run on Debian 13 on x86-64 with glibc 2.41, and on
no other machine or distribution.

## How it differs from Ansible in a venv

Compared with ansible-core 2.22.1 installed in a venv from the same lock file:

1. `ansible-test` is not included (see the next section).
2. `PYTHON*` environment variables are ignored, except `PYTHONUNBUFFERED`:
   fsbpyr isolates the embedded Python from the machine's in every app.
   `PYTHONWARNINGS`, `PYTHONHASHSEED` and `PYTHONPATH` have no effect.
   Ansible's own `ANSIBLE_*` variables work as usual.
3. One warning is filtered. cryptography 51.0.1 prints
   `CryptographyDeprecationWarning: DSA is deprecated ...` whenever
   ansible-core's SSH agent module is imported, which is at every command
   start. A venv prints it every time; the executable does not, because
   `app/fsbpyr_ansible/__init__.py` filters that one message. Other warnings
   are not filtered.
4. Only the nine command names start a command.
5. `ansible --version` shows the ansible package under the cache directory as
   `ansible python module location`, and the executable as the Python.
6. Modules on localhost run with the executable itself as their Python
   interpreter, with and without pipelining.

ansible-core is not modified. The commands start through
`app/fsbpyr_ansible/__init__.py`, which adds the directory of the packed
collections to `sys.path`, sets the warning filter and then calls each
command's own `main()`.

## What is inside and what is not

Inside: ansible-core 2.22.1, its locked dependencies (cffi 2.1.1, cryptography
51.0.1, jinja2 3.1.6, markupsafe 3.0.4, packaging 26.4, pycparser 3.12, pyyaml
6.0.5, resolvelib 1.2.1), CPython 3.14.11, the small package in `app/`, the
collections of the next section and the Python libraries `app/pyproject.toml`
adds for them. `fsbpyr inspect dist/fsbpyr-ansible` shows
what a given file contains and the commit it was built from.

`ansible-test` is dropped. It is the tool for testing Ansible and collections,
not for running them, and on an earlier build it did not start from the packed
form: it looked for the file `ansible/_vendor/__init__.py` on disk. Its package
files are still inside, because fsbpyr packs whole distributions: 300 files,
1.55 MB in the current build.

## Collections

Besides `ansible.builtin`, the executable contains the collections from
Ansible Galaxy that `collections.yml` lists, at the versions it pins. The file
is in the format of an `ansible-galaxy` requirements file. The first build
after a change to `collections.yml` or `app/uv.lock` fetches every listed
collection from Ansible Galaxy into `app/fsbpyr_ansible/ansible_collections`,
which git ignores; later builds reuse it.

The sizes and file counts this README gives for the executable, its
collections and its cache were measured with the first five collections of
`collections.yml`, with no Python library added for them. Each collection
added makes them larger.

Ansible looks for the packed collections after its configured collection
paths. A collection installed the usual way, with
`ansible-galaxy collection install` or in a directory of
`ANSIBLE_COLLECTIONS_PATH`, takes precedence over a packed one of the same
name. `ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false` hides the packed collections.

Collections ship their own tests, and these are packed too: 3,565 of the
4,919 files of the first five collections.

`ansible --version` does not show where the packed collections are: its
`ansible collection location` lists only the configured paths.
`ansible-galaxy collection list` shows them, in the cache directory.

### Adding a collection

```sh
./add_collection.py --name ansible.utils                  # its newest release
./add_collection.py --name ansible.utils --version 6.1.0  # that release
```

The script is Python, started through `uv run --script`: uv runs it on an
installed Python 3.14 or later, downloading none, with the libraries packaging
and PyYAML from PyPI in an environment of its own. It needs what the build
needs, uv included, and access to Ansible Galaxy and PyPI. In this order, it:

1. Refuses a name that is not of the form `namespace.collection`, a version
   that is no semantic version such as `6.1.0` or `7.0.0-beta.1`, and a
   collection that `collections.yml` already lists.
2. Resolves the collection together with those that `collections.yml` lists,
   with the `ansible-galaxy` of the locked ansible-core, into a temporary
   directory. As in the build, nothing is written to `~/.ansible`.
3. Appends the collection to `collections.yml`, pinned at the version it
   resolved to, then each collection it requires that the file does not list
   yet, pinned too, with a comment that names the collection requiring it.
4. Adds to `app/pyproject.toml` and `app/uv.lock`, with `uv add`, the Python
   libraries of the `requirements.txt` at the root of each collection it
   appended.
5. Adds one entry per appended collection to `CHANGELOG.md`, at the end of
   `### Added` under `## [Unreleased]`.
6. Runs `make smoke`.

Only `requirements.txt` is read. Other files that name what a collection
needs, such as `bindep.txt`, `meta/ee-requirements.txt` or its documentation,
are not. Of `requirements.txt`, the script skips and prints option lines
(those that start with `-`, such as `-r`, `-e` or `--index-url`), lines that
are no plain PEP 508 requirement, requirements by URL, and `ansible`,
`ansible-core` and `ansible-base`. It adds every other library, those that
only the modules on target hosts need included: `requirements.txt` does not
tell the two apart, so these are packed too.

The script does not commit. When a step before `make smoke` fails, it leaves
`collections.yml`, `app/pyproject.toml`, `app/uv.lock` and `CHANGELOG.md` as
they were. When `make smoke` fails, it leaves its changes in place. To undo
them, after a failed or a passed run:

```sh
git checkout -- collections.yml app/pyproject.toml app/uv.lock CHANGELOG.md
```

### Editing collections.yml by hand

To remove, pin or update a collection, or to add one without the script, edit
`collections.yml` and run `make build`. An entry without a `version` gets the
newest release at the time of the fetch.

The Python libraries of a collection added by hand are not packed, nor are
those that its `requirements.txt` does not list. For example,
community.general's `json_query` filter needs jmespath, which is not inside.
Add such a library to `dependencies` in `app/pyproject.toml`, run `uv lock` in
`app/`, then `make build`.

## The cache

At its first start for a user, the executable unpacks the ansible package,
the collections and the compiled libraries into
`${XDG_CACHE_HOME:-~/.cache}/fsbpyr-ansible`. With the first five collections,
a first `ansible --version` unpacked 62 MB in 5,742 files: the ansible package
(8 MB), the collections (37 MB) and the compiled libraries of cryptography
(15 MB), yaml (3 MB), markupsafe and cffi. `FSBPYR_CACHE_DIR` names another
directory to use.

Each user who runs it has a cache of their own. On an earlier build, a task on
localhost that became another user needed a writable cache for that user
(8 MB), and it failed for a user without one, where a venv did not. fsbpyr's
manual says the executable refuses to start (status 70) when its cache
directory is owned by another user or others may write to it.

## Security note

The executable is built with fsbpyr's `python-interpreter` setting, so that
Ansible can hand it module files to run on localhost. As fsbpyr's
documentation says, such an executable runs a Python file it is given, or a
program on its standard input, for whoever may start it. A sudo rule for
`fsbpyr-ansible` is a rule for `python`. A rule for one of its command links is
a rule for that command only if the caller cannot choose the arguments.

## Testing

`make smoke` builds the file and runs `tests/smoke.sh`. Its checks all run on
localhost, with the cache, `ANSIBLE_HOME` and temporary files under
`build/smoke`. There is one check per collection that `collections.yml` lists,
so their number grows with the list; the script ends with the line
`N of N checks passed`. All pass with the current build. They cover:

- `--version` of each of the nine commands, and that none writes on stderr.
- `ansible localhost` with `ping` (pipelining off and on), `command` and
  `setup`.
- `ansible-playbook` with ordinary tasks: fact gathering, tempfile, file,
  copy, template, lineinfile, stat, command, shell, a loop, `when`, block with
  rescue and always, a handler, assert and a file lookup.
- An async task that is polled, and one started with `poll: 0` and waited for
  with async_status.
- `ansible-vault` encrypt and decrypt, `ansible-inventory --list`,
  `ansible-doc ping`, `ansible-config dump --only-changed` and
  `ansible-galaxy collection init`.
- For each collection in `collections.yml`, one check that
  `ansible-galaxy collection list` shows it with that version, in the cache.
- A playbook with a module, a filter and a lookup of community.general, run
  with the `profile_tasks` callback of ansible.posix. When `collections.yml`
  lacks either collection, the script prints that it skips this check and
  does not count it.

Not tested with the current build: hosts over SSH, become, a comparison of
output with a venv, other machines and distributions, `ansible-console` and
`ansible-pull` beyond `--version`, and the plugins of the collections other
than the module, filter, lookup and callback named above.

On earlier builds: 128 command-line cases gave the same output as a venv,
apart from paths, versions and the differences above. SSH by key and by
password to a container worked. So did become through sudo in a container,
to root and to another user.

## Linting

`make lint` checks the repository's own files. Astral's ruff lints the Python
files (`ruff check`) and checks their format (`ruff format --check`), ty
checks their types, and shellcheck checks `tests/smoke.sh`. The Makefile pins
each tool in `RUFF_VERSION`, `TY_VERSION` and `SHELLCHECK_PY_VERSION` (the
PyPI package shellcheck-py, which ships shellcheck) and runs it with `uvx`:
uv fetches each version from PyPI at its first use, and nothing has to be
installed but uv and a Python for uv to run the tools on. Their settings are
in `ruff.toml` and `ty.toml`. The files that git ignores, among them the
fetched collections, `build/` and `dist/`, are not checked.

ty resolves the imports in the venv of `ansible-galaxy`, which `make lint`
makes first when it is missing, and takes the Python version from it. ruff
gets the version from `app/.python-version` through the Makefile.

## Licence

The files of this repository are under the MIT licence; see `LICENSE`. The
executable built from them contains ansible-core, which is licensed
GPL-3.0-or-later, and its dependencies under their own licences. It also
contains CPython, the libraries `fsbpyr inspect` lists as its components
(among them OpenSSL, SQLite and zlib), and fsbpyr's launcher, each under its
own licence.
