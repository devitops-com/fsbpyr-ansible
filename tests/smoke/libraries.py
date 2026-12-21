"""One call of each Python library that app/pyproject.toml names, made by the executable under test.

    fsbpyr-ansible tests/smoke/libraries.py ROOT/app/pyproject.toml

calls each library of "dependencies" and of the extra "collections" but ansible-core, and prints
"ok   NAME" or "FAIL NAME: REASON" for it. A call uses what the library ships beside its modules,
such as a data file, which an import alone does not read. A library without a call here fails
too, so that every library added gets one. The status is 1 when one failed.
"""

import io
import ssl
import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def jsonschema() -> None:
    import jsonschema

    schema = {"type": "object", "required": ["name"]}
    # against the meta-schema of Draft 2020-12, a file of jsonschema-specifications
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    validator.validate({"name": "smoke"})
    errors = [error.validator for error in validator.iter_errors({})]
    assert errors == ["required"], errors


def netaddr() -> None:
    import netaddr

    # the registry of the IEEE, a file of netaddr
    org = netaddr.EUI("00-1B-63-84-45-E6").oui.registration().org
    assert org == "Apple, Inc.", org


def requests() -> None:
    import requests.certs

    # the certificates that requests verifies servers with, a file of certifi
    assert ssl.create_default_context(cafile=requests.certs.where()).get_ca_certs()


def textfsm() -> None:
    import textfsm

    template = "Value NAME (\\S+)\n\nStart\n  ^interface ${NAME} -> Record\n"
    table = textfsm.TextFSM(io.StringIO(template)).ParseText("interface Eth0\ninterface Eth1\n")
    assert table == [["Eth0"], ["Eth1"]], table


def ttp() -> None:
    import ttp

    parser = ttp.ttp(data="interface Eth0\n", template="interface {{ name }}\n")
    parser.parse()
    result = parser.result()
    assert result == [[{"name": "Eth0"}]], result


def xmltodict() -> None:
    import xmltodict

    document = {"smoke": {"@id": "1", "item": ["a", "b"]}}
    parsed = xmltodict.parse(xmltodict.unparse(document))
    assert parsed == document, parsed


# by the library's name as packaging normalizes it, in which "-" stands for the "_" of a function
CALLS: dict[str, Callable[[], None]] = {
    call.__name__.replace("_", "-"): call
    for call in (jsonschema, netaddr, requests, textfsm, ttp, xmltodict)
}


def libraries(pyproject: Path) -> list[str]:
    """The normalized names of the libraries of "dependencies" and of the extra "collections" of
    PYPROJECT, each once, in their order."""
    project = tomllib.loads(pyproject.read_text())["project"]
    lines = [*project["dependencies"], *project["optional-dependencies"]["collections"]]
    return list(dict.fromkeys(canonicalize_name(Requirement(line).name) for line in lines))


if __name__ == "__main__":
    failed = False
    for library in libraries(Path(sys.argv[1])):
        if library == "ansible-core":
            continue
        call = CALLS.get(library)
        if call is None:
            print(f"FAIL {library}: tests/smoke/libraries.py has no call for it")
            failed = True
            continue
        try:
            call()
        except Exception as error:
            print(f"FAIL {library}: {type(error).__name__}: {error}")
            failed = True
        else:
            print(f"ok   {library}")
    sys.exit(1 if failed else 0)
