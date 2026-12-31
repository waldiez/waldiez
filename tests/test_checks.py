# SPDX-License-Identifier: Apache-2.0
"""Cross-references, scopes, context keys and cycles: what only the whole flow can tell."""

import pytest
from pydantic import JsonValue

import waldiez
from tests.conftest import append, messages, node, put
from waldiez.flow import FlowError
from waldiez.flow.model import JsonObject

TRANSITIONS = "conversations.review.routing.transitions"


def problems(flow: JsonObject) -> list[str]:
    try:
        _ = waldiez.load(flow)
    except FlowError as error:
        return messages(error)
    return []


def warnings(flow: JsonObject) -> list[str]:
    return [str(w) for w in waldiez.load(flow).warnings]


def add_transition(flow: JsonObject, when: JsonValue, then: JsonValue, **more: JsonValue) -> None:
    transitions = node(flow, TRANSITIONS)
    assert isinstance(transitions, list)
    transitions.append({"id": f"t{len(transitions)}", "when": when, "then": then, **more})


def inner(flow: JsonObject, **more: JsonValue) -> None:
    """Add a one-participant conversation `inner`, for calling as a sub-conversation."""
    put(
        flow,
        "conversations.inner",
        {"participants": ["critic"], "start": {"speaker": "critic", "message": "hi"}, **more},
    )


# ── references ────────────────────────────────────────────────────────────────


def test_unknown_ids_are_named_where_they_are(review: JsonObject) -> None:
    put(review, "participants.writer.model", "missing")
    put(review, "participants.writer.tools", ["nope"])
    append(review, "conversations.review.participants", "ghost")
    put(review, "agent.then", ["later"])
    assert problems(review) == [
        "/participants/writer/model: no model 'missing'",
        "/participants/writer/tools/0: no tool 'nope'",
        "/conversations/review/participants/2: no participant 'ghost'",
        "/agent/then/0: no conversation 'later'",
    ]


def test_function_participants_name_a_tool(review: JsonObject) -> None:
    put(review, "participants.step", {"kind": "function", "name": "step", "tool": "nothing"})
    append(review, "conversations.review.participants", "step")
    assert problems(review) == ["/participants/step/tool: no tool 'nothing'"]


def test_a_function_participant_calls_one_tool_of_an_mcp_server(review: JsonObject) -> None:
    put(
        review,
        "tools",
        {
            "all": {"kind": "mcp", "server": "kb"},
            "two": {"kind": "mcp", "server": "kb", "include": ["a", "b"]},
            "one": {"kind": "mcp", "server": "kb", "include": ["a"]},
        },
    )
    for tool in ("all", "two", "one"):
        put(review, f"participants.{tool}", {"kind": "function", "name": tool, "tool": tool})
        append(review, "conversations.review.participants", tool)
    why = (
        "is an MCP server: a function participant calls one tool, so its include names exactly one"
    )
    assert problems(review) == [
        f"/participants/all/tool: 'all' {why}",
        f"/participants/two/tool: 'two' {why}",
    ]


def test_speakers_and_targets_belong_to_their_conversation(support: JsonObject) -> None:
    put(support, "conversations.desk.start.speaker", "checker")
    put(
        support,
        "conversations.desk.routing.default",
        {"kind": "choose", "among": ["billing", "status"], "by": {"participant": "nobody"}},
    )
    put(
        support,
        "conversations.desk.routing.transitions.1.then",
        {"kind": "participant", "participant": "checker"},
    )
    put(support, "conversations.desk.result", {"from": "participant", "participant": "status"})
    assert problems(support) == [
        "/conversations/desk/start/speaker: 'checker' is not a participant of this conversation",
        (
            "/conversations/desk/routing/transitions/1/then/participant:"
            " 'checker' is not a participant of this conversation"
        ),
        (
            "/conversations/desk/routing/default/among/1:"
            " 'status' is not a participant of this conversation"
        ),
        "/conversations/desk/routing/default/by/participant: no participant 'nobody'",
        (
            "/conversations/desk/result/participant:"
            " 'status' is not a participant of this conversation"
        ),
    ]


