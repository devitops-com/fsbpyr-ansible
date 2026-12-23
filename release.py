"""Checks that the work tree is the release that its tag names, runs the gates on it and writes the
notes and the list of the release to build/release. It changes no tracked file, makes no commit
and no tag, and pushes and publishes nothing. See "Releasing" in docs/maintenance.md.

    make release
"""

import datetime
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

PROG = Path(__file__).name
ROOT = Path(__file__).resolve().parent
BRANCH = "main"
REPOSITORY = "devitops-com/fsbpyr-ansible"
# "make check" and "make containers", on the tagged commit
GATES = ("check", "containers")
COLLECTIONS = Path("app/fsbpyr_ansible/ansible_collections")
OUTPUT = Path("build/release")
REPORTER = Path("dist/fsbpyr-ansible-version")

VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
UNRELEASED = "## [Unreleased]"
LINK_REFERENCE = re.compile(r"\[[^\]]+\]: \S")

# One line per paragraph, so that the notes read right whether or not GitHub breaks lines at
# their newlines
NOTES = """\
fsbpyr-ansible {version} is this repository at the tag v{version}. No executable is published: \
you build it. Your build fetches ansible-core and the other Python distributions from PyPI and \
the collections from Ansible Galaxy, and fsbpyr adds CPython and the libraries that it embeds, \
each under its own licence.

```sh
git clone --branch v{version} --depth 1 https://github.com/{repository}.git
cd fsbpyr-ansible
make build
```

The build needs fsbpyr, uv, a CPython of the version in `app/.python-version` that uv finds, \
make, coreutils and git; see README.md. The attached `fsbpyr-ansible-{version}-pins.txt` lists \
what a build from this tag packs, as the build that was tested for this release reports it. \
`dist/fsbpyr-ansible-version` prints the same list for your build.

## Changes

{section}"""


class Failure(Exception):
    """An error that is reported in one line, without a traceback."""


def changelog_section(changelog: str, version: str) -> tuple[str, str]:
    """The date and the entries of the section "## [VERSION] - YYYY-MM-DD", which must be the
    first one below a "## [Unreleased]" without entries. The entries end at the next section, at
    the link references or at the end; the blank lines at their ends are left out."""
    lines = changelog.splitlines()
    if lines.count(UNRELEASED) != 1:
        raise Failure(f'CHANGELOG.md has no "{UNRELEASED}", or more than one')
    below = lines[lines.index(UNRELEASED) + 1 :]
    wanted = f"## [{version}] - YYYY-MM-DD"
    start = next((index for index, line in enumerate(below) if line.strip()), len(below))
    heading = below[start] if start < len(below) else ""
    if heading and not heading.startswith("## "):
        raise Failure(
            f'CHANGELOG.md has entries under "{UNRELEASED}": they belong under "{wanted}"'
        )
    dated = rf"## \[{re.escape(version)}\] - ([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
    match = re.fullmatch(dated, heading)
    try:
        date = datetime.date.fromisoformat(match[1]) if match else None
    except ValueError:
        date = None
    if date is None:
        raise Failure(
            f'CHANGELOG.md: the section below "{UNRELEASED}" is "{heading}", not "{wanted}"'
        )
    body: list[str] = []
    for line in below[start + 1 :]:
        if line.startswith("## ") or LINK_REFERENCE.match(line):
            break
        body.append(line)
    if not any(line.startswith("- ") for line in body):
        raise Failure(f'CHANGELOG.md: the section "{heading}" has no entry')
    filled = [index for index, line in enumerate(body) if line.strip()]
    return date.isoformat(), "\n".join(body[filled[0] : filled[-1] + 1]) + "\n"


def notes(version: str, section: str) -> str:
    """The notes of the release on GitHub: what a release is, then the entries of its section."""
    return NOTES.format(version=version, repository=REPOSITORY, section=section)


def identity(version: str, commit: str) -> list[str]:
    """The first lines that fsbpyr-ansible-version prints for a build of the release."""
    return [f"fsbpyr-ansible {version}", f"source v{version}", f"commit {commit}", "modified no"]


def git(*arguments: str) -> str:
    """The output of a git command, without the newline at its end."""
    done = subprocess.run(["git", *arguments], check=True, stdout=subprocess.PIPE, text=True)
    return done.stdout.rstrip("\n")


