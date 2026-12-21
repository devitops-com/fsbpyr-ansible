"""Entry points of fsbpyr-ansible: one function per Ansible command."""

import contextlib
import locale
import os
import sys
import warnings

# The collections of collections.yml are packed next to this file, in ansible_collections.
# Ansible looks for that directory in every entry of sys.path, after its configured
# collection paths, so a collection the user installs is found before the packed one.
sys.path.append(os.path.dirname(__file__))

# ansible.cli imports Ansible's SSH agent module at every start, and cryptography warns
# when that module imports its DSA classes. An fsbpyr executable ignores PYTHONWARNINGS,
# so the warning is filtered here, before any Ansible import.
warnings.filterwarnings("ignore", message="DSA is deprecated")

# Ansible catches the ImportError of a compiled library and goes on without it: pyyaml without
# libyaml, and ansible-vault stops with "requires the cryptography library". cryptography's Rust
# library fails to load from a cache on a noexec mount and without libgcc_s.so.1, and every
# command imports it at its start, so it is loaded here first and the command refuses to start,
# with the status of fsbpyr's own refusals. On noexec fsbpyr's message names FSBPYR_CACHE_DIR;
# the loader's names a missing library, and only then does the line add what to do.
try:
    import cryptography.hazmat.bindings._rust  # noqa: F401
except ImportError as error:
    missing = "cannot open shared object file" in str(error)
    hint = "; install the missing library" if missing else ""
    print(
        f"fsbpyr-ansible: cannot start: cryptography does not load: {error}{hint}", file=sys.stderr
    )
    sys.exit(70)

# fsbpyr refuses a start beyond the copies of the executable that one user may run at once, by
# default 4 per CPU and 16, at least 64 and at most 1024. Every module that Ansible runs on
# localhost is such a copy and inherits this environment, so the modules get fsbpyr's highest
# limit, unless the caller set one. This command itself was checked against the caller's.
if not os.environ.get("FSBPYR_MAX_INSTANCES"):
    os.environ["FSBPYR_MAX_INSTANCES"] = "4096"


def _coerce_c_locale() -> None:
    """Coerce the C locale to a UTF-8 one as CPython does at its start (PEP 538)."""
    # fsbpyr's embedded interpreter does not, and Ansible refuses a locale encoding other than
    # UTF-8, so without this it stops under env -i, cron or a systemd unit, or with LANG=C,
    # where the same ansible-core in a venv starts. LC_ALL=C stays an error, as in a venv.
    # PYTHONCOERCECLOCALE is not read, like the other PYTHON* variables that fsbpyr ignores.
    if os.environ.get("LC_ALL"):
        return
    # A locale the C library lacks leaves the C locale of the start, as in CPython.
    with contextlib.suppress(locale.Error):
        locale.setlocale(locale.LC_CTYPE, "")
    if locale.setlocale(locale.LC_CTYPE) != "C":
        return
    for name in ("C.UTF-8", "C.utf8", "UTF-8"):
        try:
            locale.setlocale(locale.LC_CTYPE, name)
        except locale.Error:
            continue
        # In the environment, for Ansible's own setlocale and the modules it starts.
        os.environ["LC_CTYPE"] = name
        return


_coerce_c_locale()

# In the named form, "fsbpyr-ansible ansible-pull ...", fsbpyr gives the command its bare
# name as sys.argv[0], where a link gives the link's absolute path. ansible-pull starts
# ansible and ansible-playbook from the directory of sys.argv[0], and the SSH password helper
# starts ansible from there, so a bare name, the named form's or one from "exec -a NAME",
# becomes the command's link beside the executable.
if os.sep not in sys.argv[0]:
    sys.argv[0] = os.path.join(os.path.dirname(sys.executable), sys.argv[0])


def adhoc() -> None:
    from ansible.cli.adhoc import main

    return main()


def config() -> None:
    from ansible.cli.config import main

    return main()


def console() -> None:
    from ansible.cli.console import main

    return main()


def doc() -> None:
    from ansible.cli.doc import main

    return main()


def galaxy() -> None:
    from ansible.cli.galaxy import main

    return main()


def inventory() -> None:
    from ansible.cli.inventory import main

    return main()


def playbook() -> None:
    from ansible.cli.playbook import main

    return main()


def pull() -> None:
    from ansible.cli.pull import main

    return main()


def vault() -> None:
    from ansible.cli.vault import main

    return main()
