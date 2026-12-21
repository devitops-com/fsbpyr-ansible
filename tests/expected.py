"""What the tests expect of a build, read from the files that pin it.

    fsbpyr-ansible tests/expected.py ROOT

prints "core VERSION", the ansible-core version of ROOT/app/uv.lock, one line
"distribution NAME VERSION" per package that the lock takes from a registry, then one line
"collection NAME [VERSION]" per collection of ROOT/collections.yml. The executable under test
runs it, so that tests/smoke.sh needs no other Python. On a failure it prints one line on stderr
and exits with status 1.
"""

import re
import sys
import tomllib
from pathlib import Path

import yaml

NAME = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
# one version, as against a range such as ">=2.0.0,<3" or "*"
EXACT_VERSION = re.compile(r"[0-9][0-9A-Za-z.+-]*")


def core_version(lock: Path) -> str:
    """The version of ansible-core in the uv lock file LOCK."""
    packages = tomllib.loads(lock.read_text()).get("package", [])
    versions = [package["version"] for package in packages if package["name"] == "ansible-core"]
    if len(versions) != 1:
        raise ValueError(f"{lock}: lists ansible-core {len(versions)} times, not once")
    return versions[0]


def distributions(lock: Path) -> list[tuple[str, str]]:
    """The name and version of every package that the uv lock file LOCK takes from a registry:
    all but the project itself."""
    packages = tomllib.loads(lock.read_text()).get("package", [])
    return [(p["name"], p["version"]) for p in packages if "registry" in p.get("source", {})]


def collections(requirements: Path) -> list[tuple[str, str | None]]:
    """The collections of the ansible-galaxy requirements file REQUIREMENTS, as (name, version).

    An entry is "NAME", "NAME:VERSION" or a mapping with "name" and, optionally, "version". The
    version is None for an entry without one and for a range. An entry whose name is not
    NAMESPACE.COLLECTION, such as a URL, raises ValueError: no check could name it.
    """
    content = yaml.safe_load(requirements.read_text()) or {}
    if not isinstance(content, dict):
        raise ValueError(f"{requirements}: is not a mapping with the key collections")
    listed = []
    for entry in content.get("collections") or []:
        if isinstance(entry, str):
            name, _, version = entry.partition(":")
        elif isinstance(entry, dict):
            name, version = entry.get("name"), entry.get("version")
        else:
            name, version = None, None
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise ValueError(f"{requirements}: {entry!r} does not name a NAMESPACE.COLLECTION")
        exact = version is not None and EXACT_VERSION.fullmatch(str(version))
        listed.append((name, str(version) if exact else None))
    return listed


if __name__ == "__main__":
    root = Path(sys.argv[1])
    try:
        lock = root / "app/uv.lock"
        lines = [f"core {core_version(lock)}"]
        lines += [f"distribution {name} {version}" for name, version in distributions(lock)]
        for name, version in collections(root / "collections.yml"):
            lines.append(f"collection {name} {version or ''}".rstrip())
    except (OSError, ValueError, KeyError, yaml.YAMLError) as error:
        # one line, also for a YAML error, whose message spans several
        sys.exit(f"tests/expected.py: {' '.join(str(error).split())}")
    print("\n".join(lines))
