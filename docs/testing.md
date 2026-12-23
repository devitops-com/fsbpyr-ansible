# Testing

How the executable `dist/fsbpyr-ansible`, the file that `make build` writes,
and the repository's own code are tested: what each test runs, needs and
covers, and what is not tested. What these documents say of "the current
build" was measured or repeated from 2026-12-21 to 2026-12-23 with
ansible-core 2.22.1, the six collections of `collections.yml` and
fsbpyr 0.35.0.

## The smoke test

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
[Many copies at once](usage.md#many-copies-at-once), with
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

The versions the checks expect come from the files that pin them: those of
ansible-core and the other distributions from `app/uv.lock`, those of the
collections from `collections.yml`. The executable itself reads them, with
`tests/expected.py`, in its first start of the run. `collections.yml` may use
any form of an `ansible-galaxy` requirements file, but each entry must name a
collection as `namespace.collection`. On one that does not, such as an entry
by URL, the script prints one line and exits with status 2 before any check.
Without an executable `dist/fsbpyr-ansible` it prints one line that names
`make build` and exits with status 2.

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

## The unit tests

`make pytest` runs the tests of `tests/` with pytest: those of `tests/lib.sh`,
the harness of `tests/smoke.sh`, which run small suites beside a stand-in
executable; those of `tests/expected.py`; those of `collection_text.py`;
those of `collection.py`, which run the script as a process in a temporary
directory, with the stand-ins of `tests/stubs/` for make, uv and
`ansible-galaxy` and without the network, and the real make on the targets
of the Makefile; those of `app/fsbpyr_ansible/version.py`, loaded by its
path, as importing the package would run its start-up code; those of
`release.py`, which run it as a process in git repositories that the tests
make, with the stand-ins of make and of `dist/fsbpyr-ansible-version` and a
git that logs what the script runs; those of `tests/test_makefile.py`,
which run rules of a copy of the Makefile with the real make in a temporary
directory: the fetch of the collections, with the stand-in of
`ansible-galaxy`, which must put what `collections.sha256` records into the
app, stop for another `FILES.json` or `MANIFEST.json`, a collection more and
one less, run again after a change to `collections.yml` or
`collections.sha256`, and take the collections of the fetch before out of
the app when it fails; the record of a build, with the stand-ins of fsbpyr
and uv, in git repositories that the tests make, in a tree that
`git archive` wrote and in a copy without `.git`; the targets that name no
file, which must be phony; and what `make release` and `make clean` run;
and those of `tests/test_docs.py`, which read `README.md`, the documents of
`docs/` and `CHANGELOG.md` without their code blocks, code spans, marks of
emphasis and link targets: every version that `README.md` or a document of
`docs/` states directly after the name of a distribution of `app/uv.lock` or
of a collection of `collections.yml` must be the pinned one, `README.md` must
state that of ansible-core, and `CHANGELOG.md` must state the pinned versions
of ansible-core and of each collection, as in `ansible-core 2.22.1`; and the
loop of
[Installing on another machine](operation.md#installing-on-another-machine)
must stand exactly once in `README.md` and `docs/` together and link each
command of `app/pyproject.toml`. The tests that make git repositories
run git without the configuration of the user and of the system, and are
skipped without git. uvx fetches pytest, at the version the Makefile pins in
`PYTEST_VERSION`, and the libraries that the header of `collection.py` names,
packaging and PyYAML, from PyPI at the first run. The tests run on the Python
of `app/.python-version`, leave no cache and no bytecode in the repository,
and write their result to `build/pytest/junit.xml`. `make check` runs
`make lint`, `make pytest`, `make smoke` and `make reproducible`, in that
order: the gate before a commit. `make containers`, after `make images` once,
and `make scale` run apart from it, and no make target runs
[The VM test](#the-vm-test). `make release` runs `make check` and
`make containers` on the tagged commit; see
[Releasing](maintenance.md#releasing).

## What the smoke test covers

There is one smoke check per collection that `collections.yml` lists, so their
number grows with the list. With the current build, `make smoke` ran 91
checks, which all passed, in 55 s with the build. They cover:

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
- `fsbpyr-ansible-version` through its link: nothing on stderr; the project
  and a version, a commit or `commit unknown`, a line `modified` and seven
  `runtime` lines with a version; the commit, its `source` line, or none
  where the record names no source, the `modified` line and the fsbpyr and
  uv of `app/fsbpyr_ansible/build-record.txt`, without which the check
  fails; only `distribution` lines that `app/uv.lock` pins, ansible-core
  among them; and the collections of `collections.yml`, as many, at their
  pinned versions. In the named form it must print the same, and given a
  Python file it must show its usage under its own name, exit with status 2
  and run nothing.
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

## What is not tested

Not tested with the current build: hosts over SSH other than the container's
own of [The container suite](#the-container-suite) and the two VMs of
[The VM test](#the-vm-test), become other than the cases there and in
[The cache](operation.md#the-cache) and
[Many copies at once](usage.md#many-copies-at-once), become methods other than
sudo, a comparison of output with a venv other than the one for the locale
below and that of the VM test, machines and distributions other than those
that these documents name, `ansible-console` beyond `--version` and one
`ping`, the plugins of the collections other than those named above and those
in `tests/vm`, a Python library beyond its one call, and community.docker
against a Docker daemon.

## Tests by hand

By hand, not by a make target, with the current build: the plays and the
Debian 13 containers of [Many copies at once](usage.md#many-copies-at-once),
of which `make scale` runs only a play of 100 hosts at the machine's default
limit and `make containers` none; and the containers of
[Compiled libraries that do not
load](operation.md#compiled-libraries-that-do-not-load),
of which `make containers` runs only `ansible --version`, with the cache on a
`noexec` mount and without `libgcc_s.so.1`. In a Debian 12 container with an
ordinary cache, the commands of that section all succeeded.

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

## The container suite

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
  [Localhost in an inventory](usage.md#localhost-in-an-inventory) among them,
  run on controllers without a Python.
- `tests/smoke.sh` in Debian 12 with a read-only root.
- The starts that must fail, in Debian 12 unless named: `ansible --version`
  with a read-only root and as `nobody`, both without `FSBPYR_CACHE_DIR`,
  with status 1 and a traceback of fsbpyr that ends with `set
  FSBPYR_CACHE_DIR to a writable directory`; with the cache on a `tmpfs`
  mounted `noexec`, and with every `libgcc_s.so.1` of the container deleted,
  with status 70 and the lines of
  [Compiled libraries that do not
  load](operation.md#compiled-libraries-that-do-not-load);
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
  [The cache](operation.md#the-cache) without `FSBPYR_CACHE_DIR`, and pass
  with it in the task's environment.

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
passed in a run that took 7 min 17 s with the build. Each of the nine runs of
`tests/smoke.sh` passed 89 checks, with the two of `ansible-pull` skipped, in
46 to 48 s; `ssh.sh` passed its 7 checks in 10 s.

## The scale job

`make scale` builds the file and runs `tests/scale.sh`, which no other
target runs. It needs fsbpyr, uv and about 7 GB of free memory, prints its
lines as `tests/smoke.sh` does and keeps its state in `build/scale`, isolated
as that script's is. When `MemAvailable` of `/proc/meminfo` is below 8 GiB,
it prints one line and exits with status 2 before any check, so that the
job does not take the memory of the machine's other programs. Before the
checks it builds a second executable into `build/scale/work/new`, from a
copy of `app/` without the collections and the record of the build, and with
one comment line more in `app/fsbpyr_ansible/__init__.py`. Its checks:

- `ansible-playbook -f 100` on 100 hosts of an inventory with the local
  connection and the variable of
  [Localhost in an inventory](usage.md#localhost-in-an-inventory), each
  running `sleep 5`, at the default limit of copies; two such plays at once;
  and the same play with the `ansible-playbook` of `build/galaxy/venv`, whose
  hosts then run the venv's Python.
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
took 43 s and 45 s with the build. The peak was 3,391,343 kB and
3,375,263 kB for the executable, 2,994,471 kB and 2,980,928 kB for the venv,
1.13 times as much, and in the second run the machine's available memory
fell by up to 6.9 GiB during the job.

## The VM test

`tests/vm/run.sh` runs Ansible as in production: one playbook makes two VMs
with qemu, Debian 13 and Rocky 10, and works on both at the same time over
SSH; then 150 of its modules run at the same moment on the controller. No
make target runs it. The kind `venv` is there to compare with:

```sh
tests/vm/run.sh dist   # with dist/fsbpyr-ansible
tests/vm/run.sh venv   # with a venv of the same lock and collections
```

Both need `make build` before, KVM, qemu, cloud-localds, ssh, the network
and 14 GB of free memory, 8 for the VMs and 6 for the modules, which the
script does not check; `venv` also needs uv. The VMs take the ports 22220
and 22221 for SSH and 28080 and 28081 for HTTP on 127.0.0.1; `VM_SSH_PORT`
and `VM_HTTP_PORT` set the first of each pair. A run does and checks this:

- Over SSH with pipelining, and with become through sudo, it installs Apache
  with a static page, which the controller must get back unchanged, and
  MariaDB, PHP and WordPress. The controller writes an article through
  WordPress's REST interface, which an anonymous visitor must not see as a
  draft, and must see once published, on its page and on the front page.
- On 150 hosts with the local connection and the variable of
  [Localhost in an inventory](usage.md#localhost-in-an-inventory), with 150
  forks, each module leaves a file and waits up to 120 s for the files of
  all, so that the task passes only when all 150 run at once. Then each host
  gets the article of one of the two VMs, which take turns.
- SELinux on Rocky must still be enforcing, and no module file may be left
  on a VM. Then the VMs are powered off and their disks deleted.

A run writes only below `build/vm`, apart from uv's own cache with `venv`,
and uses nothing of `~/.ssh`. Its logs, at Ansible's highest verbosity, are
`ansible.log`, `stdout.log` and `stderr.log` in `build/vm/dist` or
`build/vm/venv`, or in `build/vm/NAME` with a NAME as second argument, and
those of the VMs are in `evidence/` there. A new run empties that directory.
The script exits with the status of the playbook; when it stops before it,
with 2 for what it checks itself, else with the status of the command that
failed. After a failure the VMs that still run are not stopped: the script
prints how to log in to each and how to stop it, and refuses a new run in the
same directory while one of them runs. `ANSIBLE_PIPELINING=0` in its
environment turns pipelining off. On more than 33 CPUs the default limit of
copies is above 150, and a run does not show that the command sets a higher
one.

With the current build on Debian 13 and 24 CPUs, ten runs, one after
another, ended with status 0 and no failed task or unreachable host. With
pipelining the executable took 142 and 148 s and the venv 142 and 141 s;
without it, 178 s and 267 s; with pipelining and Ansible's normal logging,
from a changed copy of the script, 162 and 229 s against 141 and 146 s. In
the two longest runs, one of each kind, Rocky's package manager took 108 and
114 s before it began to install Apache, in the others 12 to 33 s.

At the highest verbosity, the 577 task results of a run had the same status
with both kinds, and their values differed only in what also differs between
two runs of one kind, such as times, keys and the order of systemd's lists.
With normal logging, `ansible.log` and `stdout.log` had the same lines but
for numbers, the name of the run and the order of some; only the venv's
`stderr.log` had cryptography's DSA warning. With pipelining no module file
was copied to a VM. A count every 0.1 s found 150 copies of the executable
at once, where the default limit is 112. By hand and without the VMs, the
task in which they wait for each other passed on all 150 hosts without
`FSBPYR_MAX_INSTANCES`; with `FSBPYR_MAX_INSTANCES=112` set by the caller 39
modules were refused with status 70 and the other 111 waited in vain.
Rocky's audit log had no denial. The machine's available memory fell by 5.3
to 13.5 GiB during a run, with other programs running.

Not tested: hosts on a real network, as the VMs are at 127.0.0.1 behind
qemu's user networking; other distributions as managed hosts than these two
and the Debian 12 of [The container suite](#the-container-suite); a VM that
becomes unreachable during a run; two runs at once; and a machine with more
than 33 CPUs.

## Linting

`make lint` checks the repository's own files. Astral's ruff lints the Python
files (`ruff check`) and checks their format (`ruff format --check`), ty
checks their types, and shellcheck checks the shell scripts of `tests/`
together with the files they source (`shellcheck -x tests/*.sh
tests/containers/*.sh tests/stubs/*`), so `tests/smoke.sh` with
`tests/lib.sh`, the scripts of the container suite and of the scale job, and
the stand-ins of `tests/stubs/`. `tests/vm/run.sh` is not among them; run on
it by hand, the same shellcheck found nothing. The Makefile pins
each tool in `RUFF_VERSION`, `TY_VERSION` and `SHELLCHECK_PY_VERSION` (the
PyPI package shellcheck-py, which ships shellcheck) and runs it with `uvx`:
uv fetches each version from PyPI at its first use, and nothing has to be
installed but uv and a Python for uv to run the tools on. Their settings are
in `ruff.toml` and `ty.toml`. The files that git ignores, among them the
fetched collections, `build/` and `dist/`, are not checked. `ruff format
--check` also reads the Markdown files: of the 30 files that it counted, 19
were Python and 11 were Markdown, the 7 documents of `docs/` among them.

ty resolves the imports in the venv of `ansible-galaxy`, which `make lint`
makes first when it is missing, and takes the Python version from it. pytest
is not in that venv, so in the test files `tests/test_*.py` ty does not report
an import it cannot resolve. Nor are the libraries of the extra `collections`,
which the venv is made without, so neither does ty in
`tests/smoke/libraries.py`. `collection.py` is a script with inline
metadata, which ty checks in an environment of its own; `extra-paths` in
`ty.toml` lets it find `collection_text.py` beside it. ruff gets the version
from `app/.python-version` through the Makefile.

The pytest of `make pytest` and the pip-audit of `make audit` are pinned the
same way, in `PYTEST_VERSION` and `PIP_AUDIT_VERSION`.
