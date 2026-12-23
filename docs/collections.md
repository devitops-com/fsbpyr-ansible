# Collections

This document describes the collections inside `dist/fsbpyr-ansible`, the
executable that `make build` writes: where they come from, how their content
is checked, and how to add, update and remove one with its Python libraries.

Besides `ansible.builtin`, the executable contains the collections from
Ansible Galaxy that `collections.yml` lists, at the versions it pins. The file
is in the format of an `ansible-galaxy` requirements file. The first build
after a change to `collections.yml`, `collections.sha256` or `app/uv.lock`
fetches every listed collection from Ansible Galaxy, checks it against
`collections.sha256` (see
[The content of the collections](#the-content-of-the-collections)) and puts
it into `app/fsbpyr_ansible/ansible_collections`, which git ignores; later
builds reuse it.

Ansible looks for the packed collections after its configured collection
paths. A collection installed the usual way, with
`ansible-galaxy collection install` or in a directory of
`ANSIBLE_COLLECTIONS_PATH`, takes precedence over a packed one of the same
name. `ANSIBLE_COLLECTIONS_SCAN_SYS_PATH=false` hides the packed collections.

Collections ship their own tests, and these are packed too: 3,813 of the
5,366 files of the six collections now listed. Each collection added makes
the executable and its cache larger.

`ansible --version` does not show where the packed collections are: its
`ansible collection location` lists only the configured paths.
`ansible-galaxy collection list` shows them, in the cache directory.

community.docker's module `docker_host_info`, run on localhost, and its
inventory plugin `docker_containers`, which runs in the command, get as far as
the Docker daemon with the requests inside (see
[What is inside and what is not](contents.md#what-is-inside-and-what-is-not)).
On the build machine, where no daemon runs, both stopped at the connection:
`Error connecting: Error while fetching server API version: ('Connection
aborted.', FileNotFoundError(2, 'No such file or directory'))`. They have not
been run against a daemon.

## The content of the collections

`collections.sha256` records, for each collection of `collections.yml`, the
SHA-256 of its `FILES.json` and of its `MANIFEST.json`, one line of
`sha256sum` each, in the order of their paths:

```
eee7305c743f018a8afc4390d4b6c7bb22fa406545f3387c5de5e8bba58ad73b  ansible/posix/FILES.json
1824aa70a8d190a17680471554c0d6db16bb6bc3dda10e9f85c57adbe93c5bab  ansible/posix/MANIFEST.json
```

`FILES.json` lists the files of the collection with their SHA-256.
`MANIFEST.json` holds its name, version and dependencies, and the SHA-256 of
`FILES.json`. The `ansible-galaxy` of ansible-core 2.22.1 extracts these two
files from a collection's archive without checking them against anything,
then each file that `FILES.json` lists, checked against its SHA-256 there,
and nothing else (`install_artifact` in
`ansible/galaxy/collection/__init__.py`). So the two lines of a collection
fix every file of it that the build packs. In the fetched tree of the six
collections now listed, the six `FILES.json` list 5,354 files, each of which
matched its SHA-256, and no other file was there.

After each fetch, the build writes the lines of what it fetched to
`build/galaxy/fetched.sha256`, with `sha256sum` and `sort`, and compares them
with `collections.sha256`. When they differ, by another `FILES.json` or
`MANIFEST.json`, a collection more or one less, it puts nothing into the app,
keeps `build/galaxy/fetched.sha256`, and stops with status 2 after this line
on stderr:

```
The fetched collections are not those that collections.sha256 records: "diff collections.sha256 build/galaxy/fetched.sha256" shows the difference. Either Ansible Galaxy served other content for a pinned version, or collections.yml was changed without collection.py. Nothing was put into the app; see "The content of the collections" in README.md.
```

The next build fetches again. With the current collections, `make build`
passed the check against Ansible Galaxy; with one hexadecimal digit of
`collections.sha256` changed it stopped so, without a directory in the app,
and `diff collections.sha256 build/galaxy/fetched.sha256` showed that line.

`collection.py` writes the file, from the collections that its resolve
fetched, and refuses a run in which Galaxy serves other content for a
collection that the run keeps at its version (see the next section). When
Galaxy serves other content for a pinned version, every build stops at the
check until the file changes: once `diff collections.sha256
build/galaxy/fetched.sha256` shows only the lines of what Galaxy changed,
`cp build/galaxy/fetched.sha256 collections.sha256` records what was fetched.
For a hand edit of `collections.yml`, see
[Editing collections.yml by hand](#editing-collectionsyml-by-hand).

The lines of a collection are what Galaxy served when they were recorded,
and nothing checks them against an earlier state: those of the six
collections now listed come from a fetch of 2026-12-21. Not covered: the
mode of a file, whose executable bit `ansible-galaxy` takes from the archive
and not from `FILES.json`; where a symbolic link points, which it also takes
from the archive, keeping it inside the collection, while the SHA-256 that
`FILES.json` lists for the link is that of the file it points to (the six
collections hold 65 links); the directories `NAMESPACE.NAME-VERSION.info`
that `ansible-galaxy` writes beside the collections; and a change to the
files in `app/fsbpyr_ansible/ansible_collections` after the build put them
there, which git ignores and nothing checks. Without `collections.sha256`,
make stops with status 2 and `No rule to make target 'collections.sha256',
needed by 'app/fsbpyr_ansible/ansible_collections'`.

## Adding, updating and removing a collection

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
2. Reads `collections.yml`, `collections.sha256`, `app/pyproject.toml`,
   `app/uv.lock` and `CHANGELOG.md`, and stops with one line and status 1,
   before any tool runs, when `collections.yml` or the extra `collections` is
   not in the form it edits (see [Editing collections.yml by hand](#editing-collectionsyml-by-hand)
   and [Python libraries](#python-libraries)), when `collections.sha256` has
   a line that is no line of `sha256sum` for a `FILES.json` or a
   `MANIFEST.json`, or not the two lines of each collection that
   `collections.yml` lists and no others, when `CHANGELOG.md` has no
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
   the new `collections.sha256` from their `FILES.json` and `MANIFEST.json`,
   and the new extra `collections` of `app/pyproject.toml` from the
   `requirements.txt` of each collection of the new list. When a collection
   that the run keeps at its version was fetched with other content than
   `collections.sha256` records, it stops with `collection.py: Ansible Galaxy
   served other content for NAME VERSION than collections.sha256 records;
   nothing was changed` and status 1.
7. Prints the plan: the changes to `collections.yml`, `collections.sha256`
   and `app/pyproject.toml` as unified diffs, the notes described below, and
   a line that says that `app/uv.lock` and `CHANGELOG.md` follow from
   `uv lock`, which runs only after the answer. A dry run ends here, with
   `Dry run: nothing was changed.` and status 0.
8. Asks `Apply these changes and run "make smoke"? [y/N]`. Any answer but
   `y` or `yes`, in capitals too, and the end of the input end the run with
   `collection.py: nothing was changed` and status 1.
9. Runs `uv lock` on the new `app/pyproject.toml` beside the present
   `app/uv.lock`, in the temporary directory, and makes the entries of
   `CHANGELOG.md`. It prints the packages that enter, change in or leave
   `app/uv.lock`, and the diff of `CHANGELOG.md`.
10. Reads the five files again and writes them. When one of them is no
    longer as in step 2, as when another run wrote it in the meantime, it
    writes nothing and stops with `collection.py: collections.yml changed
    after this run read it; nothing was written, run again` and status 1.
11. Runs `make smoke`, whose build fetches the collections of the new
    `collections.yml` and stops when they are not those that the new
    `collections.sha256` records, the collections that the plan was made
    from (see [The content of the collections](#the-content-of-the-collections)).
    Then it prints `Done: review the changes with git diff; nothing is
    committed.`

Until step 10 nothing tracked is written: the script writes only its
temporary directory, `build/galaxy`, as the build does, and the bytecode of
`collection_text.py` in `__pycache__`, which git ignores. A dry run needs
Galaxy and does not run `uv lock`; it needs PyPI for the script's own
libraries, which uv keeps in its cache, and, when the venv of
`ansible-galaxy` (step 3) is missing or older than `app/uv.lock` or
`app/.python-version`, for the locked packages that uv does not have cached.
A real run fetches the listed collections from Galaxy twice, in steps 5 and
11.

`make smoke` fails for a collection of `collections.yml` that no check runs a
plugin of, and for a Python library of `app/pyproject.toml` that
`tests/smoke/libraries.py` does not call, with a line that names the file to
edit; see [Testing](testing.md). So `add` ends with a failed `make smoke`, its
changes left in place, until a `plugin_check` that runs a plugin of the new
collection is written in `tests/smoke.sh` and a call of each library it
brings in `tests/smoke/libraries.py`; then `make smoke` passes. An `update`
that brings a library ends so too, and so does a `remove` that leaves a
collection whose check needs the one removed: in a copy of the repository
without community.docker in `collections.yml`,
community.library_inventory_filtering_v1, which community.general also
requires, failed for want of a check.

On 2026-12-23, in a clone of the repository, `add ansible.netcommon` answered
`y` took 388 s, making the venv of `ansible-galaxy` first, and ended so: 91 of
93 checks passed, and the two that failed named six libraries without a call
and the missing `plugin_check`. `uv lock` added 11 packages for the six
libraries that its `requirements.txt` added to the extra, and the executable
grew to 73.9 MB, with `libstdc++.so.6` and `libz.so.1` among the libraries
that fsbpyr says the target needs. `remove ansible.netcommon` answered `y`
after it took 148 s and passed 91 of 91 checks, and `git diff` then showed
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
status N`, and leaves the five files as they were. So does a SIGINT, SIGTERM
or SIGHUP to the script before the writes, with status 130, 143 or 129. When
a write fails, the files written before it get their old texts back, and the
line ends with `are as they were`. When `make smoke` fails, its build's fetch
and check among it, or a SIGINT, SIGTERM or SIGHUP comes while it runs, the
script leaves its changes in place and prints how to undo them, which also
works after a passed run and discards other uncommitted changes to the five
files too:

```sh
git checkout -- collections.yml collections.sha256 app/pyproject.toml app/uv.lock CHANGELOG.md
```

## Python libraries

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

## Editing collections.yml by hand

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
without the script, edit `collections.yml` and run `make build`. The build
then stops at the check of
[The content of the collections](#the-content-of-the-collections), as
`collections.sha256` does not record the new list. Once
`diff collections.sha256 build/galaxy/fetched.sha256` shows only the lines of
the collections that you changed, record what was fetched and build again:

```sh
cp build/galaxy/fetched.sha256 collections.sha256
make build
```

An entry without a `version` stops the build so again at a fetch after
Galaxy published a newer release. To use the script again afterwards, bring
`collections.yml` back into its form; the script also refuses a
`collections.sha256` that does not record the collections it lists. A hand
edit leaves the libraries and `CHANGELOG.md` to the maintainer: the libraries
of a collection added by hand are not packed until the script runs again,
which writes the extra anew from the `requirements.txt` of every listed
collection.
Deleting the comment `# required by ...` above an entry makes it the
maintainer's: the script then keeps it when no collection requires it any
more. A comment of that form that names anything but collections, such as
`# required by the site playbook; listed so that its version is pinned`, is
an ordinary comment, and its entry the maintainer's.
