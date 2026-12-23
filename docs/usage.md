# Usage

How to start the commands of the executable that `make build` writes (see
[Building](building.md)), which Python the modules on localhost run with, how
many copies can run at once, and how it differs from Ansible in a venv.
[Testing](testing.md) says which build "the current build" is.

## Running the commands

The nine commands are `ansible`, `ansible-config`, `ansible-console`,
`ansible-doc`, `ansible-galaxy`, `ansible-inventory`, `ansible-playbook`,
`ansible-pull` and `ansible-vault`. Start one through its link, or name it as
the first argument. Each takes its usual options, its own `--help` included.

```sh
dist/ansible-playbook site.yml
dist/fsbpyr-ansible ansible-playbook site.yml
```

A tenth command, `fsbpyr-ansible-version`, is this project's own. It prints
what the executable was built from and what it holds, and takes no argument
but `--help`; see
[What an executable says about
itself](contents.md#what-an-executable-says-about-itself).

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
`en_US.ISO-8859-1`, stop the nine Ansible commands with `ERROR: Ansible
requires the locale encoding to be UTF-8`, as in a venv;
`fsbpyr-ansible-version` runs.

`fsbpyr-ansible` has no options of its own. Started on a terminal without a
command, or with a first argument that is no command (`--help` and `--version`
too), it prints its usage and the commands on stderr and exits with status 2.
Two other forms run Python, because of the `python-interpreter` setting (see
[Security note](operation.md#security-note)): `fsbpyr-ansible PATH
[ARGUMENT...]`, with a `/` in PATH, runs that Python file; `fsbpyr-ansible`
alone with a pipe on stdin runs the program it reads from the pipe, and waits
while the pipe stays open.

A link named like one of the ten commands with `.py` added, such as
`ansible.py`, also starts that command. A link with any other name acts as
`fsbpyr-ansible` does, under its own name. It does not start a command by
itself.

## Localhost in an inventory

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

## Many copies at once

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
How many fail depends on how the starts of the modules overlap.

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

## How it differs from Ansible in a venv

Compared with ansible-core 2.22.1 installed in a venv from the same lock file:

1. `ansible-test` is not included; see
   [What is inside and what is not](contents.md#what-is-inside-and-what-is-not).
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
4. Only the nine command names, and links of these names with `.py` added,
   start an Ansible command. A tenth, `fsbpyr-ansible-version`, is this
   project's own.
5. `ansible --version` shows the ansible package under the cache directory as
   `ansible python module location`, and the executable as the Python.
6. Modules on the implicit localhost run with the executable itself as their
   Python interpreter, with and without pipelining. A host of an inventory
   gets Ansible's interpreter discovery, also with the local connection, as
   in a venv; see [Localhost in an inventory](#localhost-in-an-inventory).
7. A command refuses to start, with status 70, when cryptography's compiled
   library does not load, where Ansible itself goes on without it; see
   [Compiled libraries that do not
   load](operation.md#compiled-libraries-that-do-not-load).
8. Every copy of the executable, a module on localhost too, counts against
   fsbpyr's limit of copies per user, and the commands set
   `FSBPYR_MAX_INSTANCES=4096` in their environment when the caller set
   none; see [Many copies at once](#many-copies-at-once).
9. A module that runs with the executable as its Python starts more slowly.
   With the current build, a play that runs 60 `ping` modules on localhost
   in a loop took 7.3 s against 6.1 s in a venv with pipelining, and 7.4 s
   against 6.6 s without it: about 20 and 13 ms more for each module. With
   150 of them at the same moment, a task took 0.3 to 0.4 s more. These
   figures include any difference in the command's own start.
10. Tracebacks, which Ansible shows for some errors or when
    `ANSIBLE_DISPLAY_TRACEBACK` asks for them, begin with `File "<string>"`,
    `File "<frozen _fsbpyr_boot>"` and, for a command,
    `fsbpyr_ansible/__init__.py` in the cache, where a venv has its script.
    Frames of the standard library can name a path inside the executable,
    such as `dist/fsbpyr-ansible/multiprocessing/process.py`, which cannot
    be opened.
11. The files of the ansible package and of the packed collections are
    read-only in the cache, with mode 0400, or 0500 for executable ones; in
    a venv their owner can change them. The collections' symbolic links, 65
    with the current build, are regular files there.

ansible-core is not modified. The commands start through
`app/fsbpyr_ansible/__init__.py`, which adds the directory of the packed
collections to `sys.path`, sets the warning filter, loads cryptography's
compiled library or refuses to start, sets `FSBPYR_MAX_INSTANCES` when the
caller set none, coerces the C locale as CPython does, makes `sys.argv[0]` of
the named form the command's link beside the executable (both in
[Running the commands](#running-the-commands)), and then calls each command's
own `main()`.
