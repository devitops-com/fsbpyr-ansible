# fsbpyr-ansible

ansible-core 2.22.1 as one executable file for Linux on x86-64. The file
`fsbpyr-ansible` contains CPython 3.14.11, ansible-core and its locked
dependencies, and starts all nine Ansible commands. It is built with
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
make clean                          # remove build/ and dist/
make build FSBPYR=/path/to/fsbpyr   # use another fsbpyr than the one on PATH
```

`make build` writes `dist/fsbpyr-ansible` (40.0 MB) and the links
`dist/ansible`, `dist/ansible-playbook` and so on beside it. At the end it
prints the commands to deploy the file.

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

On the build machine this printed `fsbpyr selftest: all natives load (4
extensions)` and exited with status 0. The current build was built and run on
Debian 13 on x86-64 with glibc 2.41, and on no other machine or distribution.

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
   `app/fsbpyr_ansible.py` filters that one message. Other warnings are not
   filtered.
4. Only the nine command names start a command.
5. `ansible --version` shows the ansible package under the cache directory as
   `ansible python module location`, and the executable as the Python.
6. Modules on localhost run with the executable itself as their Python
   interpreter, with and without pipelining.

ansible-core is not modified. The commands start through
`app/fsbpyr_ansible.py`, which sets the warning filter and then calls each
command's own `main()`.

## What is inside and what is not

Inside: ansible-core 2.22.1, its locked dependencies (cffi 2.1.1, cryptography
51.0.1, jinja2 3.1.6, markupsafe 3.0.4, packaging 26.4, pycparser 3.12, pyyaml
6.0.5, resolvelib 1.2.1), CPython 3.14.11 and the small package in `app/`.
`fsbpyr inspect dist/fsbpyr-ansible` shows what a given file contains and the
commit it was built from.

Not inside: collections other than `ansible.builtin`. Which collections will
be added is not decided. Installing collections with `ansible-galaxy` has not
been tested.

`ansible-test` is dropped. It is the tool for testing Ansible and collections,
not for running them, and on an earlier build it did not start from the packed
form: it looked for the file `ansible/_vendor/__init__.py` on disk. Its package
files are still inside, because fsbpyr packs whole distributions: 300 files,
1.55 MB in the current build.

## The cache

At its first start for a user, the executable unpacks the ansible package
(8 MB) and the compiled libraries of cryptography (15 MB), yaml (3 MB),
markupsafe and cffi, 26 MB in all, into
`${XDG_CACHE_HOME:-~/.cache}/fsbpyr-ansible`. A first `ansible --version`
unpacked all of them. `FSBPYR_CACHE_DIR` names another directory to use.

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

`make smoke` builds the file and runs `tests/smoke.sh`: 22 checks, all on
localhost, with the cache, `ANSIBLE_HOME` and temporary files under
`build/smoke`. All 22 pass with the current build. They cover:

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

Not tested with the current build: hosts over SSH, become, a comparison of
output with a venv, other machines and distributions, and `ansible-console`
and `ansible-pull` beyond `--version`.

On earlier builds: 128 command-line cases gave the same output as a venv,
apart from paths, versions and the differences above. SSH by key and by
password to a container worked. So did become through sudo in a container,
to root and to another user.

## Licence

The files of this repository are under the MIT licence; see `LICENSE`. The
executable built from them contains ansible-core, which is licensed
GPL-3.0-or-later, and its dependencies under their own licences. It also
contains CPython, the libraries `fsbpyr inspect` lists as its components
(among them OpenSSL, SQLite and zlib), and fsbpyr's launcher, each under its
own licence.