def test_models_named_by_routing_and_summaries_exist(review: JsonObject) -> None:
    put(
        review,
        "conversations.review.routing.default",
        {"kind": "choose", "among": ["writer"], "by": {"model": "judge"}},
    )
    put(review, "conversations.review.result", {"from": "summary", "summary": {"model": "pen"}})
    assert problems(review) == [
        "/conversations/review/routing/default/by/model: no model 'judge'",
        "/conversations/review/result/summary/model: no model 'pen'",
    ]


def test_conditions_are_checked_inside_all_any_not(review: JsonObject) -> None:
    add_transition(
        review,
        when={
            "kind": "not",
            "condition": {
                "kind": "any",
                "of": [{"kind": "from", "participant": "x"}, {"kind": "tool_called", "tool": "y"}],
            },
        },
        then={"kind": "stay"},
    )
    assert problems(review) == [
        (
            "/conversations/review/routing/transitions/1/when/condition/of/0/participant:"
            " 'x' is not a participant of this conversation"
        ),
        "/conversations/review/routing/transitions/1/when/condition/of/1/tool: no tool 'y'",
    ]


def test_handoffs_name_existing_participants_and_not_themselves(review: JsonObject) -> None:
    put(review, "participants.writer.handoffs", {"to": ["writer", "editor"]})
    assert problems(review) == [
        "/participants/writer/handoffs/to/0: a participant cannot hand off to itself",
        "/participants/writer/handoffs/to/1: no participant 'editor'",
    ]


def test_transition_ids_are_unique_in_a_conversation(review: JsonObject) -> None:
    add_transition(review, when={"kind": "always"}, then={"kind": "stay"})
    put(review, f"{TRANSITIONS}.1.id", "approved")
    assert problems(review) == [
        "/conversations/review/routing/transitions/1/id: transition id 'approved' is used twice"
    ]


def test_a_conversation_runs_once_in_the_sequence(review: JsonObject) -> None:
    put(review, "agent.then", ["review"])
    assert problems(review) == [
        "/agent/then/0: 'review' is already in the sequence; each conversation runs once"
    ]


def test_a_missing_sub_conversation_is_named(review: JsonObject) -> None:
    add_transition(
        review, when={"kind": "always"}, then={"kind": "conversation", "conversation": "nowhere"}
    )
    assert problems(review) == [
        "/conversations/review/routing/transitions/1/then/conversation: no conversation 'nowhere'"
    ]


def test_sub_conversation_cycles_are_refused(review: JsonObject) -> None:
    inner(review, routing={"default": {"kind": "conversation", "conversation": "review"}})
    add_transition(
        review, when={"kind": "always"}, then={"kind": "conversation", "conversation": "inner"}
    )
    assert problems(review) == [
        (
            "/conversations/inner/routing: sub-conversations call each other in a cycle:"
            " review → inner → review"
        )
    ]


def test_a_conversation_calling_itself_is_a_cycle(review: JsonObject) -> None:
    inner(review)
    add_transition(
        review,
        when={"kind": "always"},
        then={
            "kind": "conversation",
            "conversation": "inner",
            "return_to": {"kind": "conversation", "conversation": "review"},
        },
    )
    assert problems(review) == [
        (
            "/conversations/review/routing:"
            " sub-conversations call each other in a cycle: review → review"
        )
    ]


def test_a_shared_sub_conversation_is_not_a_cycle(review: JsonObject) -> None:
    inner(review)
    put(
        review,
        "conversations.middle",
        {
            "participants": ["writer"],
            "start": {"speaker": "writer", "message": "hi"},
            "routing": {"default": {"kind": "conversation", "conversation": "inner"}},
        },
    )
    add_transition(
        review, when={"kind": "always"}, then={"kind": "conversation", "conversation": "middle"}
    )
    add_transition(
        review, when={"kind": "always"}, then={"kind": "conversation", "conversation": "inner"}
    )
    assert problems(review) == []


