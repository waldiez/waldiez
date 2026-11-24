# SPDX-License-Identifier: Apache-2.0
"""Templates: leaf by leaf, types kept for a lone placeholder, nothing like str.format."""

from typing import TYPE_CHECKING

from waldiez.flow.templates import (
    Names,
    json_equal,
    leaves,
    path_exists,
    placeholders,
    render,
    render_leaves,
)

if TYPE_CHECKING:
    from pydantic import JsonValue

NAMES: Names = {
    "input": {"id": 42, "text": "hello", "tags": ["a", "b"]},
    "context": {"ok": True, "ticket": {"category": "billing"}, "pending": None},
    "last": {"text": "done", "speaker": "writer"},
}


def test_a_lone_placeholder_keeps_its_type() -> None:
    assert render("{input.id}", NAMES) == 42  # noqa: PLR2004 - the value in NAMES
    assert render("{input.tags}", NAMES) == ["a", "b"]
    assert render("{context.ok}", NAMES) is True
    assert render("{context.ticket}", NAMES) == {"category": "billing"}


def test_inside_text_values_become_text() -> None:
    assert render("#{input.id}: {input.text}", NAMES) == "#42: hello"
    rendered = render("ok={context.ok} t={context.ticket}", NAMES)
    assert rendered == 'ok=true t={"category": "billing"}'


def test_a_name_written_later_is_null_alone_and_empty_in_text() -> None:
    assert render("{context.pending}", NAMES) is None
    assert render("{context.status}", NAMES) is None
    assert render("status: {context.status}.", NAMES) == "status: ."


def test_no_format_specs_or_expressions() -> None:
    for text in ("{input.id:>10}", "{input[id]}", "{input.id + 1}", "{0}", "{}", "{Input.id}"):
        assert render(text, NAMES) == text
        assert placeholders(text) == []


def test_names_are_keys_never_attributes() -> None:
    assert render("{input.__class__}", NAMES) is None
    assert render("{input.text.upper}", NAMES) is None


def test_ids_with_dashes_are_names() -> None:
    assert placeholders("{results.status-check}") == [["results", "status-check"]]


def test_render_leaves_renders_each_string_on_its_own() -> None:
    value: JsonValue = {
        "id": "{input.id}",
        "msg": ["{last.speaker} said {last.text}", 3],
        "n": None,
    }
    assert render_leaves(value, NAMES) == {"id": 42, "msg": ["writer said done", 3], "n": None}


def test_leaves_give_json_pointers() -> None:
    assert list(leaves({"a/b": ["x", {"c~": "y"}], "n": 1}, "/out")) == [
        ("/out/a~1b/0", "x"),
        ("/out/a~1b/1/c~0", "y"),
    ]


def test_path_exists_tells_null_from_missing() -> None:
    context = NAMES["context"]
    assert path_exists(context, ["pending"])
    assert path_exists(context, ["ticket", "category"])
    assert not path_exists(context, ["ticket", "owner"])
    assert not path_exists(context, ["ok", "x"])


def test_json_equality_keeps_bools_apart_from_numbers() -> None:
    assert json_equal(1, 1.0)
    assert json_equal({"a": [1, True]}, {"a": [1.0, True]})
    assert json_equal("x", "x")
    assert json_equal(None, None)
    pairs: list[tuple[JsonValue, JsonValue]] = [
        (True, 1),
        (0, False),
        ([1], [True]),
        ({"a": 1}, {"a": True}),
        ([1, 2], [1]),
        ({"a": 1}, {"b": 1}),
        ("1", 1),
        (None, 0),
        (True, False),
    ]
    for left, right in pairs:
        assert not json_equal(left, right), (left, right)
