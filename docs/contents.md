# What the executable holds

This document says what `dist/fsbpyr-ansible`, the executable that
`make build` writes, contains and what it leaves out, how it reports what it
was built from, and which licences apply.
[Testing](testing.md) says which build "the current build" is.

## What is inside and what is not

Inside: ansible-core 2.22.1, its locked dependencies (cffi 2.1.1, cryptography
51.0.1, jinja2 3.1.6, markupsafe 3.0.4, packaging 26.4, pycparser 3.12, pyyaml
6.0.5, resolvelib 1.2.1), CPython 3.14.11, the small package in `app/`, the
collections that `collections.yml` lists (see [Collections](collections.md))
and the Python libraries of the extra `collections` of `app/pyproject.toml`,
which their `requirements.txt` name (see
[Python libraries](collections.md#python-libraries)), with what those require.
`fsbpyr inspect dist/fsbpyr-ansible` shows what a given file contains and the
commit it was built from, but not whether the tree was modified;
`fsbpyr-ansible-version` shows that too, as the next section says.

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
not for running them, and with the current build it does not start from the
packed form: it looks for the file `lib/ansible/_vendor/__init__.py` on disk
and stops with `FileNotFoundError`. Its package files are still inside,
because fsbpyr packs whole distributions: 300 files, 1.55 MB in the current
build.

## What an executable says about itself

`fsbpyr-ansible-version`, the tenth command (see
[Running the commands](usage.md#running-the-commands)), prints on stdout what
the executable was built from and what it holds, and exits with status 0. A
build at a tag `v0.1.0` made in a scratch clone of this repository printed
these lines, among others:

```
fsbpyr-ansible 0.1.0
source v0.1.0
commit 9af90d7d5cfe8bbac8732afd17c8c76e11082ae1
modified no
# Python distributions, pinned by app/uv.lock
distribution ansible-core 2.22.1
...
# Ansible collections, pinned by collections.yml and collections.sha256
collection ansible.posix 2.2.2
...
# Not pinned by the repository: the fsbpyr and the uv that built this file, and the
# runtime that this fsbpyr embeds
built-with fsbpyr 0.35.0-7c1e9fd7
built-with uv 0.14.0
runtime cpython 3.14.11
...
```

- The first line names the project and its version in `app/pyproject.toml`,
  which is this project's own, not that of ansible-core.
- `source` names the commit by the annotated tags, as `git describe` does:
  `vX.Y.Z` is the commit of that tag, `vX.Y.Z-N-gHEX` one N commits after
  it. Without an annotated tag at or before the commit there is no `source`
  line; a lightweight tag is not used.
- `commit` is the commit that the work tree had checked out, or `unknown`.
- `modified` is `no` or `yes`: whether `git status` showed a change or a file
  that git does not know when the file was built. It is `unknown` for a tree
  without `.git`, and whenever the commit is unknown.
- A `distribution` line for each Python distribution inside but the project
  itself, by its normalized name, and a `collection` line for each
  collection inside, from its `MANIFEST.json`.
- `built-with` names the fsbpyr and the uv that built the file, or says
  `unknown`. The seven `runtime` lines give CPython and the libraries that
  fsbpyr embeds with it, expat, libmpdec, OpenSSL, SQLite, zlib and zstd, as
  each reports its version when the command runs; they are the `python` and
  `components` lines of `fsbpyr inspect`.

`make build` writes these facts before fsbpyr builds, into
`app/fsbpyr_ansible/build-record.txt`, which git ignores and the build packs
with the app's package: the output of `git rev-parse HEAD`, `git describe`
and `git status --porcelain --untracked-files=normal`, which shows untracked
files also where `status.showUntrackedFiles` would hide them,
`fsbpyr --version` and `uv --version`. git
reads the repository of the build's directory: the variables that git names
local to a repository, such as the `GIT_DIR` that git sets for a hook, are
unset for it. A tree without `.git` takes the first two lines from
`archived-commit.txt`, which `git archive` fills in, as `.gitattributes`
asks, with the commit and, where the commit has an annotated tag at or before
it, its name. Whether such a tree was changed after it was unpacked is not
known. In a copy of the files that `git archive` did not write, the file
still holds `$Format:%H$`, and the command says `commit unknown`.

With the current build, in a scratch clone: a clean tree gave the commit,
`modified no` and no `source` line; an untracked file, and a change to
`README.md`, gave `modified yes`; a lightweight tag gave no `source` line;
the annotated tag `v0.1.0` gave `source v0.1.0`, and a commit more
`source v0.1.0-1-g27e6e13`. A tree unpacked from `git archive HEAD` at that
tag gave `source v0.1.0`, the commit and `modified unknown`. The named form,
`fsbpyr-ansible fsbpyr-ansible-version`, printed the same bytes as the link.
Given an argument, the command printed its usage on stderr and nothing on
stdout and exited with status 2; `--help` exited with status 0, and a
program on stdin was not run.

What the lines do not show:

- The record is that of the last `make build`. `fsbpyr build app` without make
  packs the record of an earlier build, or none, with which the command says
  `commit unknown`, `modified unknown` and `built-with fsbpyr unknown`.
- `modified` sees what `git status` shows, and no more: not a change to the
  collections in `app/fsbpyr_ansible/ansible_collections` after the build's
  check put them there, which git ignores, and not a file that
  `.git/info/exclude` or the user's global excludes file of git hides. The
  build packs such a file where it is below `app/fsbpyr_ansible`: a file
  added there was in the list of `fsbpyr inspect --files`.
- fsbpyr's own label does not say that a tree was modified. In the clone,
  `fsbpyr inspect` showed `fsbpyr-ansible 0.1.0 (untagged-9af90d7d)` in its
  `app` line with an untracked file and with a changed file, and
  `fsbpyr-ansible 0.1.0 (0.1.0-9af90d7d)`, the label of a release, at the tag
  with a changed file, where the command said `modified yes`. For the tree
  from `git archive` it showed no revision.
- The command starts through `app/fsbpyr_ansible/__init__.py`, as the other
  nine do, so where cryptography's compiled library does not load it refuses
  to start: on a `noexec` cache in a Debian 12 container it printed the line
  of [Compiled libraries that do not
  load](operation.md#compiled-libraries-that-do-not-load)
  and exited with status 70.

## Licence

The files of this repository are under the MIT licence; see `LICENSE`. The
repository holds none of the software that the executable packs, but for
its own package in `app/fsbpyr_ansible`. `make build` fetches ansible-core,
which is licensed GPL-3.0-or-later, the other Python distributions and the
collections, each under its own licence, and fsbpyr adds CPython, the
libraries that it embeds with it and its launcher, under theirs. The
list attached to a release names each distribution and collection with its
version. `fsbpyr inspect --licenses dist/fsbpyr-ansible` prints the licence
texts that fsbpyr finds in a build. With the current build it left out ten
that are packed: the nine files under `LICENSES/` of community.crypto,
community.docker, community.general and
community.library_inventory_filtering_v1, and `PSF-license.txt` of
ansible.posix. Whoever passes a built executable on distributes that
software, and takes on what its licences ask of that. This project does not
pass one on, and gives no advice on it.