def test_unused_parts_are_warnings_not_errors(review: JsonObject) -> None:
    put(review, "participants.idle", {"kind": "llm", "name": "idle", "prompt": "-"})
    put(
        review,
        "conversations.spare",
        {"participants": ["critic"], "start": {"speaker": "critic", "message": "-"}},
    )
    assert warnings(review) == [
        "/conversations/spare: never runs: not in the sequence nor called",
        "/participants/idle: takes part in no conversation",
    ]


def test_a_coordinator_takes_part_without_speaking(review: JsonObject) -> None:
    put(review, "participants.chair", {"kind": "human", "name": "chair", "prompt": "{last.text}?"})
    put(
        review,
        "conversations.review.routing.default",
        {"kind": "choose", "among": ["writer", "critic"], "by": {"participant": "chair"}},
    )
    assert warnings(review) == []


# ── templates ─────────────────────────────────────────────────────────────────

WHERE = {
    "start": ("conversations.review.start.message", "/conversations/review/start/message"),
    "prompt": ("participants.writer.prompt", "/participants/writer/prompt"),
    "output": ("agent.output.text", "/agent/output/text"),
}


@pytest.mark.parametrize(
    ("where", "text", "message"),
    [
        (
            "start",
            "{inputs.text}",
            (
                "unknown name; templates know input, context, last, previous, results, result"
                " (a space inside the braces makes them text: { inputs.text })"
            ),
        ),
        ("start", "{last.text}", "no turn has been taken here yet"),
        ("start", "{result}", "{result} is the flow's result, only in agent.output"),
        ("start", "{previous}", "use {previous.result}"),
        ("start", "{results}", "use {results.<conversation>}"),
        ("start", "{results.review}", "'review' has not run yet when 'review' runs"),
        (
            "start",
            "{results.elsewhere}",
            "'elsewhere' is not a conversation in agent.entry / agent.then",
        ),
        ("prompt", "{last.body}", "use {last.text} or {last.speaker}"),
        ("prompt", "{context.mood}", "nothing in this conversation writes this key"),
        ("output", "{context.mood}", "context is only in reach inside a conversation"),
        ("output", "{last.text}", "no turn has been taken here yet"),
        ("output", "{result.text}", "the flow's result (of 'review') has no field 'text'"),
    ],
)
def test_template_names(review: JsonObject, where: str, text: str, message: str) -> None:
    path, pointer = WHERE[where]
    put(review, path, text)
    assert len(found := problems(review)) == 1
    assert found[0].startswith(f"{pointer}: {text}: {message}")


def test_literal_braces_are_text(review: JsonObject) -> None:
    put(review, "participants.writer.prompt", 'Reply as {"draft": "..."}; {Not A Name}; {}')
    assert problems(review) == []


def test_every_line_of_a_list_prompt_is_checked(review: JsonObject) -> None:
    put(review, "participants.writer.prompt", ["Be brief.", "Mood: {context.mood}"])
    assert len(found := problems(review)) == 1
    assert found[0].startswith("/participants/writer/prompt/1: {context.mood}:")


def test_the_whole_context_and_input_are_names(review: JsonObject) -> None:
    put(review, "participants.writer.prompt", "{context} {input}")
    assert problems(review) == []


def test_input_fields_are_checked_against_the_input_schema(review: JsonObject) -> None:
    put(
        review, "agent.input_schema", {"type": "object", "properties": {"body": {"type": "string"}}}
    )
    assert problems(review) == [
        (
            "/conversations/review/start/message:"
            " {input.text}: agent.input_schema has no property 'text'"
        ),
        "/agent/output/id: {input.id}: agent.input_schema has no property 'id'",
    ]


def test_a_prompt_is_checked_in_every_conversation_it_speaks_in(review: JsonObject) -> None:
    put(
        review,
        "conversations.again",
        {
            "participants": ["writer"],
            "start": {"speaker": "writer", "message": "{previous.result}"},
            "context": {"tone": "dry"},
        },
    )
    put(review, "agent.then", ["again"])
    put(review, "participants.writer.prompt", "Tone: {context.tone}")
    assert len(found := problems(review)) == 1
    assert found[0].startswith(
        "/participants/writer/prompt: {context.tone}: nothing in this conversation"
    )
    assert found[0].endswith("(in conversation 'review')")


