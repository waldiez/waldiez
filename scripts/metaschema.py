# SPDX-License-Identifier: Apache-2.0
"""The JSON Schema 2020-12 metaschema, for the editor to check a flow's embedded schemas.

A flow carries JSON Schemas of its own (``input_schema``, ``response_schema``…),
and the loader refuses one that is not valid. The editor's validator ships no
metaschema, and does not follow ``$dynamicRef``, so it would pass a mistake
nested in a schema. This writes the metaschema the locked
``jsonschema-specifications`` holds, its vocabularies beside it, with each
``$dynamicRef`` to ``#meta`` made a plain ``$ref`` to the root: for checking a
schema (not extending the metaschema), the two mean the same.

Run ``python -m scripts.metaschema`` after the lock moves (it writes `OUT`, or
the path given); a test fails while the written file is out of step.
"""

import json
import sys
from importlib.resources import files
from pathlib import Path

from pydantic import JsonValue

from waldiez.flow.values import strict_json

#: The metaschema's root, which every vocabulary's ``$dynamicRef`` means.
ROOT = "https://json-schema.org/draft/2020-12/schema"
#: Where the locked package keeps the 2020-12 metaschema and its vocabularies.
SOURCE = files("jsonschema_specifications") / "schemas" / "draft202012"
#: Where the editor reads it.
OUT = Path(__file__).parent.parent / "frontend/react/src/flow/json-schema-2020-12.json"


def _static(value: JsonValue) -> JsonValue:
    if isinstance(value, dict):
        return {
            ("$ref" if key == "$dynamicRef" and item == "#meta" else key): (
                ROOT if key == "$dynamicRef" and item == "#meta" else _static(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_static(item) for item in value]
    return value


def build() -> str:
    """The file's text: the root, then each vocabulary it names, as JSON."""
    root = strict_json((SOURCE / "metaschema.json").read_text("utf-8"))
    assert isinstance(root, dict)  # noqa: S101 - the package's own document
    vocabularies = [
        strict_json((SOURCE / "vocabularies" / name).read_text("utf-8")) for name in _named(root)
    ]
    data: JsonValue = {
        "root": _static(root),
        "vocabularies": [_static(v) for v in vocabularies],
    }
    return json.dumps(data, indent=2) + "\n"


def _named(root: dict[str, JsonValue]) -> list[str]:
    """The vocabularies the root brings in with ``allOf`` (``meta/<name>``), sorted."""
    parts = root.get("allOf")
    assert isinstance(parts, list)  # noqa: S101 - the package's own document
    return sorted(
        str(part["$ref"]).removeprefix("meta/") for part in parts if isinstance(part, dict)
    )


def main(argv: list[str]) -> int:
    """Write the file: at the path ``argv`` names, else at `OUT`."""
    out = Path(argv[0]) if argv != [] else OUT
    _ = out.write_text(build(), "utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
