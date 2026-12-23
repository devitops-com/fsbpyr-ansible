# Installation and operation

How to install the executable that `make build` writes (see
[Building](building.md)) on another machine and upgrade it, what its cache
holds and must be, when a command refuses to start, what is not supported, and
a note on security. [Testing](testing.md) says which build "the current build"
is.

## Installing on another machine

Copy `dist/fsbpyr-ansible` to the target and link it by each command's name,
in the same directory. On the target, with `DEST` set to that directory:

```sh
install -m 755 fsbpyr-ansible "$DEST"/fsbpyr-ansible
for c in ansible ansible-config ansible-console ansible-doc ansible-galaxy ansible-inventory ansible-playbook ansible-pull ansible-vault fsbpyr-ansible-version; do ln -sf fsbpyr-ansible "$DEST/$c"; done
```

Or, once the file is in `$DEST`, let it make the links. It makes absolute
links to itself, one for each of the ten commands, prints them and exits:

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

On the build machine, with the current build, this printed `fsbpyr selftest:
all natives load (7 extensions)` and exited with status 0. It checks the
machine's libraries, not the cache; see
[Compiled libraries that do not load](#compiled-libraries-that-do-not-load).
The current build was built and run on Debian 13 on x86-64 with glibc 2.41,
and run in the containers of [The container
suite](testing.md#the-container-suite) and the Debian 13 containers that these
documents name; on no other machine or distribution.

## The cache

At its first start for a user, the executable unpacks the ansible package,
the collections and the compiled libraries into
`${XDG_CACHE_HOME:-~/.cache}/fsbpyr-ansible`. With the current build, a
first `ansible --version` unpacked 66 MB in 6,192 files: the ansible package
(8 MB), the collections (41 MB) and the compiled libraries of cryptography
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
cache directory is owned by another user or others may write to it; see
[The cache of a service, a cron job or a container](#the-cache-of-a-service-a-cron-job-or-a-container).

## Compiled libraries that do not load

The system's loader loads the compiled libraries from the cache. From a cache
on a file system mounted `noexec` none of the seven loads, and without
`libgcc_s.so.1` those of cryptography and rpds do not. Ansible itself catches
the `ImportError` and goes on without the library; without that of
cryptography, `ansible-vault encrypt` stops with `ansible-vault requires the
cryptography library in order to function`. This is the reason for the check
that follows.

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

## The cache of a service, a cron job or a container

The cache of [The cache](#the-cache) belongs to one user and is filled at
that user's first start. fsbpyr's manual says what it must be: the user's
own, writable, on a file system that allows execution, and neither it nor a
directory above it writable by other users, or by a group other than the
user's primary one, unless that directory is sticky, as `/tmp` is.
`FSBPYR_CACHE_DIR` names the directory. Without `HOME`, the cache is in the
home of the user's entry in the passwd file. With the current build:

- In Debian 12 containers, without `FSBPYR_CACHE_DIR`, with a read-only
  root, and as `nobody`, whose home `/nonexistent` does not exist,
  `ansible --version` printed a traceback of 24 lines and exited with
  status 1. Its last line names the directory and ends with `set
  FSBPYR_CACHE_DIR to a writable directory`.
- In such a container, with the cache on a `tmpfs` mounted `noexec`, the
  start was refused with status 70 and the line of
  [Compiled libraries that do not load](#compiled-libraries-that-do-not-load).
- On the build machine, a cache below a directory of mode 777 was refused
  with status 70 and `fsbpyr: cannot start PATH: refusing cache directory
  DIR: other users may write to it`. Below a directory of mode 1777, which
  is sticky, and below one of mode 775 of the user's primary group, the
  start passed.
- In a Debian 12 container, a cache that root had filled and opened to all
  with `chmod -R go+rX` was refused for `nobody` with status 70 and
  `refusing cache directory /rc: owned by another user`. Given to `nobody`
  with `chown -R`, it started, and fsbpyr's trace (`FSBPYR_TRACE=1`) showed
  that it unpacked nothing. So root can fill the cache of a user ahead of
  time, and users cannot share one.
- In that container, a user started without `HOME` and `XDG_CACHE_HOME` got
  the cache in the home of its passwd entry, `/home/u1/.cache/fsbpyr-ansible`.
  Under `env -i`, with no variable at all, `ansible localhost -m ping`
  passed: no locale variable is needed (see
  [Running the commands](usage.md#running-the-commands)).

## Upgrading

A command or a module keeps the file that it started from while it runs,
and each module that Ansible runs on localhost starts the file at its path
anew.
With the current build, on the build machine:

- `cp` of a build over the file while a play of it ran stopped with
  `cp: cannot create regular file 'PATH': Text file busy` and status 1, and
  the play ended with status 0. While nothing ran, `cp` over it passed.
- A start while `cp` writes the file sees what is written so far. Of the
  first 30,000,000 bytes of the file, a start stopped with `fsbpyr: cannot
  start PATH: integrity check failed: the file was modified or damaged` and
  status 70; of the first 2,000,000 bytes, with a segmentation fault, status
  139; and an empty file, as `cp` leaves it first, started through
  `timeout`, did nothing and exited with status 0.
- A file written beside it and renamed over it with `mv` takes its place at
  once. [The scale job](testing.md#the-scale-job) moves a second build over a
  copy of the executable 3 s into a play: the play passes, and its later
  modules run the new file, which unpacks a runtime of its own into the cache.

The links name the file and stay as they are. A release that adds a command
needs its link: `FSBPYR_INSTALL_LINKS` once more, or the loop of
[Installing on another machine](#installing-on-another-machine).

## Old cache trees

Each build unpacks into a directory of its own in the cache,
`runtime/ID`, and the directories of earlier builds stay. A first
`ansible --version` of the current build filled an empty cache on `tmpfs`
with 66 MB in 6,192 files. fsbpyr's manual says that a collection removes
what no process has used for 7 days, that a start sets one off at most once a
day, and that `FSBPYR_GC=1` collects at once instead of running the app.

With the current build, in a cache that held its tree and two copies of it,
whose `.lock` files were 10 and 3 days old, `FSBPYR_GC=1 fsbpyr-ansible`
printed `fsbpyr: collected DIR: removed runtime/ID; 0 temporary files; 2
kept` and exited with status 0: the copy of 10 days was gone. With `.gc`,
the stamp of the last collection, deleted, an ordinary `ansible --version`
removed another such copy, and the next one, with the stamp just written,
left one.

## Not supported

- Windows hosts: neither pywinrm nor pypsrp is inside, nor the collection
  ansible.windows. With the current build, `ansible -c winrm -m ping`
  stopped with `winrm or requests is not installed: No module named
  'winrm'`, and `-c psrp` with `pypsrp or dependencies are not installed: No
  module named 'pypsrp'`, both with status 2.
- Programs that import the `ansible` package, such as ansible-lint and
  molecule. They are not inside, and the executable has no pip to add them:
  in a Python file that it ran, `import pip` and `import ensurepip` failed
  with `ModuleNotFoundError`. They were not tried.
- musl, as on Alpine Linux: the shell says `not found`, status 127 (see
  [The container suite](testing.md#the-container-suite)).
- glibc below 2.34: the loader says ``version `GLIBC_2.34' not found``,
  status 1, on AlmaLinux 8 with glibc 2.28 (see the same section).
- Other machines than x86-64, such as aarch64: fsbpyr's manual says that it
  builds for the machine that it runs on, without cross builds. This project
  has not been built or run on any other.

## Security note

The executable is built with fsbpyr's `python-interpreter` setting, so that
Ansible can hand it module files to run on localhost. As fsbpyr's
documentation says, such an executable runs a Python file it is given, or a
program on its standard input, for whoever may start it. A sudo rule for
`fsbpyr-ansible` is a rule for `python`. A rule for one of its command links is
a rule for that command only if the caller cannot choose the arguments.