def test_results_of_earlier_conversations_are_in_reach(review: JsonObject) -> None:
    put(
        review,
        "conversations.again",
        {
            "participants": ["writer"],
            "start": {"speaker": "writer", "message": "{results.review} / {previous.result}"},
        },
    )
    put(review, "agent.then", ["again"])
    put(review, "agent.output.first", "{results.review}")
    assert problems(review) == []


def test_templates_in_targets_and_summaries_are_checked(review: JsonObject) -> None:
    inner(review)
    put(
        review,
        "conversations.review.routing.default",
        {
            "kind": "conversation",
            "conversation": "inner",
            "message": "{context.a}",
            "return_to": {
                "kind": "conversation",
                "conversation": "inner",
                "message": "{context.b}",
            },
        },
    )
    add_transition(
        review,
        when={"kind": "always"},
        then={
            "kind": "choose",
            "among": ["writer"],
            "by": {"random": True},
            "prompt": "{context.c}",
        },
        set={"d": ["{context.e}"]},
    )
    put(
        review,
        "conversations.review.result",
        {"from": "summary", "summary": {"prompt": "{context.f}"}},
    )
    pointers = [p.split(":")[0] for p in problems(review)]
    assert pointers == [
        "/conversations/review/routing/transitions/1/set/d/0",
        "/conversations/review/routing/transitions/1/then/prompt",
        "/conversations/review/routing/default/message",
        "/conversations/review/routing/default/return_to/message",
        "/conversations/review/result/summary/prompt",
    ]


def test_function_args_are_templates(review: JsonObject) -> None:
    put(review, "tools", {"echo": {"kind": "registered", "name": "echo"}})
    put(
        review,
        "participants.step",
        {"kind": "function", "name": "step", "tool": "echo", "args": {"x": "{context.nope}"}},
    )
    append(review, "conversations.review.participants", "step")
    assert len(found := problems(review)) == 1
    assert found[0].startswith("/participants/step/args/x: {context.nope}:")


# ── context ───────────────────────────────────────────────────────────────────


def test_each_way_of_writing_context_makes_a_key_readable(review: JsonObject) -> None:
    put(review, "participants.critic.writes", "verdict")
    put(review, "conversations.review.context", {"round": 0, "limits": {"words": 300}})
    inner(review, max_turns=1)
    add_transition(
        review,
        when={"kind": "context_equals", "key": "verdict", "value": "ok"},
        then={"kind": "conversation", "conversation": "inner", "writes": "second"},
        set={"seen": "{last.speaker}"},
    )
    put(
        review,
        "participants.writer.prompt",
        "Round {context.round} of {context.limits.words}: {context.seen},"
        " {context.second}, {context.verdict}",
    )
    assert problems(review) == []


def test_initial_context_fields_are_known(review: JsonObject) -> None:
    put(review, "conversations.review.context", {"limits": {"words": 300}, "round": 0})
    put(review, "participants.writer.prompt", "{context.limits.lines} {context.round.x}")
    found = problems(review)
    assert [m.split(": ", 2)[-1].split(" (")[0] for m in found] == [
        "nothing that writes 'limits' has a field 'lines'",
        "nothing that writes 'round' has a field 'x'",
    ]


def test_response_schema_fields_are_checked(review: JsonObject) -> None:
    put(review, "participants.critic.writes", "verdict")
    put(
        review,
        "participants.critic.response_schema",
        {"type": "object", "properties": {"approved": {"type": "boolean"}}},
    )
    add_transition(
        review,
        when={"kind": "context_equals", "key": "verdict.approved", "value": True},
        then={"kind": "terminate"},
    )
    assert problems(review) == []
    put(review, f"{TRANSITIONS}.1.when.key", "verdict.aproved")
    assert problems(review) == [
        (
            "/conversations/review/routing/transitions/1/when/key:"
            " context 'verdict.aproved': nothing that writes 'verdict' has a field 'aproved'"
        )
    ]


def test_a_response_schema_without_properties_allows_any_path(review: JsonObject) -> None:
    put(review, "participants.critic.writes", "verdict")
    put(review, "participants.critic.response_schema", {"type": "object"})
    put(review, "participants.writer.prompt", "{context.verdict.anything}")
    assert problems(review) == []


