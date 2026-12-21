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
  fsbpyr reports for the built file. Without `libgcc_s.so.1` every command
  refuses to start; see
  [Compiled libraries that do not load](#compiled-libraries-that-do-not-load).
  The implicit localhost, the one that no inventory names, needs no other
  Python on the controller. A host of an inventory that uses the local
  connection needs a Python on the controller or the setting of
  [Localhost in an inventory](#localhost-in-an-inventory). Hosts reached over
  SSH need their own Python, as with any Ansible.

## Building

```sh
make build                          # dist/fsbpyr-ansible and one link per command
make smoke                          # build, then run tests/smoke.sh
make lint                           # check the Python files and the scripts of tests/
make pytest                         # run the tests of tests/ with pytest
make reproducible                   # build twice and compare the two files
make check                          # lint, pytest, smoke and reproducible
make images                         # fetch and build the container images
make containers                     # build, then run tests/containers.sh
make scale                          # build, then run tests/scale.sh
make clean                          # remove build/, dist/ and the fetched collections
make build FSBPYR=/path/to/fsbpyr   # use another fsbpyr than the one on PATH
make collection-add NAME=ansible.netcommon      # add a collection to collections.yml
make collection-update NAME=community.general   # pin it at its newest release
make collection-remove NAME=ansible.netcommon   # remove it
```

The last three start `collection.py`, and take `VERSION=X.Y.Z` and
`DRY_RUN=1` for its `--version` and `--dry-run`; see
[Adding, updating and removing a collection](#adding-updating-and-removing-a-collection).

`make build` writes `dist/fsbpyr-ansible` (50.8 MB with the first five
collections, see [Collections](#collections)) and the links
`dist/ansible`, `dist/ansible-playbook` and so on beside it. At the end it
prints the commands to deploy the file.

`make reproducible` runs `make build`, builds the same files once more into
`build/reproducible/fsbpyr-ansible`, prints the SHA-256 of both files and
fails when they differ. The two builds run one after the other, from the same
directory, on the same machine and with the same caches of uv and fsbpyr, so
a difference that only another path, machine, day or empty cache brings does
not show. With the current build they were the same, and the target took
6.7 s.

`make images` needs podman and the network. It is the one target that needs
a registry: podman fetches each image of the container suite that it does
not have, and builds the one of `tests/containers/Containerfile`, which also
needs Debian's mirror, when its tag is missing. `make containers` needs
podman and those images, and no network. `make scale` needs fsbpyr, uv and
about 7 GB of free memory, and stops before its checks with less than 8 GiB.
None of the three is part of `make check`; see
[The container suite](#the-container-suite) and
[The scale job](#the-scale-job).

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

The two forms behave alike. A command started in the named form sees its
link beside the executable as `sys.argv[0]`, as if it had been started
through that link: `fsbpyr-ansible ansible --version` shows the link as
`executable location`. `ansible-pull` starts `ansible` and `ansible-playbook`
from the directory of `sys.argv[0]`, so in either form it works from any
working directory while the links are beside the executable.

The commands also start with no locale variable in the environment, as under
`env -i`, cron or a systemd unit, and with `LANG=C`. As CPython does at its
start in a venv (PEP 538), when `LC_ALL` is not set and the environment
selects the C locale for `LC_CTYPE`, `app/fsbpyr_ansible/__init__.py` sets
`LC_CTYPE` to the first of `C.UTF-8`, `C.utf8` and `UTF-8` that the C library
accepts. It sets it in the environment, so the modules that Ansible starts on
localhost inherit it. `LC_ALL=C`, and a locale of another encoding such as
`en_US.ISO-8859-1`, stop every command with `ERROR: Ansible requires the
locale encoding to be UTF-8`, as in a venv.

`fsbpyr-ansible` has no options of its own. Started on a terminal without a
command, or with a first argument that is no command (`--help` and `--version`
too), it prints its usage and the commands on stderr and exits with status 2.
Two other forms run Python, because of the `python-interpreter` setting (see
the security note): `fsbpyr-ansible PATH [ARGUMENT...]`, with a `/` in PATH,
runs that Python file; `fsbpyr-ansible` alone with a pipe on stdin runs the
program it reads from the pipe, and waits while the pipe stays open.

A link with any other name than the nine commands acts as `fsbpyr-ansible`
does, under its own name. It does not start a command by itself.

### Localhost in an inventory

Ansible runs the modules of the implicit localhost with the Python that runs
Ansible itself, here the executable. A host that an inventory names goes
through Ansible's interpreter discovery instead, also when it uses the local
connection: `-i localhost, -c local`, `localhost ansible_connection=local` in
an inventory file, or `hosts: all` with `connection: local`. On a controller
without a Python, its modules fail with `The module interpreter
'/usr/bin/python3' was not found.` This is Ansible's own rule, and a venv
follows it too; it only always has a Python at hand.

To make such a host run its modules with the executable, give it, or its
group, this variable, for example in an inventory file:

```ini
localhost ansible_connection=local ansible_python_interpreter="{{ ansible_playbook_python }}"
```

`-e ansible_python_interpreter=...` and the environment variable
`ANSIBLE_PYTHON_INTERPRETER` are the wrong tools when the play also has hosts
reached over SSH: `-e` overrides the variable for every host, and the
environment variable applies to every host without a value of its own.

`ansible-pull` without `-i` runs its playbook on the implicit localhost and
needs no Python.

### Many copies at once

fsbpyr limits how many copies of the executable one user runs at once. It
counts every start of the file, through any link or name, and the copies of
each user apart. Each module that Ansible runs on the implicit localhost, or
on a host whose `ansible_python_interpreter` is the executable, is a copy.
Ansible's workers are not: they are forks of the command and share its copy.
The default limit is 4 per CPU that the process may run on, plus 16, at least
64 and at most 1024, so 112 on 24 CPUs. The environment variable
`FSBPYR_MAX_INSTANCES` sets it, at most 4096; `0` turns it off, and other
starts then do not count that copy. There is no build setting. A start
beyond the limit exits with status 70 and prints this line, N being the
limit:

```
fsbpyr: refusing to start: N copies of this app are running already, as many as this user may run at once (does the app keep starting itself?); if it needs more, set FSBPYR_MAX_INSTANCES to a higher number
```

A module refused so fails its task with `Module result deserialization
failed: No start of json char found`; the line is in the task's
`module_stderr`, and its `rc` is 70.

When the caller's environment has no `FSBPYR_MAX_INSTANCES`, or an empty one,
`app/fsbpyr_ansible/__init__.py` sets it to 4096 in the command's
environment. The modules that the command starts on the controller, through
the local connection, inherit it, and so do the programs that their tasks
run. A value the caller set is kept. With the current build, a play of 100
hosts with the local connection and the executable as their Python, each
running `sleep 2`, with `-f 100` and a default limit of 64 (under
`taskset -c 0-11`), passed on all 100 hosts. With `FSBPYR_MAX_INSTANCES=20`
set by the caller it failed on 81 hosts, with the line above for 20 copies.
The build before, which set no value, failed on 37 hosts of that play; how
many fail depends on how the starts of the modules overlap.

The command itself is checked against its caller's environment, before
Python starts. A command started while many copies run, such as a second run
from cron or a CI job beside a play with many forks, is refused at the default
limit unless its caller sets `FSBPYR_MAX_INSTANCES`. With the current build,
while such a play ran 100 modules, `ansible --version` under
`taskset -c 0-11` exited with status 70 and the line above for 64 copies, and
with `FSBPYR_MAX_INSTANCES=4096` it started.

sudo with its `env_reset` default does not pass the variable on: a module run
through become with sudo sees none, and its copies count for the user it
becomes, at that user's default limit. `environment:` on the play or on the
task reaches the module:

```yaml
- name: A task as another user
  ansible.builtin.command: id -un
  become: true
  become_user: worker
  environment:
    FSBPYR_MAX_INSTANCES: "4096"
```

With the current build in a Debian 13 container, as root becoming another
user through sudo, pipelining off and on, a module saw no value without that
setting, and 4096 with it on the task or on the play. A play of 100 such hosts
with `-f 100` and a default limit of 64 failed on 36 or 37 hosts in a run
without it, and on none with it on the play.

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
starts `ansible` and `ansible-playbook` from the directory of `sys.argv[0]`,
and the SSH password helper starts `ansible` from there, or else from PATH.
That is the directory of the link a command was started through, and in the
named form the directory of the executable's file, with symlinks resolved.
Where `ansible` is missing there, `ansible-pull` stops with status 250,
`Unexpected Exception, this is probably a bug: [Errno 2] No such file or
directory: 'DIR/ansible'` and a traceback, DIR being that directory.

To check that the target has the libraries the compiled extensions need:

```sh
FSBPYR_SELFTEST=natives "$DEST"/fsbpyr-ansible
```

On the build machine, with the first five collections, this printed `fsbpyr
selftest: all natives load (4 extensions)` and exited with status 0; with the
current build, `(7 extensions)`. It checks the machine's libraries, not the
cache; see
[Compiled libraries that do not load](#compiled-libraries-that-do-not-load).
The current build was built and run on Debian 13 on x86-64 with glibc 2.41,
and run in the containers of [The container suite](#the-container-suite) and
the Debian 13 containers that this README names; on no other machine or
distribution.

## How it differs from Ansible in a venv

Compared with ansible-core 2.22.1 installed in a venv from the same lock file:

1. `ansible-test` is not included (see the next section).
2. `PYTHON*` environment variables are ignored, except `PYTHONUNBUFFERED`:
   fsbpyr isolates the embedded Python from the machine's in every app.
   `PYTHONWARNINGS`, `PYTHONHASHSEED` and `PYTHONPATH` have no effect, nor
   has `PYTHONCOERCECLOCALE` on the locale coercion of
   [Running the commands](#running-the-commands).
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
6. Modules on the implicit localhost run with the executable itself as their
   Python interpreter, with and without pipelining. A host of an inventory
   gets Ansible's interpreter discovery, also with the local connection, as
   in a venv; see [Localhost in an inventory](#localhost-in-an-inventory).
7. A command refuses to start, with status 70, when cryptography's compiled
   library does not load, where Ansible itself goes on without it; see
   [Compiled libraries that do not load](#compiled-libraries-that-do-not-load).
8. Every copy of the executable, a module on localhost too, counts against
   fsbpyr's limit of copies per user, and the commands set
   `FSBPYR_MAX_INSTANCES=4096` in their environment when the caller set
   none; see [Many copies at once](#many-copies-at-once).

ansible-core is not modified. The commands start through
`app/fsbpyr_ansible/__init__.py`, which adds the directory of the packed
collections to `sys.path`, sets the warning filter, loads cryptography's
compiled library or refuses to start, sets `FSBPYR_MAX_INSTANCES` when the
caller set none, coerces the C locale as CPython does, makes `sys.argv[0]` of
the named form the command's link beside the executable (both in
[Running the commands](#running-the-commands)), and then calls each command's
own `main()`.

## What is inside and what is not

Inside: ansible-core 2.22.1, its locked dependencies (cffi 2.1.1, cryptography
51.0.1, jinja2 3.1.6, markupsafe 3.0.4, packaging 26.4, pycparser 3.12, pyyaml
6.0.5, resolvelib 1.2.1), CPython 3.14.11, the small package in `app/`, the
collections of the next section and the Python libraries of the extra
`collections` of `app/pyproject.toml`, which their `requirements.txt` name
(see [Python libraries](#python-libraries)), with what those require.
`fsbpyr inspect dist/fsbpyr-ansible` shows what a given file contains and the
commit it was built from.

For community.docker, `app/pyproject.toml` adds requests 2.34.2, which
brought into `app/uv.lock` what it requires: certifi 2026.11.20,
charset-normalizer 3.5.3, idna 3.22 and urllib3 2.8.1. charset-normalizer
has two compiled modules, which need only the C library. certifi's CA bundle
is a file, and fsbpyr unpacks certifi into the cache at its first import
(0.2 MB). community.docker carries its own copy of the Docker SDK for Python,
which needs requests; its modules that talk to the daemon through that copy,
`docker_host_info` among them, and the inventory plugin `docker_containers`
use it. Not inside: the Docker SDK for Python itself (the PyPI package
docker), which the modules `docker_config`, `docker_node`,
`docker_node_info`, `docker_secret`, `docker_swarm`, `docker_swarm_info`,
`docker_swarm_service` and `docker_swarm_service_info` and the inventory
plugin `docker_swarm` need, and paramiko, which the collection's
documentation names for a daemon reached over SSH without `use_ssh_client`.
`ansible localhost -m community.docker.docker_swarm_info` fails with `Failed
to import the required Python library (Docker SDK for Python:
docker>=5.0.0)`.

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

community.docker's module `docker_host_info`, run on localhost, and its
inventory plugin `docker_containers`, which runs in the command, get as far as
the Docker daemon with the requests inside (see
[What is inside and what is not](#what-is-inside-and-what-is-not)). On the
build machine, where no daemon runs, both stopped at the connection:
`Error connecting: Error while fetching server API version: ('Connection
aborted.', FileNotFoundError(2, 'No such file or directory'))`. They have not
been run against a daemon.

### Adding, updating and removing a collection

```sh
./collection.py add ansible.netcommon                      # its newest release
./collection.py add ansible.netcommon --version 8.8.1      # that release
./collection.py update community.general                   # to the newest
./collection.py update community.general --version 14.0.0  # to that release
./collection.py remove ansible.netcommon
./collection.py remove ansible.netcommon --dry-run         # a dry run
```

`make collection-add NAME=ansible.netcommon VERSION=8.8.1 DRY_RUN=1`, and so
`make collection-update` and `make collection-remove`, start the script with
those arguments. `VERSION` and `DRY_RUN` may be left out; any `DRY_RUN` but
an empty one makes a dry run, and `VERSION` with `collection-remove` is a
usage error. The three variables are not in the environment of the tools
that the script starts.

The script is Python, started through `uv run --script`: uv runs it on an
installed Python 3.14 or later, downloading none, with the libraries packaging
and PyYAML from PyPI in an environment of its own. It works on the files of
its own directory, from whatever directory it is started, and imports
`collection_text.py` from there. It needs what the build needs, uv included,
and access to Ansible Galaxy, and to PyPI after the answer. In this order, it:

1. Refuses, with status 2, a name that is not of the form
   `namespace.collection` and a version that is no semantic version such as
   `6.1.0` or `7.0.0-beta.1`.
2. Reads `collections.yml`, `app/pyproject.toml`, `app/uv.lock` and
   `CHANGELOG.md`, and stops with one line and status 1, before any tool
   runs, when `collections.yml` or the extra `collections` is not in the form
   it edits (see [Editing collections.yml by hand](#editing-collectionsyml-by-hand)
   and [Python libraries](#python-libraries)), when `CHANGELOG.md` has no
   `## [Unreleased]`, on `add` of a collection that `collections.yml` lists,
   and on `update` or `remove` of one that it does not list. `update` with
   the version that the file pins ends here with `Nothing to change:
   collections.yml pins NAME VERSION.` and status 0.
3. Makes the venv of the `ansible-galaxy` of the locked ansible-core, as the
   build does.
4. For `add` and `update` without `--version`, fetches the collection alone,
   to learn its newest release. An `update` that finds the release pinned
   ends here with `Nothing to change: NAME VERSION is the newest release.`
   and status 0.
5. Resolves, with that `ansible-galaxy` and into a temporary directory,
   `collections.yml` with the collection at that version, added at the end or
   in its place; for `remove`, `collections.yml` as it is. As in the build,
   nothing is written to `~/.ansible`.
6. Makes the new `collections.yml` from the collections fetched (see below),
   and the new extra `collections` of `app/pyproject.toml` from the
   `requirements.txt` of each collection of the new list.
7. Prints the plan: the changes to `collections.yml` and `app/pyproject.toml`
   as unified diffs, the notes described below, and a line that says that
   `app/uv.lock` and `CHANGELOG.md` follow from `uv lock`, which runs only
   after the answer. A dry run ends here, with `Dry run: nothing was
   changed.` and status 0.
8. Asks `Apply these changes and run "make smoke"? [y/N]`. Any answer but
   `y` or `yes`, in capitals too, and the end of the input end the run with
   `collection.py: nothing was changed` and status 1.
9. Runs `uv lock` on the new `app/pyproject.toml` beside the present
   `app/uv.lock`, in the temporary directory, and makes the entries of
   `CHANGELOG.md`. It prints the packages that enter, change in or leave
   `app/uv.lock`, and the diff of `CHANGELOG.md`.
10. Reads the four files again and writes them. When one of them is no
    longer as in step 2, as when another run wrote it in the meantime, it
    writes nothing and stops with `collection.py: collections.yml changed
    after this run read it; nothing was written, run again` and status 1.
11. Has the build fetch the collections of the new `collections.yml`, as
    `make build` does, and checks that these are the collections that the
    plan was made from: the same names, each with a byte-identical
    `MANIFEST.json`, which holds the SHA-256 of the collection's
    `FILES.json`, the list of its files with their checksums. Then it runs
    `make smoke`, and prints `Done: review the changes with git diff;
    nothing is committed.`

Until step 10 nothing tracked is written: the script writes only its
temporary directory and, as the build does, `build/galaxy`. A dry run needs
Galaxy and does not run `uv lock`; it needs PyPI only for the script's own
libraries, which uv keeps in its cache. A real run fetches the listed
collections from Galaxy twice, in steps 5 and 11.

`make smoke` fails for a collection of `collections.yml` that no check runs a
plugin of, and for a Python library of `app/pyproject.toml` that
`tests/smoke/libraries.py` does not call, with a line that names the file to
edit; see [Testing](#testing). So `add` ends with a failed `make smoke`, its
changes left in place, until a `plugin_check` that runs a plugin of the new
collection is written in `tests/smoke.sh` and a call of each library it
brings in `tests/smoke/libraries.py`; then `make smoke` passes. An `update`
that brings a library ends so too, and so does a `remove` that leaves a
collection whose check needs the one removed: in a copy of the repository
without community.docker in `collections.yml`,
community.library_inventory_filtering_v1, which community.general also
requires, failed for want of a check.

In a copy of the repository, before `make smoke` failed so,
`add ansible.netcommon` answered `y` took 7 minutes, making the venv of
`ansible-galaxy` first, and passed 59 of 59 checks. `uv lock` added 11
packages for the seven lines of its `requirements.txt`, and the executable
grew to 73.9 MB, with `libstdc++.so.6` and `libz.so.1` among the libraries
that fsbpyr says the target needs. `remove ansible.netcommon` answered `y`
after it took 149 s and passed 58 of 58 checks, and `git diff` then showed
the new entries of `CHANGELOG.md` only.

The new `collections.yml`:

- A collection added goes at the end of the file. It is the maintainer's
  entry, and leaves only by `remove`.
- Each collection fetched that the file does not list goes after it, pinned
  too, with the comment `# required by NAME; listed so that its version is
  pinned` directly above it. An entry with that comment stays only while a
  collection of the list requires it: its comment is written anew from the
  fetched `MANIFEST.json` files at every run, and an entry that no collection
  of the list requires any more goes, with its comment.
- Every other entry keeps its place and its version: the pins of the other
  collections never move. When the collection requires another release of a
  listed one, or a listed one another release of it, `ansible-galaxy` stops
  with its own error and the script with `collection.py: ansible-galaxy
  failed with exit status 1`. With ansible.netcommon 8.8.1 listed, which
  requires `ansible.utils:>=3.0.0`, `update ansible.utils --version 2.12.0`
  stopped so after 161 s, with `Could not satisfy the following
  requirements:` and the two. Update the other collection first, or give
  `--version` of a release that fits.
- Other comments and blank lines stay where they are.

`remove` takes the collection out, with each entry with the comment that only
it required. It refuses, after the resolve, a collection that a remaining one
requires (`collection.py: NAME is required by A and B`), and a removal that
would leave the file without a collection. The libraries that only its
`requirements.txt` named leave the extra, and `uv lock` takes out of the lock
what nothing requires any more. `dependencies` is not touched, and the plan
says so, with the libraries it names: `Not touched: "dependencies" of
app/pyproject.toml (ansible-core, requests); remove by hand what only NAME
needed.` requests, for one, was added for community.docker.

A run that would take out of `app/uv.lock` a package that `fs-packages` under
`[tool.fsbpyr]` names, which fsbpyr then refuses to build, is refused after
`uv lock`, and nothing is written. `remove ansible.utils` ends so, with
`collection.py: app/pyproject.toml: fs-packages names ttp, which these
changes take out of app/uv.lock; take it out of fs-packages, then run again`.

Only `requirements.txt` adds libraries. Of it, the script skips option lines
(those that start with `-`, such as `-r`, `-e` or `--index-url`), lines that
are no plain PEP 508 requirement, requirements by URL, and `ansible`,
`ansible-core` and `ansible-base`; a backslash at the end of a line continues
it, unless the line holds only a comment, as pip reads the file, and the
options after a requirement, such as `--hash=...`, are dropped.
For each collection that the run adds or updates, the plan lists the lines
skipped under `Not added, from the requirements.txt of NAME VERSION:`. It
adds every other library, those that only the modules on target hosts need
included: `requirements.txt` does not tell the two apart, so these are packed
too. `meta/ee-requirements.txt` is not read into the lock. For each
collection that the run adds or updates, the plan names the libraries of
that file that the present `app/uv.lock` lacks. With ansible.netcommon
added, which brought paramiko, `update community.docker --version 5.4.0
--dry-run` printed `Not read: meta/ee-requirements.txt of community.docker
5.4.0 names docker, which app/uv.lock does not have`. `bindep.txt` and the
documentation are not read.

The entries of `CHANGELOG.md` go under `## [Unreleased]`: one for each
collection added, updated or removed, under `### Added`, `### Changed` and
`### Removed`, each made when it is missing, and one for the Python libraries
that leave the extra and the lock. The entry of a collection names the
libraries of its `requirements.txt` that enter the lock. Entries are only
added: a collection added and removed again before a release leaves both
entries, which the maintainer deletes.

The script does not commit. When a tool fails before the writes (make,
`ansible-galaxy` or uv: an unknown collection or version, a conflict with a
pin), it prints the tool's output, then `collection.py: TOOL failed with exit
status N`, and leaves the four files as they were. So does a SIGINT, SIGTERM
or SIGHUP to the script before the writes, with status 130, 143 or 129. When
a write fails, the files written before it get their old texts back, and the
line ends with `are as they were`. When the
build's fetch fails or differs from the plan, `make smoke` fails, or a
SIGINT, SIGTERM or SIGHUP comes while they run, the script leaves its
changes in place and prints how to undo them, which also works after a
passed run and discards other uncommitted changes to the four files too:

```sh
git checkout -- collections.yml app/pyproject.toml app/uv.lock CHANGELOG.md
```

### Python libraries

`app/pyproject.toml` has two lists of Python libraries. `dependencies`
belongs to the maintainer: ansible-core, and the libraries added by hand, now
requests. The extra `collections`, under `[project.optional-dependencies]`,
belongs to `collection.py`, which never writes `dependencies`. It writes the
extra anew at every run from the `requirements.txt` of the collections that
`collections.yml` lists: one line per requirement, sorted by name, with the
collections that name it in a comment, or `collections = []` when there is
none. It edits the extra only in that form. `extras = ["collections"]` under
`[tool.fsbpyr]` has fsbpyr pack the extra, and `uv lock` locks both lists in
`app/uv.lock`.

To add a library by hand, such as jmespath, which community.general's
`json_query` filter needs and which is not inside: add it to `dependencies`,
run `UV_PYTHON_DOWNLOADS=never uv lock --project app`, then `make build`, and
write a call of it in `tests/smoke/libraries.py`, without which `make smoke`
fails.
requests, for community.docker, which has no `requirements.txt` and names its
libraries in `meta/ee-requirements.txt`, was added so, with
`UV_PYTHON_DOWNLOADS=never uv add --project app --no-sync requests`, which
does both steps.

`uv lock` may run code of a library: of one that PyPI has only as source, it
runs the build to learn what the library requires. Without uv's cache,
`uv lock` with docopt 0.6.2 in the extra ran docopt's setuptools to prepare
its metadata, and locked it. This is why the script runs `uv lock` only after
the answer: until then, no code of a library that a downloaded
`requirements.txt` names has run. Whether fsbpyr packs a library that has no
wheel was not tried.

### Editing collections.yml by hand

`collection.py` edits `collections.yml` only in the form that it writes:

```yaml
# comments and blank lines
collections:
  - name: ansible.posix
    version: 2.2.2
  # required by community.docker and community.general; listed so that its version is pinned
  - name: community.library_inventory_filtering_v1
    version: 1.1.5
```

After the line `collections:` come only `  - name: NAMESPACE.COLLECTION`,
each directly followed by `    version: X.Y.Z`, comment lines and blank
lines, every name once and at least one entry. Another form is refused before
any tool runs, with one line that names the line, where one is to blame, and
the form expected.

The build accepts more: any form of an `ansible-galaxy` requirements file,
and an entry without a `version`, which gets the newest release at the time
of the fetch. So to remove, pin or update a collection, or to add one,
without the script, edit `collections.yml` and run `make build`; to use the
script again afterwards, bring the file back into its form. A hand edit
leaves the libraries and `CHANGELOG.md` to the maintainer: the libraries of a
collection added by hand are not packed until the script runs again, which
writes the extra anew from the `requirements.txt` of every listed collection.
Deleting the comment `# required by ...` above an entry makes it the
maintainer's: the script then keeps it when no collection requires it any
more. A comment of that form that names anything but collections, such as
`# required by the site playbook; listed so that its version is pinned`, is
an ordinary comment, and its entry the maintainer's.

## The cache

At its first start for a user, the executable unpacks the ansible package,
the collections and the compiled libraries into
`${XDG_CACHE_HOME:-~/.cache}/fsbpyr-ansible`. With the first five collections,
a first `ansible --version` unpacked 62 MB in 5,742 files: the ansible package
(8 MB), the collections (37 MB) and the compiled libraries of cryptography
(15 MB), yaml (3 MB), markupsafe and cffi. `FSBPYR_CACHE_DIR` names another
directory to use. The library ttp reads files next to its own module and is
unpacked too, at its first import, which the parser `ansible.utils.ttp` makes
(0.3 MB). ttp then writes the file `ttp_dict_cache.pickle` beside them, as it
does in a venv's `site-packages`.

Each user who runs it has a cache of their own, and so has a user that a task
on localhost becomes: the module runs as that user with the executable as its
Python, which unpacks the ansible package into that user's cache (8 MB in 813
files with the current build). For a user without a writable home, such as
`nobody` with the home `/nonexistent`, the task fails with `Module result
deserialization failed: No start of json char found`. The cause is only in
the task's `module_stderr`, which ends with:

```
_fsbpyr.CacheError: cannot extract ansible into /nonexistent/.cache/fsbpyr-ansible: [Errno 13] Permission denied: '/nonexistent'; set FSBPYR_CACHE_DIR to a writable directory
```

Each of two settings of the task made it pass, with the current build, run as
root with become through sudo in a Debian 13 container, pipelining off and
on: `FSBPYR_CACHE_DIR` in the task's environment, naming a directory that the
user may create, which the executable then creates with mode 0700, owned by
that user; or, where the machine has a Python, `ansible_python_interpreter:
/usr/bin/python3`.

```yaml
- name: A task as nobody
  ansible.builtin.command: id -un
  become: true
  become_user: nobody
  environment:
    FSBPYR_CACHE_DIR: /tmp/nobody-cache
```

fsbpyr's manual says the executable refuses to start (status 70) when its
cache directory is owned by another user or others may write to it.

### Compiled libraries that do not load

The system's loader loads the compiled libraries from the cache. From a cache
on a file system mounted `noexec` none of the seven loads, and without
`libgcc_s.so.1` those of cryptography and rpds do not. Ansible catches the
`ImportError` and goes on without the library. With the build before the
check that follows, `ansible --version` showed `pyyaml version = 6.0.5
(without libyaml)` on a `noexec` cache, `ansible-vault encrypt` stopped with
`ansible-vault requires the cryptography library in order to function` in
both cases, and `ansible localhost -m ping` passed.

Every command imports cryptography's compiled library at its start, so
`app/fsbpyr_ansible/__init__.py` loads it first, and the command refuses to
start when that fails: it prints one line on stderr and exits with status 70,
the status of fsbpyr's own refusals. With the current build in Debian 12
containers, each of the nine commands with `--version`, the named form,
`ansible localhost -m ping`, `ansible-playbook` and `ansible-vault encrypt`
did so, in both cases. On a `tmpfs` mounted `noexec` at `/c`, with
`FSBPYR_CACHE_DIR=/c`, fsbpyr's message names the mount and what to do
(HASH stands for a directory name of the build):

```
fsbpyr-ansible: cannot start: cryptography does not load: /c/runtime/HASH/site/cryptography/hazmat/bindings/_rust.abi3.so: failed to map segment from shared object; the native cache /c is on a noexec mount, set FSBPYR_CACHE_DIR to another directory
```

With a library directory that lacked `libgcc_s.so.1`, the line ends with
what to do. fsbpyr adds the glibc versions to the loader's message; they are
not the cause:

```
fsbpyr-ansible: cannot start: cryptography does not load: libgcc_s.so.1: cannot open shared object file: No such file or directory; the build requires glibc 2.34, this system has glibc 2.36; install the missing library
```

Another cause is printed as the loader gives it, with nothing added: with an
empty file in place of `libgcc_s.so.1`, the line ends with
`/lib/x86_64-linux-gnu/libgcc_s.so.1: file too short`.

The check is in the commands only. A module that the executable runs on
localhost as its Python is not checked: when its cache is on a `noexec`
mount, because the home of the user that a task becomes is there or because
`FSBPYR_CACHE_DIR` in the task's environment names such a directory, the
module runs without the compiled libraries and without a message. With the
current build, the command's cache on an ordinary file system, `command` and
`copy` passed in a Debian 12 container with the tasks' `FSBPYR_CACHE_DIR` on
a `noexec` `tmpfs`; so did `command`, `setup` and `copy` in a Debian 13
container, as root becoming through sudo a user whose home was on such a
`tmpfs`, pipelining off and on. The executable run as Python with either
cache had pyyaml without libyaml.

`FSBPYR_SELFTEST=natives` names a missing `libgcc_s.so.1`, together with the
two libraries that need it, and exits with status 1. It does not load from
the cache: on the `noexec` cache it printed `fsbpyr selftest: all natives
load (7 extensions)` and exited with status 0.

## Security note

The executable is built with fsbpyr's `python-interpreter` setting, so that
Ansible can hand it module files to run on localhost. As fsbpyr's
documentation says, such an executable runs a Python file it is given, or a
program on its standard input, for whoever may start it. A sudo rule for
`fsbpyr-ansible` is a rule for `python`. A rule for one of its command links is
a rule for that command only if the caller cannot choose the arguments.

## Testing

`make smoke` builds the file and runs `tests/smoke.sh`. Its checks all run on
localhost. It prints one line per check: `ok   NAME`;
`FAIL NAME (status N, log: PATH)`, followed by the last 20 lines of that log;
or `skip NAME (REASON)` for a check that cannot run on the machine. At the end
it prints `failed: NAME` for each check that failed, and last the line
`N of M checks passed`, with `, K skipped` added when checks were skipped. The
same result, with the name, time and status of each check and the path of its
log, is in `build/smoke/junit.xml`. The script exits with status 0 when no
check failed, 1 when one did, 2 when it stopped before the first check, and
130 when it was interrupted with SIGINT, SIGTERM or SIGHUP.

The script removes the caller's variables named `ANSIBLE_*`, `FSBPYR_*`,
`GIT_*`, `DOCKER_*`, `XDG_*` and `LC_*`, and `LANG`, `LANGUAGE`, `NO_COLOR`
and `FORCE_COLOR`, before the checks: each of them changes what Ansible, git,
community.docker or a check without a locale variable does. Other variables
of the caller are kept. It has Ansible read an empty `ansible.cfg`, and
starts the checks in `build/smoke/work`, with the home directory, the cache,
`ANSIBLE_HOME` and all temporary files under `build/smoke`. It also turns off
the limit of copies described in
[Many copies at once](#many-copies-at-once), with
`FSBPYR_MAX_INSTANCES=0`, so that what else the user runs does not count; the
checks of that limit set it themselves. Each run removes `build/smoke` first,
so the first start into an empty cache is tested every time, and leaves it in
place afterwards, so that the logs of a failure can be read.

Each check reads its input from `/dev/null`, and each must end within
`CHECK_TIMEOUT` seconds, 120 unless the environment sets another whole number
above 0; on any other value the script prints one line and exits with status
2 before the first check. A check that takes longer gets SIGTERM with
everything it started, SIGKILL 2 seconds later, and fails with status 124. A
command that waits for input at the terminal is ended so too. What a check
leaves running when it ends gets SIGKILL then, unless it was started in a
session of its own, as `setsid` does.

The versions the checks expect come from the files that pin them: that of
ansible-core from `app/uv.lock`, those of the collections from
`collections.yml`. The executable itself reads them, with `tests/expected.py`,
in its first start of the run. `collections.yml` may use any form of an
`ansible-galaxy` requirements file, but each entry must name a collection as
`namespace.collection`. On one that does not, such as an entry by URL, the
script prints one line and exits with status 2 before any check. Without an
executable `dist/fsbpyr-ansible` it prints one line that names `make build`
and exits with status 2.

The script needs bash 4.4 or later, coreutils, grep and sed, and git for the
two checks of `ansible-pull`, which are skipped without it. It needs no Python
but the executable. It keeps its files in `build/smoke`, or in
`TEST_STATE/smoke` when the variable `TEST_STATE` names another directory, and
writes nothing into the repository besides, so it also runs on a repository
mounted read-only. A relative `TEST_STATE` is taken from the working
directory. When the script cannot create that directory, or its path has a
space, at which Ansible splits some paths of the checks, it prints one line
and exits with status 2. `make containers` runs it so in four distributions,
as root and with `--user nobody`, with the two checks of `ansible-pull`
skipped, as the images have no git; see
[The container suite](#the-container-suite). By hand, from the repository's
root:

```sh
podman run --rm --network=none --pull=never --security-opt label=disable \
    -v "$PWD:/r:ro" --tmpfs /state:rw,exec,mode=1777 -e TEST_STATE=/state \
    registry.suse.com/bci/bci-base:15.7 bash /r/tests/smoke.sh
```

`make pytest` runs the tests of `tests/` with pytest: those of `tests/lib.sh`,
the harness of `tests/smoke.sh`, which run small suites beside a stand-in
executable; those of `tests/expected.py`; those of `collection_text.py`;
those of `collection.py`, which run the script as a process in a temporary
directory, with the stand-ins of `tests/stubs/` for make, uv and
`ansible-galaxy` and without the network, and the real make on the targets
of the Makefile; and those of `tests/test_docs.py`, which read `README.md`
and `CHANGELOG.md` without their code blocks, code spans, marks of emphasis
and link targets: every version that `README.md` states directly after the
name of a distribution of
`app/uv.lock` or of a collection of `collections.yml` must be the pinned one,
`README.md` must state that of ansible-core, and `CHANGELOG.md` must state
the pinned versions of ansible-core and of each collection, as in
`ansible-core 2.22.1`. uvx fetches pytest, at the version the Makefile pins in
`PYTEST_VERSION`, and the libraries that the header of `collection.py` names,
packaging and PyYAML, from PyPI at the first run. The tests run on the Python of
`app/.python-version`, leave no cache and no bytecode in the repository, and
write their result to `build/pytest/junit.xml`. `make check` runs `make lint`,
`make pytest`, `make smoke` and `make reproducible`, in that order: the gate
before a commit. `make containers`, after `make images` once, and
`make scale` run apart from it.

There is one smoke check per collection that `collections.yml` lists, so their
number grows with the list. With the current build, `make smoke` ran 88
checks, which all passed, in 54 s with the build. They cover:

- `--version` of each of the nine commands: through its link, through its
  link with no locale variable in the environment, and in the named form,
  where its `executable location` must be its link beside the executable.
  Through the links, none writes on stderr.
- `ansible localhost` with `ping` (pipelining off and on, with no locale
  variable, and with `LANG=C`), `command` and `setup`.
- `setup` on a host of an inventory file with the local connection and
  `ansible_python_interpreter` set to `{{ ansible_playbook_python }}`, which
  must report the executable as the module's Python.
- `setup` on localhost, whose module must see `FSBPYR_MAX_INSTANCES=4096`
  when the caller's environment has none or an empty one, and the caller's
  value, 1000, when it has one.
- `ansible-playbook` with ordinary tasks: fact gathering, tempfile, file,
  copy, template, lineinfile, stat, command, shell, a loop, `when`, block with
  rescue and always, a handler, assert and a file lookup.
- An async task that is polled, and one started with `poll: 0` and waited for
  with async_status.
- `ansible-vault` encrypt and decrypt, `ansible-inventory --list`,
  `ansible-doc ping`, `ansible-config dump --only-changed` and
  `ansible-galaxy collection init`.
- `ansible-pull` of a playbook from a git repository that the script makes,
  through the link and in the named form, both started in a directory without
  links. When git is not installed, these two checks are skipped.
- `fsbpyr-ansible` with no argument, with `bogus`, `--help` and `--version`,
  and with `python_file.py` in the directory of that file: each exits with
  status 2, its usage on stderr and nothing on stdout. Given the path of
  `tests/smoke/python_file.py` and two arguments, it runs the file, with the
  executable as `sys.executable`, and alone with a pipe on stdin it runs the
  program on the pipe, with the same `sys.executable`. A link of another name
  shows the usage under its own name, and with the arguments
  `ansible --version` starts that command. Each of the nine links starts
  with a Python file as its argument, and none runs it.
- `ansible --version` with `PYTHONPATH` naming a directory with a
  `sitecustomize.py` and with `PYTHONWARNINGS=error`, which must succeed
  without running the file, and its output, which must show the ansible
  package in the cache and the executable as the Python.
  `FSBPYR_SELFTEST=natives` must report that all natives load.
- The exit statuses of a play with a failed task (2), of a playbook that is
  no YAML (4), of `ansible-vault view` with another password (1), and of a
  play that gets SIGINT while its task runs (99, `User interrupted
  execution`).
- Four first starts at once into one empty cache: each must succeed, and the
  cache must have one unpacked copy. A file of the cache changed after the
  unpacking must be restored at the next start, which says so on stderr.
- A play on 8 hosts of an inventory with the local connection and the
  executable as their Python, with `-f 8`: it must pass at the default limit
  of copies, and fail with fsbpyr's line when the caller sets
  `FSBPYR_MAX_INSTANCES=4`. The copies that the user runs beside the smoke
  test count too: the first can then fail, and the second pass, for them.
- `ansible-config dump` in a directory that others may write to, whose
  `ansible.cfg` it must ignore with a warning; a failing task with `no_log`,
  whose arguments must not show, also with `-v`; a variable that
  `ansible-vault encrypt_string` encrypted with a vault ID, which a playbook
  must read with that ID; `ansible-vault rekey` to a password that a script
  prints, and `view` with that script; and `ansible-console localhost`, which
  must run `ping` read from stdin.
- For each collection in `collections.yml`, one check that
  `ansible-galaxy collection list` shows it with that version, in the cache.
- A collection community.general on `ANSIBLE_COLLECTIONS_PATH`, in
  `tests/smoke/user_collection`, whose filter `dict_kv` must be used in place
  of the packed one's, and `ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false`, with
  which that filter must not be found. When `collections.yml` lacks
  community.general, these two checks are skipped.
- A playbook with a module, a filter and a lookup of community.general, run
  with the `profile_tasks` callback of ansible.posix. When `collections.yml`
  lacks either collection, this check is skipped.
- A playbook that parses text with `ansible.utils.cli_parse` and the parser
  `ansible.utils.ttp`, and checks the parsed values. When `collections.yml`
  lacks ansible.utils, this check is skipped.
- `ansible localhost -m community.docker.docker_host_info`, and
  `ansible-inventory --list` with `ANSIBLE_INVENTORY_UNPARSED_FAILED=1` and
  `tests/smoke/inventory.docker.yml`, an inventory of the plugin
  `community.docker.docker_containers`. Each passes when it succeeds or stops
  at the connection to the Docker daemon (`Error while fetching server API
  version`), which the machine need not run; a missing Python library fails
  it. When `collections.yml` lacks community.docker, these two checks are
  skipped.
- A playbook that makes an Ed25519 key, a signing request and a self-signed
  certificate with modules of community.crypto and reads the certificate with
  `community.crypto.x509_certificate_info`, and
  `ansible-doc -t inventory community.docker.docker_containers`, whose text
  must have the doc fragment of community.library_inventory_filtering_v1.
  Each is skipped when `collections.yml` lacks a collection it runs.
- `tests/smoke/libraries.py`, run by the executable with `app/pyproject.toml`,
  which calls each Python library of `dependencies` and of the extra
  `collections` but ansible-core, with a file it ships beside its modules
  where it has one: requests with certifi's certificates, jsonschema with the
  meta-schema of Draft 2020-12, netaddr with its registry of the IEEE, and
  textfsm, ttp and xmltodict with a parse. It prints `ok   NAME` or
  `FAIL NAME: REASON` for each, and fails for a library it has no call for,
  with `FAIL NAME: tests/smoke/libraries.py has no call for it`.
- Last, for each collection of `collections.yml` that no `plugin_check` of
  `tests/smoke.sh` ran a plugin of, a check `a plugin of NAME` that fails with
  `tests/smoke.sh has no plugin_check for NAME that ran: add one that runs a
  plugin of it and needs no collection that collections.yml lacks`. A
  `plugin_check` that is skipped, because `collections.yml` lacks a
  collection it runs, runs no plugin.

Not tested with the current build: hosts over SSH other than the container's
own of [The container suite](#the-container-suite), become other than the
cases there and in [The cache](#the-cache) and
[Many copies at once](#many-copies-at-once), become methods other than sudo,
a comparison of output with a venv other than the one for the locale below,
machines and distributions other than those named here, `ansible-console`
beyond `--version` and one `ping`, the plugins of the collections other than
those named above, a Python library beyond its one call, and community.docker
against a Docker daemon.

By hand, not by a make target, with the current build: the plays and the
Debian 13 containers of [Many copies at once](#many-copies-at-once), of which
`make scale` runs only a play of 100 hosts at the machine's default limit and
`make containers` none; and the containers of
[Compiled libraries that do not load](#compiled-libraries-that-do-not-load),
of which `make containers` runs only `ansible --version`, with the cache on a
`noexec` mount and without `libgcc_s.so.1`. In a Debian 12 container with an
ordinary cache, the commands of that section all succeeded. On the build
machine, the nine commands' `--version` showed the same as with the build
before, apart from paths, and ten starts of `ansible --version` took
199.4 ms on average, against 200.5 ms with the build before.

By hand, not by `make smoke`, with the current build under `env -i`: in the
venv `build/galaxy/venv` and in the executable, `ansible --version` gave the
same exit status and message, and `ansible localhost -m shell` saw the same
`LC_CTYPE`, for 18 settings. These were no locale variable; `LANG` set to
`C`, `POSIX`, `C.UTF-8`, `C.utf8`, `en_US.UTF-8`, `en_US.ISO-8859-1`,
`en_US`, `en_US.iso885915`, `ru_RU.koi8r` or `xx_YY.UTF-8` (a locale the C
library lacks); `LC_CTYPE=C`, alone and with `LANG=en_US.UTF-8`;
`LC_CTYPE=en_US.UTF-8 LANG=C`; `LC_CTYPE=xx_YY.UTF-8 LANG=en_US.UTF-8`;
`LC_ALL=C`; `LC_ALL=POSIX`; and an empty `LC_ALL` with `LANG=C`. With
`PYTHONCOERCECLOCALE=0 LANG=C` the venv stops and the executable starts.

On earlier builds: 128 command-line cases gave the same output as a venv,
apart from paths, versions and the differences above.

### The container suite

`make containers` builds the file and runs `tests/containers.sh` on the
host. Each of its checks starts a new container with podman: without a
network, with the repository mounted read-only at `/r` and a `tmpfs` at
`/state` for the state of the scripts it runs there. It prints its lines as
`tests/smoke.sh` does, and keeps its logs and `junit.xml` in
`build/containers`; a check that runs a script in the container fails with
the end of that script's output, its `failed:` lines among them. Its checks:

- In `docker.io/library/debian:12`, `docker.io/library/ubuntu:24.04`,
  `registry.access.redhat.com/ubi9/ubi-minimal:latest`, whose glibc 2.34 is
  the oldest the file runs on, and `registry.suse.com/bci/bci-base:15.7`:
  that the image has no `python3` and no `python`, and `tests/smoke.sh` as
  root and as `nobody`, whose home is not writable. So all smoke checks, the
  implicit localhost and the inventory host of
  [Localhost in an inventory](#localhost-in-an-inventory) among them, run on
  controllers without a Python.
- `tests/smoke.sh` in Debian 12 with a read-only root.
- The starts that must fail, in Debian 12 unless named: `ansible --version`
  with a read-only root and as `nobody`, both without `FSBPYR_CACHE_DIR`,
  with status 1 and a traceback of fsbpyr that ends with `set
  FSBPYR_CACHE_DIR to a writable directory`; with the cache on a `tmpfs`
  mounted `noexec`, and with every `libgcc_s.so.1` of the container deleted,
  with status 70 and the lines of
  [Compiled libraries that do not load](#compiled-libraries-that-do-not-load);
  in `docker.io/library/alpine:3.22`, which has musl in place of glibc, with
  status 127 and the shell's `not found`; and in
  `docker.io/library/almalinux:8`, which has glibc 2.28, with status 1 and
  the loader's ``version `GLIBC_2.34' not found``.
- `tests/containers/ssh.sh`, as root in the image of
  `tests/containers/Containerfile`, which starts sshd on loopback: `ping`
  over SSH by key, by key with pipelining, by password, which ssh gets from
  the link `ansible` through `SSH_ASKPASS`, and by password in the named
  form, each with a connection of its own; `id` over SSH with become to
  root through sudo with a password; and on localhost, become through sudo
  to a user without a home, which must fail with the line of
  [The cache](#the-cache) without `FSBPYR_CACHE_DIR`, and pass with it in
  the task's environment.

These are what the smoke test cannot show on the build machine: other
distributions and C libraries, a controller without a Python, a user without
a writable home, a read-only root, the refusals at the start, and hosts over
SSH and sudo.

The six public images come by tag from Docker Hub (`docker.io`), Red Hat's
registry (`registry.access.redhat.com`) and SUSE's (`registry.suse.com`).
The seventh, `localhost/fsbpyr-ansible-sshd:TAG`, TAG being the first 12
hexadecimal digits of the SHA-256 of `tests/containers/Containerfile`, is
built from that file on `debian:12`, with sshd, sudo and python3 from
Debian's mirror. Its user `target`, that user's password and sudo rule are
fixtures of the test, not secrets: its containers have no network.
`make images` fetches each public image that podman lacks and builds the
seventh when its tag is missing; an image that is there is never updated,
so the suite keeps testing the image of a tag as it was first fetched. To
refresh one by hand: `podman pull IMAGE` for a public one, which does not
rebuild the seventh; for the seventh,
`podman rmi localhost/fsbpyr-ansible-sshd:TAG`, then `make images`, which
builds it with Debian's packages of the day. A changed
`Containerfile` gets a new tag, and the image of the old one stays until it
is removed so.

Without podman, the script prints `podman is not installed: the container
suite did not run` and exits with status 2. When an image is missing, it
names each one, then prints `"make images" fetches and builds the images:
the container suite did not run`, and exits with status 2. Both happen
before any check, and write nothing. Each check must end within
`CHECK_TIMEOUT` seconds, 300 unless the environment sets another; podman
ends the container at that limit too, also when the end of the check has
killed `podman run`. The variable does not reach the containers, where the
scripts keep their own 120 s per check.

With the current build and rootless podman 5.4.2 on Debian 13, the 20 checks
passed in two runs, which took 7 min 30 s and 7 min 47 s with the build. Each
of the nine runs of `tests/smoke.sh` passed 86 checks, with the two of
`ansible-pull` skipped, in 46 to 56 s; `ssh.sh` passed its 7 checks in 10 to
12 s.

### The scale job

`make scale` builds the file and runs `tests/scale.sh`, which no other
target runs. It needs fsbpyr, uv and about 7 GB of free memory, prints its
lines as `tests/smoke.sh` does and keeps its state in `build/scale`, isolated
as that script's is. When `MemAvailable` of `/proc/meminfo` is below 8 GiB,
it prints one line and exits with status 2 before any check, so that the
job does not take the memory of the machine's other programs. Before the
checks it builds a second executable into `build/scale/work/new`, from a
copy of `app/` without the collections and with one comment line more in
`app/fsbpyr_ansible/__init__.py`. Its checks:

- `ansible-playbook -f 100` on 100 hosts of an inventory with the local
  connection and the variable of
  [Localhost in an inventory](#localhost-in-an-inventory), each running
  `sleep 5`, at the default limit of copies; two such plays at once; and the
  same play with the `ansible-playbook` of `build/galaxy/venv`, whose hosts
  then run the venv's Python.
- That the peak of memory of the executable's play is at most 1.3 times the
  venv's. `tests/scale/peak_pss.py`, run by the venv's Python, sums the Pss
  of `/proc/PID/smaps_rollup` over the play and its descendants, which it
  finds by their parents, five times a second.
- While a play of four tasks `sleep 2` on localhost runs, `ansible --version`
  of the second executable on the same cache; and, with a copy of the
  executable and its links in `build/scale/work/bin`, the second executable
  moved over that copy 3 s into such a play. Both plays must pass, and the
  cache of the second play must then hold two unpacked runtimes, the second
  from the modules of its later tasks, which ran the new file.

With the current build on 24 CPUs, the 6 checks passed in two runs, which
took 44 s and 45 s with the build. The peak was 3,382,341 kB and
3,369,064 kB for the executable, 2,986,542 kB and 2,982,217 kB for the venv,
1.13 times as much, and the machine's available memory fell by up to
6.9 GiB during the job.

## Linting

`make lint` checks the repository's own files. Astral's ruff lints the Python
files (`ruff check`) and checks their format (`ruff format --check`), ty
checks their types, and shellcheck checks the shell scripts of `tests/`
together with the files they source (`shellcheck -x tests/*.sh
tests/containers/*.sh tests/stubs/*`), so `tests/smoke.sh` with
`tests/lib.sh`, the scripts of the container suite and of the scale job, and
the stand-ins of `tests/stubs/`. The Makefile pins
each tool in `RUFF_VERSION`, `TY_VERSION` and `SHELLCHECK_PY_VERSION` (the
PyPI package shellcheck-py, which ships shellcheck) and runs it with `uvx`:
uv fetches each version from PyPI at its first use, and nothing has to be
installed but uv and a Python for uv to run the tools on. Their settings are
in `ruff.toml` and `ty.toml`. The files that git ignores, among them the
fetched collections, `build/` and `dist/`, are not checked.

ty resolves the imports in the venv of `ansible-galaxy`, which `make lint`
makes first when it is missing, and takes the Python version from it. pytest
is not in that venv, so in the test files `tests/test_*.py` ty does not report
an import it cannot resolve. Nor are the libraries of the extra `collections`,
which the venv is made without, so neither does ty in
`tests/smoke/libraries.py`. `collection.py` is a script with inline
metadata, which ty checks in an environment of its own; `extra-paths` in
`ty.toml` lets it find `collection_text.py` beside it. ruff gets the version
from `app/.python-version` through the Makefile.

## Licence

The files of this repository are under the MIT licence; see `LICENSE`. The
executable built from them contains ansible-core, which is licensed
GPL-3.0-or-later, and its dependencies under their own licences. It also
contains CPython, the libraries `fsbpyr inspect` lists as its components
(among them OpenSSL, SQLite and zlib), and fsbpyr's launcher, each under its
own licence.
