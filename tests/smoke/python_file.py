"""Run by tests/smoke.sh as "fsbpyr-ansible PATH a b": the line shows that the file ran, with its
arguments, on the executable as its Python."""

import sys

print("python file ran:", 6 * 7, sys.argv[1:], sys.executable)
