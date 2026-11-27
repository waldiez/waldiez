# SPDX-License-Identifier: Apache-2.0
"""What a structured reply must be, whichever engine made it."""

from waldiez.flow.model import JsonObject
from waldiez.flow.replies import NAMED_PROBLEMS, mismatch, reply_problems

TICKET: JsonObject = {
    "type": "object",
    "properties": {"category": {"type": "string"}, "tags": {"type": "array"}},
    "required": ["category"],
}


def test_a_matching_reply_has_no_problems() -> None:
    assert reply_problems(TICKET, {"category": "billing", "tags": []}) == []


def test_problems_say_where_they_are_in_a_stable_order() -> None:
    assert reply_problems(TICKET, {"tags": 3, "category": 7}) == [
        "at /category: 7 is not of type 'string'",
        "at /tags: 3 is not of type 'array'",
    ]


def test_a_problem_with_the_whole_reply_names_no_place() -> None:
    assert reply_problems(TICKET, {}) == ["'category' is a required property"]
    assert reply_problems(TICKET, None) == ["None is not of type 'object'"]


def test_a_mismatch_names_the_first_problems_and_counts_the_rest() -> None:
    problems = [f"p{i}" for i in range(NAMED_PROBLEMS + 2)]
    assert mismatch("triage", problems[:1]) == (
        "triage's reply does not match its response_schema: p0"
    )
    named = "; ".join(problems[:NAMED_PROBLEMS])
    assert mismatch("triage", problems) == (
        f"triage's reply does not match its response_schema: {named} (and 2 more)"
    )
