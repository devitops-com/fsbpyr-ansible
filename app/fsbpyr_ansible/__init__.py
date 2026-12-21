"""Entry points of fsbpyr-ansible: one function per Ansible command."""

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