def test_a_key_written_without_known_fields_allows_any_path(review: JsonObject) -> None:
    put(review, "participants.critic.writes", "verdict")
    put(review, "participants.critic.response_schema", {"type": "object"})  # no properties
    add_transition(
        review,
        when={"kind": "context_equals", "key": "verdict.anything", "value": 1},
        then={"kind": "terminate"},
    )
    assert problems(review) == []


def test_context_is_per_conversation(review: JsonObject) -> None:
    inner(review)
    put(review, "conversations.inner.start.message", "{context.verdict}")
    put(review, "participants.writer.writes", "verdict")
    add_transition(
        review, when={"kind": "always"}, then={"kind": "conversation", "conversation": "inner"}
    )
    assert len(found := problems(review)) == 1
    assert found[0].startswith("/conversations/inner/start/message: {context.verdict}: nothing")


# ── where a run is in the sequence ────────────────────────────────────────────


def test_the_entry_conversation_has_no_previous_result(review: JsonObject) -> None:
    put(review, "conversations.review.start.message", "{previous.result}")
    assert len(found := problems(review)) == 1
    assert found[0].startswith(
        "/conversations/review/start/message: {previous.result}: the entry conversation"
    )


def test_results_in_a_sub_conversation_are_judged_by_its_callers(review: JsonObject) -> None:
    inner(review)
    put(review, "conversations.inner.start.message", "{results.review}")
    add_transition(
        review, when={"kind": "always"}, then={"kind": "conversation", "conversation": "inner"}
    )
    assert len(found := problems(review)) == 1  # inner runs inside review: not done yet
    assert "'review' has not run yet when 'inner' runs" in found[0]
    put(
        review,
        "conversations.later",
        {
            "participants": ["writer"],
            "start": {"speaker": "writer", "message": "{previous.result}"},
            "routing": {"default": {"kind": "conversation", "conversation": "deep"}},
        },
    )
    put(
        review,
        "conversations.deep",
        {
            "participants": ["critic"],
            "start": {"speaker": "critic", "message": "{results.review} {previous.result}"},
        },
    )
    put(review, "agent.then", ["later"])
    put(review, "conversations.inner.start.message", "hi")
    assert problems(review) == []  # deep runs under later, after review


# ── models and embedded schemas ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    ["agent.input_schema", "agent.output_schema", "participants.writer.response_schema"],
)
def test_embedded_schemas_must_be_json_schemas(review: JsonObject, path: str) -> None:
    put(review, path, {"type": "object", "required": 5})
    assert len(found := problems(review)) == 1
    assert found[0].startswith(
        f"/{path.replace('.', '/')}: not a valid JSON Schema: 5 is not of type 'array'"
    )


def test_a_structured_reply_does_not_hand_off(review: JsonObject) -> None:
    put(review, "participants.critic.response_schema", {"type": "object"})
    put(review, "participants.critic.handoffs", {"finish": True})
    assert problems(review) == [
        (
            "/participants/critic/handoffs: a participant with a response_schema does not hand"
            " off or finish; route on its reply with transitions (context_equals) instead"
        )
    ]


def test_a_model_name_on_the_system_provider_is_ignored_with_a_warning(review: JsonObject) -> None:
    put(review, "models.default.model", "gpt-5")
    assert warnings(review) == [
        (
            "/models/default/model: ignored: the system provider runs whatever model wactorz is"
            " configured with"
        )
    ]


def test_last_in_the_openers_prompt_is_a_warning_its_first_turn_renders_empty(
    review: JsonObject,
) -> None:
    put(review, "participants.writer.prompt", "Revise after {last.speaker}: {last.text}")
    put(review, "participants.critic.prompt", "Review what {last.speaker} wrote.")
    assert problems(review) == []  # in reach on the writer's later turns
    opening = "empty on writer's first turn, which opens conversation 'review'"
    assert warnings(review) == [
        f"/participants/writer/prompt: {{last.speaker}}: {opening}",
        f"/participants/writer/prompt: {{last.text}}: {opening}",
    ]
