# Building

What building and running the executable needs, the targets of the Makefile,
and how to build a release from its tag. [Testing](testing.md) says which
build "the current build" is.

## Requirements

- To build: fsbpyr 0.35.0 or later, uv, a CPython 3.14 that uv finds on the
  machine, make and coreutils, whose `sha256sum` checks the fetched
  collections, and in a clone git, without which the build records no commit
  (see [What an executable says about
  itself](contents.md#what-an-executable-says-about-itself)).
  The build downloads no Python, as the Makefile sets
  `UV_PYTHON_DOWNLOADS=never`; `uv python install 3.14` installs one. Without
  a CPython 3.14, the first step of `make build` stops with `error: No
  interpreter found for Python 3.14 in managed installations or search path`,
  and make exits with status 2.
  `app/pyproject.toml` uses the setting `python-interpreter`, which fsbpyr
  0.35.0 introduced; an older fsbpyr stops on the unknown key. The first build
  fetches the locked distributions from PyPI unless uv's cache already has
  them.
- To run: Linux on x86-64 with glibc 2.34 or later and `libgcc_s.so.1`, as
  fsbpyr reports for the built file. Without `libgcc_s.so.1` every command
  refuses to start; see [Compiled libraries that do not
  load](operation.md#compiled-libraries-that-do-not-load).
  The implicit localhost, the one that no inventory names, needs no other
  Python on the controller. A host of an inventory that uses the local
  connection needs a Python on the controller or the setting of
  [Localhost in an inventory](usage.md#localhost-in-an-inventory). Hosts
  reached over SSH need their own Python, as with any Ansible.
- To make a release: what `make check` and `make containers` need, so
  podman and the images of `make images` too, and gh; see
  [Releasing](maintenance.md#releasing).

## Make targets

```sh
make build                          # dist/fsbpyr-ansible and one link per command
make smoke                          # build, then run tests/smoke.sh
make lint                           # check Python files and tests/ scripts, not tests/vm
make pytest                         # run the tests of tests/ with pytest
make reproducible                   # build twice and compare the two files
make check                          # lint, pytest, smoke and reproducible
make images                         # fetch and build the container images
make containers                     # build, then run tests/containers.sh
make scale                          # build, then run tests/scale.sh
make audit                          # look up known vulnerabilities of the lock
make release                        # check the tag, run the gates, write build/release
make clean                          # remove build/, dist/, the collections and the record
make build FSBPYR=/path/to/fsbpyr   # use another fsbpyr than the one on PATH
make collection-add NAME=ansible.netcommon      # add a collection to collections.yml
make collection-update NAME=community.general   # pin it at its newest release
make collection-remove NAME=ansible.netcommon   # remove it
```

The last three start `collection.py`, and take `VERSION=X.Y.Z` and
`DRY_RUN=1` for its `--version` and `--dry-run`; see
[Adding, updating and removing a
collection](collections.md#adding-updating-and-removing-a-collection).

`make build` writes `dist/fsbpyr-ansible` (55.5 MB with the six collections of
`collections.yml`, see [Collections](collections.md)) and the links
`dist/ansible`, `dist/ansible-playbook` and so on beside it. Before it, it
writes the record of the build, `app/fsbpyr_ansible/build-record.txt`, which
git ignores; see [What an executable says about
itself](contents.md#what-an-executable-says-about-itself). At the end it
prints the size of the file, the commands, the links it made and what the
target needs (`target needs: glibc >= 2.34; libgcc_s.so.1 (GCC_4.2.0)`).

`make reproducible` runs `make build`, builds the same files once more into
`build/reproducible/fsbpyr-ansible`, prints the SHA-256 of both files and
fails when they differ. The two builds run one after the other, from the same
directory, on the same machine and with the same caches of uv and fsbpyr, so
a difference that only another path, machine, day or empty cache brings does
not show. With the current build they were the same, and the target took
6.9 s.

`make images` needs podman and the network. It is the one target that needs
a registry: podman fetches each image of the container suite that it does
not have, and builds the one of `tests/containers/Containerfile`, which also
needs Debian's mirror, when its tag is missing. `make containers` needs
podman and those images, and no network. `make scale` needs fsbpyr, uv and
about 7 GB of free memory, and stops before its checks with less than 8 GiB.
None of the three is part of `make check`; see
[The container suite](testing.md#the-container-suite) and
[The scale job](testing.md#the-scale-job).

`make audit` writes the distributions that `app/uv.lock` pins, those of the
extra `collections` included, with their hashes to
`build/audit/requirements.txt`, with `uv export`, and runs pip-audit on that
file, at the version that the Makefile pins in `PIP_AUDIT_VERSION`. pip-audit
asks PyPI for the known vulnerabilities of each pinned version, prints them,
and exits with status 1 when it finds one. The target needs the network and
is not part of `make check`, as its answer changes while the tree does not.
It does not see the collections, nor CPython and the libraries that fsbpyr
embeds (the `runtime` lines of
[What an executable says about
itself](contents.md#what-an-executable-says-about-itself)).
With the current lock it printed `No known vulnerabilities found` for the 23
distributions and exited with status 0, in 2.0 s. On a file of the one line
`jinja2==2.4.1`, the same pip-audit, with `--no-deps` in place of
`--require-hashes`, reported 18 known vulnerabilities and exited with
status 1.

`app/.python-version` chooses the CPython minor version, now 3.14, both of
the executable and of the venv in which the build runs `ansible-galaxy`.
`make lint` checks the Python files for that version too. fsbpyr embeds its
own patch release of that version: 3.14.11 with fsbpyr 0.35.0. A version
outside `requires-python` in `app/pyproject.toml`, now `>=3.14`, also needs
that range changed.

## Building a release

A release is built from its tag, in a clone or in a source archive of the
tag. The list attached to the release (see
[Releasing](maintenance.md#releasing)), kept outside the work tree, compares
the build with the one that was tested for the release:

```sh
git clone --branch vX.Y.Z --depth 1 https://github.com/devitops-com/fsbpyr-ansible.git
cd fsbpyr-ansible
make build
dist/fsbpyr-ansible-version | diff - ../fsbpyr-ansible-X.Y.Z-pins.txt
```

A file in the work tree that git does not know, as the list would be there,
makes the build record `modified yes`. A difference in a `distribution` or
`collection` line means that the file does not hold what the release pins;
one in the `modified`, `built-with` or `runtime` lines, a changed tree or
another fsbpyr or uv. In the scratch run of
[Releasing](maintenance.md#releasing), a shallow clone of the tag `v0.1.0`
from a local repository, built with the collections that the release's build
had fetched, gave no difference, and `diff` exited with status 0: the same
fsbpyr and uv on the same machine had built both.

A tree unpacked from the source archive has no `.git`, and reports
`modified unknown` where the list says `modified no`; see
[What an executable says about
itself](contents.md#what-an-executable-says-about-itself).
That was run with an archive of local `git archive`. Whether the archives
that GitHub and GitLab make for a tag fill in `archived-commit.txt` too was
not checked before the first release; step 8 of
[Releasing](maintenance.md#releasing) checks it, and this paragraph is then
corrected to what was found.
