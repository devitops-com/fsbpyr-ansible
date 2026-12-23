# Security policy

## Scope

This repository publishes its own files and no executable. A release is the
repository at an annotated tag, its section of `CHANGELOG.md` and one
attached list of what a build from the tag packs; see
[Releasing](docs/maintenance.md#releasing). The repository holds none of the
third-party software of the executable: `make build` fetches ansible-core
and the other Python distributions of `app/uv.lock` from PyPI and the
collections of `collections.yml` from Ansible Galaxy, and fsbpyr adds
CPython, the libraries that it embeds with it and its launcher. Each
executable is built by whoever runs it or hands it on. Nothing is signed:
the tags are annotated and not signed, and the Makefile removes fsbpyr's
signing variables from the environment of the build.

## Supported versions

Only the latest release is supported: a fix comes in a new release, and
older releases are not patched.

## Reporting a vulnerability

Report it privately, through the private vulnerability reporting of
[devitops-com/fsbpyr-ansible](https://github.com/devitops-com/fsbpyr-ansible/security/advisories/new)
on GitHub (the repository's Security tab, "Report a vulnerability"), not as
a public issue. Reports are acknowledged within 7 days. Say how to reproduce
the problem, and give the output of `fsbpyr-ansible-version` of the
executable concerned: it names the commit it was built from, whether the
tree was modified, every packed distribution and collection with its
version, and the fsbpyr, uv and runtime of the build.

A vulnerability in ansible-core, in a collection or in a Python library
belongs to that project. One in fsbpyr's launcher or in the runtime that it
embeds, CPython and its libraries, belongs to fsbpyr; see
[its SECURITY.md](https://github.com/devitops-com/fsbpyr/blob/main/SECURITY.md).
No time is promised for a release of this project that follows a fix
upstream: every user holds the lock, can run `make audit` and can build
again without waiting for one (see below).

## How a fix reaches an executable

The project publishes no executable, so nobody but its holder replaces a
built file.

- A fix in a distribution or a collection that the repository pins reaches
  an executable when a release here moves the pin, with no promise of when,
  or when you move the pin in a clone; see
  [Keeping it current](docs/maintenance.md#keeping-it-current). Build the new
  tag (see [Building a release](docs/building.md#building-a-release)) or the
  clone, and rename the new file over the old one (see
  [Upgrading](docs/operation.md#upgrading)).
- A fix in the runtime comes in a release of fsbpyr. fsbpyr's SECURITY.md,
  under "Fixes to the runtime", says that it reaches an executable only when
  that is rebuilt with the fixed fsbpyr. Here that is `make build` at the
  same tag with the newer fsbpyr, and needs no release of this project: the
  repository names only a minimum fsbpyr. The `built-with fsbpyr` and
  `runtime` lines of `fsbpyr-ansible-version` then show it.

## Checking for yourself

`fsbpyr-ansible-version` prints what a file holds, without the repository;
see
[What an executable says about itself](docs/contents.md#what-an-executable-says-about-itself).
`make audit` asks PyPI for the known vulnerabilities of every distribution
that `app/uv.lock` pins, with the pip-audit that the Makefile pins. It does
not see the collections, the runtime, or code that a distribution carries
inside it unless an advisory names the distribution: the cryptography wheel
carries an OpenSSL of its own, 4.1.1 in the current build, beside the
runtime's 3.5.10. [Testing](docs/testing.md) says which build "the current
build" is.

## What the build verifies

- The Python distributions: fsbpyr installs those of `app/uv.lock`, which
  lists 393 files of them, each with its SHA-256, with
  `uv sync --locked`, as `fsbpyr build -v` shows. A build of a copy of
  `app/` whose lock had one SHA-256 changed stopped with status 1 and
  `Hash mismatch for markupsafe==3.0.4`. `fsbpyr inspect --json` reports
  the lock of the current build as `"hashed": true`.
- The collections: each fetch is compared with `collections.sha256` before
  anything of it enters the app, and `ansible-galaxy` checks each file of a
  collection against its `FILES.json`; see
  [The content of the collections](docs/collections.md#the-content-of-the-collections).

Not verified: fsbpyr and uv, which the build takes from PATH, or fsbpyr
from `FSBPYR=`, and whose versions it only records; ruff, ty, shellcheck,
pytest and pip-audit, which `uvx` fetches by version, without a hash;
`uv_build`, the build backend of the project's own package, which
`app/pyproject.toml` names as a range and the lock does not hold; and the
first record of a collection, which is what Ansible Galaxy served on the
day it was recorded.

## Running it

The executable runs a Python file that it is given, or a program on its
standard input, for whoever may start it; see the
[security note](docs/operation.md#security-note) before a sudo rule names it.
