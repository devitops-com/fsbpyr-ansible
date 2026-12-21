"""A filter of the same name as community.general's dict_kv, in a collection on
ANSIBLE_COLLECTIONS_PATH: tests/smoke.sh tells the two apart by what they return."""


def dict_kv(value: object, key: str) -> dict[str, str]:
    return {key: "from the user's collection"}


class FilterModule:
    def filters(self) -> dict:
        return {"dict_kv": dict_kv}
