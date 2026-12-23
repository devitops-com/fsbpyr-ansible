# fsbpyr-ansible

ansible-core 2.22.1 as one executable file for Linux on x86-64, which you
build from this repository with [fsbpyr](https://github.com/devitops-com/fsbpyr),
a tool that packs a Python app, its locked dependencies and CPython into one
ELF file.

Inside are the nine Ansible commands (`ansible`, `ansible-config`,
`ansible-console`, `ansible-doc`, `ansible-galaxy`, `ansible-inventory`,
`ansible-playbook`, `ansible-pull` and `ansible-vault`) and a tenth of this
project's own, `fsbpyr-ansible-version`, which prints what the executable was
built from and what it holds; CPython 3.14; the collections that
[`collections.yml`](collections.yml) pins, community.general and
community.docker among them; and the Python libraries that their
`requirements.txt` name. A controller needs no Python and no venv for the
commands and for the modules of the implicit localhost, the one that no
inventory names.

No executable is published. A release of this project is the repository at
an annotated tag `vX.Y.Z`, its section of `CHANGELOG.md`, and one file
attached to the release on GitHub: the list of what a build from the tag
packs, each with its version; see [Releasing](docs/maintenance.md#releasing).
No release has been made yet.

## Quick start

To build, you need fsbpyr 0.35.0 or later, uv, a CPython 3.14 that uv finds
(`uv python install 3.14` installs one), make, coreutils and git, and for the
first build access to PyPI and Ansible Galaxy; to run, Linux on x86-64 with
glibc 2.34 or later and `libgcc_s.so.1`; see
[Requirements](docs/building.md#requirements). In a clone of the repository:

```sh
make build                          # dist/fsbpyr-ansible and one link per command
dist/ansible --version
dist/ansible localhost -m ping
dist/ansible-playbook site.yml      # a playbook of your own
```

To put it on another machine, copy `dist/fsbpyr-ansible` there. On that
machine, with `DEST` set to the directory that is to hold it, let the file
make the links to itself, one per command:

```sh
install -m 755 fsbpyr-ansible "$DEST"/fsbpyr-ansible
FSBPYR_INSTALL_LINKS="$DEST" "$DEST"/fsbpyr-ansible
```

For more, see
[Installing on another machine](docs/operation.md#installing-on-another-machine).

On a controller without a Python, the modules of a host that an inventory
names and that uses the local connection fail until a variable gives them the
executable as their Python; see
[Localhost in an inventory](docs/usage.md#localhost-in-an-inventory). A sudo
rule for `fsbpyr-ansible` is a rule for `python`; see
[Security note](docs/operation.md#security-note).

## Documentation

- [Usage](docs/usage.md):
  [Running the commands](docs/usage.md#running-the-commands),
  [Localhost in an inventory](docs/usage.md#localhost-in-an-inventory),
  [Many copies at once](docs/usage.md#many-copies-at-once), which explains the
  message `refusing to start: N copies`, and
  [How it differs from Ansible in a venv](docs/usage.md#how-it-differs-from-ansible-in-a-venv).
- [Installation and operation](docs/operation.md):
  [Installing on another machine](docs/operation.md#installing-on-another-machine),
  [The cache](docs/operation.md#the-cache) that each user gets,
  [Compiled libraries that do not load](docs/operation.md#compiled-libraries-that-do-not-load),
  which explains `cannot start: cryptography does not load`,
  [Upgrading](docs/operation.md#upgrading), what is
  [Not supported](docs/operation.md#not-supported) and the
  [Security note](docs/operation.md#security-note).
- [What the executable holds](docs/contents.md):
  [What is inside and what is not](docs/contents.md#what-is-inside-and-what-is-not),
  [What an executable says about itself](docs/contents.md#what-an-executable-says-about-itself)
  and the [Licence](docs/contents.md#licence) of the repository and of what a
  build packs.
- [Collections](docs/collections.md): how they are pinned and checked, in
  [The content of the collections](docs/collections.md#the-content-of-the-collections),
  [Adding, updating and removing a collection](docs/collections.md#adding-updating-and-removing-a-collection)
  and their [Python libraries](docs/collections.md#python-libraries).
- [Building](docs/building.md): the
  [Requirements](docs/building.md#requirements), the
  [Make targets](docs/building.md#make-targets) and
  [Building a release](docs/building.md#building-a-release) from its tag.
- [Testing](docs/testing.md): [The smoke test](docs/testing.md#the-smoke-test),
  [The container suite](docs/testing.md#the-container-suite), the other tests,
  [What is not tested](docs/testing.md#what-is-not-tested) and
  [Linting](docs/testing.md#linting).
- [Maintenance and releases](docs/maintenance.md):
  [Keeping it current](docs/maintenance.md#keeping-it-current), pin by pin, and
  [Releasing](docs/maintenance.md#releasing), step by step.
- [CHANGELOG.md](CHANGELOG.md): the changes of each release, and those that no
  release has yet.
- [SECURITY.md](SECURITY.md): how to report a vulnerability, how a fix reaches
  an executable, and what the build verifies.
- [LICENSE](LICENSE): the MIT licence of the files of this repository.
