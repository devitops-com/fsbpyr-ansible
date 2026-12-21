"""Runs a command and writes the largest sum of the proportional set sizes (Pss) of the command and
its descendants.

    python tests/scale/peak_pss.py FILE COMMAND [ARGUMENT...]

tests/scale.sh runs it with the Python of build/galaxy/venv. The processes are read from /proc
five times a second, and a descendant is found by its parent, as Ansible's workers start sessions
of their own. FILE gets one line, the peak in kB; the exit status is the command's.
"""

import subprocess
import sys
import time
from pathlib import Path

INTERVAL = 0.2


def parents() -> dict[int, int]:
    """The parent of every process that can be read, by process id."""
    found = {}
    for process in Path("/proc").iterdir():
        if not process.name.isdigit():
            continue
        try:
            stat = (process / "stat").read_text()
        except OSError:
            continue  # the process ended
        # after the command's name, which may contain blanks and ")": the state, then the parent
        found[int(process.name)] = int(stat.rpartition(")")[2].split()[1])
    return found


def tree_pss(root: int) -> int:
    """The sum in kB of the Pss of ROOT and its descendants."""
    parent = parents()
    total = 0
    for pid in parent:
        ancestor = pid
        while ancestor != root and ancestor in parent:
            ancestor = parent[ancestor]
        if ancestor != root:
            continue
        try:
            rollup = Path(f"/proc/{pid}/smaps_rollup").read_text()
        except OSError:
            continue  # the process ended
        total += sum(
            int(line.split()[1]) for line in rollup.splitlines() if line.startswith("Pss:")
        )
    return total


def main() -> int:
    command = subprocess.Popen(sys.argv[2:], stdin=subprocess.DEVNULL)
    peak = 0
    while command.poll() is None:
        peak = max(peak, tree_pss(command.pid))
        time.sleep(INTERVAL)
    Path(sys.argv[1]).write_text(f"{peak}\n")
    return command.returncode


if __name__ == "__main__":
    sys.exit(main())