def release() -> tuple[str, str, str]:
    """The version, the commit and the entries of the release, when the work tree is one: clean,
    on the branch of the releases, with the annotated tag of the version at HEAD and the section
    of the version in CHANGELOG.md, dated as the tag."""
    if not Path(".git").exists():
        raise Failure("this directory is not the root of a git work tree")
    # untracked files also where status.showUntrackedFiles would hide them
    if changes := git("status", "--porcelain", "--untracked-files=normal"):
        raise Failure(f"the work tree is not clean; git status shows:\n{changes}")
    if (branch := git("branch", "--show-current")) != BRANCH:
        raise Failure(f"a release is made from {BRANCH}, not from {branch or 'a detached HEAD'}")
    pyproject = tomllib.loads(Path("app/pyproject.toml").read_text(encoding="utf-8"))
    version = pyproject["project"]["version"]
    if not VERSION_PATTERN.fullmatch(version):
        raise Failure(f'app/pyproject.toml: the version "{version}" is not X.Y.Z')
    commit = git("rev-parse", "HEAD")
    # the pattern also lists the refs below it, such as refs/tags/vX.Y.Z/x, hence the refname
    ref = f"refs/tags/v{version}"
    fields = "%(refname) %(objecttype) %(*objectname) %(taggerdate:short)"
    tag = git("for-each-ref", f"--format={fields}", ref).split()
    if tag[:3] != [ref, "tag", commit]:
        raise Failure(
            f"HEAD has no annotated tag v{version}:"
            f' git tag -a v{version} -m "fsbpyr-ansible {version}"'
        )
    changelog = Path("CHANGELOG.md").read_text(encoding="utf-8")
    date, section = changelog_section(changelog, version)
    if date != tag[3]:
        raise Failure(f"CHANGELOG.md dates {version} {date}, and the tag v{version} is of {tag[3]}")
    return version, commit, section


def report() -> bytes:
    """What the built executable reports about itself, started without input, without the
    caller's settings of fsbpyr and with a cache of its own, which is removed afterwards, so that
    build/release holds only what a run writes there."""
    cache = ROOT / OUTPUT / "cache"
    inherited = {name: value for name, value in os.environ.items() if name[:7] != "FSBPYR_"}
    own = {"FSBPYR_CACHE_DIR": str(cache), "FSBPYR_MAX_INSTANCES": "0"}
    try:
        done = subprocess.run(
            [str(REPORTER)],
            check=True,
            env=inherited | own,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            timeout=120,
        )
    finally:
        shutil.rmtree(cache, ignore_errors=True)
    return done.stdout


def main() -> None:
    """The steps of "make release" in "Releasing" in docs/maintenance.md."""
    os.chdir(ROOT)
    # git reads the repository of ROOT, not one that the caller's GIT_DIR and the like name, as
    # in a git hook, and the gates do not see them either
    for name in git("rev-parse", "--local-env-vars").split():
        os.environ.pop(name, None)
    version, commit, section = release()
    # A file of an earlier run must not outlive a run that fails, and the gates test what a build
    # fetches from Ansible Galaxy today, which the build checks against collections.sha256.
    shutil.rmtree(OUTPUT, ignore_errors=True)
    shutil.rmtree(COLLECTIONS, ignore_errors=True)
    subprocess.run(["make", *GATES], check=True)
    pins = report()
    if pins.decode(errors="replace").splitlines()[:4] != (wanted := identity(version, commit)):
        lines = ", ".join(f'"{line}"' for line in wanted)
        raise Failure(
            f"{REPORTER} does not report a build of the release: it does not start {lines}"
        )
    pins_file = OUTPUT / f"fsbpyr-ansible-{version}-pins.txt"
    notes_file = OUTPUT / "notes.md"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    pins_file.write_bytes(pins)
    notes_file.write_text(notes(version, section), encoding="utf-8")
    print(f"""\
Wrote {notes_file} and {pins_file}.
Nothing was pushed or published. To publish, read both files, then run in this order:
  git push --atomic origin {BRANCH} v{version}
  git push --atomic hub {BRANCH} v{version}
  gh release create v{version} --repo {REPOSITORY} --verify-tag \
--title "fsbpyr-ansible {version}" --notes-file {notes_file} {pins_file}""")


if __name__ == "__main__":
    try:
        main()
    except Failure as failure:
        sys.exit(f"{PROG}: {failure}")
    except subprocess.CalledProcessError as error:
        sys.exit(f"{PROG}: {' '.join(error.cmd)} failed with exit status {error.returncode}")
    except (OSError, subprocess.TimeoutExpired) as error:
        sys.exit(f"{PROG}: {error}")
    except KeyboardInterrupt:
        sys.exit(130)
