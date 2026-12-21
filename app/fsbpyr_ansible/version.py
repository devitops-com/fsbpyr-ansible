"""The command fsbpyr-ansible-version: what this executable was built from and what it holds."""

import argparse
import decimal
import json
import platform
import re
import sqlite3
import ssl
import zlib
from compression import zstd
from importlib import metadata
from pathlib import Path
from xml.parsers import expat

from packaging.utils import canonicalize_name

PACKAGE = Path(__file__).parent
PROJECT = "fsbpyr-ansible"


def record(text: str) -> dict[str, str]:
    """The lines "KEY VALUE" that "make build" wrote to build-record.txt, by key."""
    return dict(line.split(" ", 1) for line in text.splitlines() if " " in line)


def source(fields: dict[str, str]) -> list[str]:
    """The lines about the source. A commit that is no commit, as in a tree that neither git nor
    "git archive" has filled in, is unknown, and so is whether such a tree was modified."""
    commit = fields.get("commit", "")
    if not re.fullmatch("[0-9a-f]{40}", commit):
        return ["commit unknown", "modified unknown"]
    name = fields.get("source", "")
    modified = fields.get("modified", "")
    return [
        *([f"source {name}"] if re.fullmatch("[0-9A-Za-z._-]+", name) else []),
        f"commit {commit}",
        f"modified {modified if modified in ('no', 'yes') else 'unknown'}",
    ]


def distributions() -> list[str]:
    """One line per packed distribution but the project's own."""
    found = {
        (canonicalize_name(distribution.name), distribution.version)
        for distribution in metadata.distributions()
    }
    return [f"distribution {name} {version}" for name, version in sorted(found) if name != PROJECT]


def collections(package: Path) -> list[str]:
    """One line per packed collection, from its MANIFEST.json."""
    lines = []
    for manifest in package.glob("ansible_collections/*/*/MANIFEST.json"):
        info = json.loads(manifest.read_bytes())["collection_info"]
        lines.append(f"collection {info['namespace']}.{info['name']} {info['version']}")
    return sorted(lines)


def runtime() -> list[str]:
    """CPython and the libraries that fsbpyr embeds with it, as each reports its own version."""
    versions = {
        "cpython": platform.python_version(),
        "expat": ".".join(map(str, expat.version_info)),
        "libmpdec": decimal.__libmpdec_version__,
        "openssl": ssl.OPENSSL_VERSION.split()[1],
        "sqlite": sqlite3.sqlite_version,
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "zstd": ".".join(map(str, zstd.zstd_version_info[:3])),
    }
    return [f"runtime {name} {version}" for name, version in versions.items()]


def lines() -> list[str]:
    """The whole report."""
    stamp = PACKAGE / "build-record.txt"
    fields = record(stamp.read_text() if stamp.is_file() else "")
    return [
        f"{PROJECT} {metadata.version(PROJECT)}",
        *source(fields),
        "# Python distributions, pinned by app/uv.lock",
        *distributions(),
        "# Ansible collections, pinned by collections.yml and collections.sha256",
        *collections(PACKAGE),
        "# Not pinned by the repository: the fsbpyr and the uv that built this file, and the",
        "# runtime that this fsbpyr embeds",
        f"built-with fsbpyr {fields.get('fsbpyr') or 'unknown'}",
        f"built-with uv {fields.get('uv') or 'unknown'}",
        *runtime(),
    ]


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    print(*lines(), sep="\n")
