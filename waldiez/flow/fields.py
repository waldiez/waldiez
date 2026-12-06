# SPDX-License-Identifier: Apache-2.0
"""The fields a value is known to have: a turn's, and a conversation's result.

A template may read a field of a value (``{context.ticket.category}``,
``{results.review.verdict}``) only where the loader can tell the field is
there. Each function says what is known: a set of field names, the empty set
for text (which has none), or None when the value may have any fields, such as
a tool's return or an object schema that lists no properties.
"""

from .model import Flow, HumanParticipant, LlmParticipant, Participant

#: The field names known for a value; None when it may have any.
Fields = frozenset[str] | None


def turn_fields(part: Participant) -> Fields:
    """The fields of a turn ``part`` takes: its structured reply's, or none for text."""
    if isinstance(part, HumanParticipant):
        return frozenset()
    if isinstance(part, LlmParticipant):
        if part.response_schema is None:
            return frozenset()
        props = part.response_schema.get("properties")
        return frozenset(props) if isinstance(props, dict) else None
    return None  # a function's or an agent's: whatever it returns


def result_fields(flow: Flow, cid: str) -> Fields:
    """The fields of conversation ``cid``'s result, in every way its run can end.

    A summary is text. A ``participant`` result is that participant's turn. A
    ``last`` result is whoever spoke last, so only the fields every speaker's
    turn has.
    """
    conv = flow.conversations[cid]
    spec = conv.result
    if spec.source == "summary":
        return frozenset()
    speakers = conv.participants if spec.source == "last" else [spec.participant]
    known = [turn_fields(flow.participants[p]) for p in speakers if p in flow.participants]
    found = frozenset[str]() if known == [] else None
    for fields in known:
        if fields is None:
            return None
        found = fields if found is None else found & fields
    return found


def field_problem(what: str, rest: list[str], known: Fields) -> str | None:
    """What is wrong with reading ``rest`` inside ``what``, whose fields are ``known``."""
    if rest == [] or known is None or rest[0] in known:
        return None
    return f"{what} has no field {rest[0]!r}"


__all__ = ["Fields", "field_problem", "result_fields", "turn_fields"]
