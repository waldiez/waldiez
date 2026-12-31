# SPDX-License-Identifier: Apache-2.0
"""The checks a JSON Schema cannot make: that a flow's parts refer to each other.

The schema checks each object's shape on its own. This pass checks the flow
as a whole: every id it names exists; speakers, routed participants and
choices belong to their conversation; sub-conversations do not call each
other in a cycle; every template names something that exists where it is
rendered, and every context key read is one the conversation starts with or
something in it writes.

Every problem is collected, each with the JSON pointer of where it is.
"""

from collections.abc import Callable, Container, Iterator
from dataclasses import dataclass, field
from functools import cached_property

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import JsonValue

from .data_path import schema_refusals
from .errors import Problem, pointer
from .fields import Fields, field_problem, result_fields, turn_fields
from .model import (
    AllAny,
    ByModel,
    ByParticipant,
    Choose,
    Condition,
    ContextEquals,
    Conversation,
    Flow,
    From,
    FunctionParticipant,
    HumanParticipant,
    JsonObject,
    LlmParticipant,
    McpTool,
    Not,
    Participant,
    Target,
    TextEquals,
    ToConversation,
    ToolCalled,
    ToParticipant,
)
from .replies import reply_problems
from .schedules import schedule_problems
from .schemas import ref_problems
from .templates import leaves, placeholders
from .texts import bare
from .topics import topic_problems

#: The names a template may start with.
ROOTS = ("input", "context", "last", "previous", "results", "result")

#: For each context key a conversation can hold, the field names known for each
#: of its writers; None for a writer whose value may have any fields.
Writers = dict[str, list[Fields]]


@dataclass(frozen=True)
class Scope:
    """What a template can see where it is rendered."""

    #: The conversation whose context and turns are in reach; None outside one.
    conversation: str | None
    #: Whether a turn has been taken (``{last.*}``).
    last: bool
    #: Whether this is the flow's output (``{result}``).
    result: bool = False


@dataclass
class _Checker:
    flow: Flow
    problems: list[Problem] = field(default_factory=list[Problem])
    #: Each conversation's `context_writers`, once worked out.
    writers: dict[str, Writers] = field(default_factory=dict[str, Writers])

    def error(self, pointer: str, message: str) -> None:
        self.problems.append(Problem(pointer, message))

    def warn(self, pointer: str, message: str) -> None:
        self.problems.append(Problem(pointer, message, "warning"))

    def run(self) -> list[Problem]:
        for pid, part in self.flow.participants.items():
            self.check_participant(pid, part)
        for cid, conv in self.flow.conversations.items():
            self.check_conversation(cid, conv)
        self.check_cycles()
        self.check_sequence()
        self.check_models()
        self.check_schedule()
        self.problems += topic_problems(self.flow.agent)
        self.check_schemas()
        self.check_templates()
        self.check_unused()
        return self.problems

    # ── references ────────────────────────────────────────────────────────────

    def need(self, at: str, ref: str | None, among: Container[str], what: str) -> None:
        """An error at ``at`` unless ``ref`` (when given) is one of ``among``."""
        if ref is not None and ref not in among:
            self.error(at, f"no {what} {ref!r}")

    def member(self, at: str, pid: str | None, members: set[str]) -> None:
        """An error at ``at`` unless ``pid`` (when given) is in the conversation."""
        if pid is not None and pid not in members:
            self.error(at, f"{pid!r} is not a participant of this conversation")

    def check_participant(self, pid: str, part: Participant) -> None:
        at = f"/participants/{pid}"
        models, tools = self.flow.models, self.flow.tools
        if isinstance(part, LlmParticipant):
            prompt = part.prompt if isinstance(part.prompt, str) else "".join(part.prompt)
            if prompt.strip() == "":
                self.warn(f"{at}/prompt", "an empty prompt: the model is told nothing of its part")
            self.need(f"{at}/model", part.model, models, "model")
            for i, tool in enumerate(part.tools):
                self.need(f"{at}/tools/{i}", tool, tools, "tool")
            if part.response_schema is not None and part.handoffs is not None:
                # A turn that hands off or finishes need not reply, so it may have no object.
                self.error(
                    f"{at}/handoffs",
                    "a participant with a response_schema does not hand off or finish;"
                    " route on its reply with transitions (context_equals) instead",
                )
        elif isinstance(part, FunctionParticipant):
            self.need(f"{at}/tool", part.tool, tools, "tool")
            tool = tools.get(part.tool)
            if isinstance(tool, McpTool) and (tool.include is None or len(tool.include) != 1):
                self.error(
                    f"{at}/tool",
                    f"{part.tool!r} is an MCP server: a function participant calls one tool,"
                    " so its include names exactly one",
                )
        if isinstance(part, LlmParticipant | HumanParticipant) and part.handoffs is not None:
            for i, to in enumerate(part.handoffs.to):
                if to == pid:
                    self.error(f"{at}/handoffs/to/{i}", "a participant cannot hand off to itself")
                else:
                    self.need(f"{at}/handoffs/to/{i}", to, self.flow.participants, "participant")
                    self.warn_apart(f"{at}/handoffs/to/{i}", pid, to)

    def warn_apart(self, at: str, pid: str, to: str) -> None:
        """Warn of a handoff to one who is in none of the conversations ``pid`` takes part in."""
        shared = [c.participants for c in self.flow.conversations.values() if pid in c.participants]
        if to in self.flow.participants and shared != [] and not any(to in c for c in shared):
            self.warn(at, f"never offered: {to!r} is in no conversation with {pid!r}")

    def check_conversation(self, cid: str, conv: Conversation) -> None:
        at = f"/conversations/{cid}"
        members = set(conv.participants)
        for i, pid in enumerate(conv.participants):
            self.need(f"{at}/participants/{i}", pid, self.flow.participants, "participant")
        self.member(f"{at}/start/speaker", conv.start.speaker, members)
        seen: set[str] = set()
        for i, tr in enumerate(conv.routing.transitions):
            here = f"{at}/routing/transitions/{i}"
            if tr.id in seen:
                self.error(f"{here}/id", f"transition id {tr.id!r} is used twice")
            seen.add(tr.id)
            self.check_condition(f"{here}/when", tr.when, cid, members)
            self.check_target(f"{here}/then", tr.then, members)
        if conv.routing.default is not None:
            self.check_target(f"{at}/routing/default", conv.routing.default, members)
        if conv.result.source == "participant":
            self.member(f"{at}/result/participant", conv.result.participant, members)
        if conv.result.summary is not None:
            self.need(
                f"{at}/result/summary/model",
                conv.result.summary.model,
                self.flow.models,
                "model",
            )

    def check_condition(self, at: str, cond: Condition, cid: str, members: set[str]) -> None:
        if isinstance(cond, From):
            self.member(f"{at}/participant", cond.participant, members)
        elif isinstance(cond, ToolCalled):
            self.need(f"{at}/tool", cond.tool, self.flow.tools, "tool")
        elif isinstance(cond, ContextEquals):
            message = self.context_problem(cid, cond.key.split("."))
            if message is not None:
                self.error(f"{at}/key", f"context {cond.key!r}: {message}")
        elif isinstance(cond, TextEquals):
            if bare(cond.text) == "":
                self.error(
                    f"{at}/text",
                    "only whitespace and punctuation, which text_equals leaves out: it would"
                    " hold only on a turn that says nothing",
                )
        elif isinstance(cond, AllAny):
            for i, sub in enumerate(cond.of):
                self.check_condition(f"{at}/of/{i}", sub, cid, members)
        elif isinstance(cond, Not):
            self.check_condition(f"{at}/condition", cond.condition, cid, members)

    def check_target(self, at: str, tgt: Target, members: set[str]) -> None:
        if isinstance(tgt, ToParticipant):
            self.member(f"{at}/participant", tgt.participant, members)
        elif isinstance(tgt, Choose):
            for i, pid in enumerate(tgt.among):
                self.member(f"{at}/among/{i}", pid, members)
            if isinstance(tgt.by, ByModel):
                self.need(f"{at}/by/model", tgt.by.model, self.flow.models, "model")
            elif isinstance(tgt.by, ByParticipant):
                self.need(
                    f"{at}/by/participant",
                    tgt.by.participant,
                    self.flow.participants,
                    "participant",
                )
        elif isinstance(tgt, ToConversation):
            self.need(
                f"{at}/conversation",
                tgt.conversation,
                self.flow.conversations,
                "conversation",
            )
            if tgt.return_to is not None:
                self.check_target(f"{at}/return_to", tgt.return_to, members)

    def check_cycles(self) -> None:
        calls = {
            cid: sorted({c for c in _called(conv) if c in self.flow.conversations})
            for cid, conv in self.flow.conversations.items()
        }
        done: set[str] = set()
        for cid in calls:
            if cid in done:
                continue
            # Each conversation is explored once, so each cycle is found once.
            for cycle in _cycles(cid, calls, [cid], done):
                self.error(
                    f"/conversations/{cycle[-2]}/routing",
                    "sub-conversations call each other in a cycle: " + " → ".join(cycle),
                )

    def check_sequence(self) -> None:
        agent = self.flow.agent
        places = [
            ("/agent/entry", agent.entry),
            *((f"/agent/then/{i}", c) for i, c in enumerate(agent.then)),
        ]
        seen: set[str] = set()
        for at, cid in places:
            if cid in seen:
                self.error(at, f"{cid!r} is already in the sequence; each conversation runs once")
            else:
                self.need(at, cid, self.flow.conversations, "conversation")
                calling = [
                    repr(c) for c, conv in self.flow.conversations.items() if cid in _called(conv)
                ]
                if calling != []:
                    self.warn(
                        at, f"runs twice: called by {', '.join(calling)}, and in the sequence"
                    )
            seen.add(cid)

    # ── templates ─────────────────────────────────────────────────────────────

    def check_templates(self) -> None:
        for cid, conv in self.flow.conversations.items():
            for at, text, last in _conversation_texts(cid, conv):
                self.check_text(at, text, Scope(cid, last=last))
        for pid, part in self.flow.participants.items():
            texts = list(_participant_texts(pid, part))
            for cid in self.conversations_of(pid):
                opens = self.flow.conversations[cid].start.speaker == pid
                for at, text in texts:
                    self.check_text(at, text, Scope(cid, last=True), where=cid)
                    if opens:
                        self.warn_opening(at, text, pid, cid)
        for at, text in leaves(self.flow.agent.output_template, "/agent/output"):
            self.check_text(at, text, Scope(None, last=False, result=True))

    def check_text(self, at: str, text: str, scope: Scope, where: str | None = None) -> None:
        suffix = "" if where is None else f" (in conversation {where!r})"
        for parts in placeholders(text):
            judge = self.judges.get(parts[0])
            message = (
                judge(parts[1:], scope)
                if judge is not None
                else f"unknown name; templates know {', '.join(ROOTS)}"
                f" (a space inside the braces makes them text: {{ {'.'.join(parts)} }})"
            )
            if message is not None:
                self.error(at, f"{{{'.'.join(parts)}}}: {message}{suffix}")

    def warn_opening(self, at: str, text: str, pid: str, cid: str) -> None:
        """Warn of ``{last.*}`` in the prompt of the participant who opens ``cid``.

        It is in reach on that participant's later turns, so it is not an
        error; on the first, no turn has been taken and it renders empty.
        """
        for parts in placeholders(text):
            if parts[0] == "last":
                self.warn(
                    at,
                    f"{{{'.'.join(parts)}}}: empty on {pid}'s first turn,"
                    f" which opens conversation {cid!r}",
                )

    @property
    def judges(self) -> dict[str, Callable[[list[str], Scope], str | None]]:
        """For each template root, what is wrong with a name under it (None: nothing)."""
        return {
            "input": self.input_problem,
            "context": self.context_name_problem,
            "last": _last_problem,
            "previous": self.previous_problem,
            "results": self.results_problem,
            "result": self.result_problem,
        }

    def input_problem(self, rest: list[str], _scope: Scope) -> str | None:
        schema = self.flow.agent.input_schema
        props = None if schema is None else schema.get("properties")
        if rest != [] and isinstance(props, dict) and rest[0] not in props:
            return f"agent.input_schema has no property {rest[0]!r}"
        return None

    def context_name_problem(self, rest: list[str], scope: Scope) -> str | None:
        if scope.conversation is None:
            return "context is only in reach inside a conversation"
        return self.context_problem(scope.conversation, rest) if rest != [] else None

    def previous_problem(self, rest: list[str], scope: Scope) -> str | None:
        if rest[:1] != ["result"]:
            return "use {previous.result}"
        sequence = self.flow.agent.sequence
        here = scope.conversation
        runs_at = {len(sequence)} if here is None else self.positions.get(here, set())
        if 0 in runs_at:
            return "the entry conversation has no previous result"
        for before in sorted({sequence[i - 1] for i in runs_at}):
            problem = field_problem(f"the result of {before!r}", rest[1:], self.result_of(before))
            if problem is not None:
                return problem
        return None

    def results_problem(self, rest: list[str], scope: Scope) -> str | None:
        if rest == []:
            return "use {results.<conversation>}"
        sequence = self.flow.agent.sequence
        if rest[0] not in sequence:
            return f"{rest[0]!r} is not a conversation in agent.entry / agent.then"
        here = scope.conversation
        runs_at = set[int]() if here is None else self.positions.get(here, set())
        if runs_at != set() and sequence.index(rest[0]) >= min(runs_at):
            return f"{rest[0]!r} has not run yet when {here!r} runs"
        return field_problem(f"the result of {rest[0]!r}", rest[1:], self.result_of(rest[0]))

    def result_problem(self, rest: list[str], scope: Scope) -> str | None:
        if not scope.result:
            return "{result} is the flow's result, only in agent.output"
        last = self.flow.agent.sequence[-1]
        return field_problem(f"the flow's result (of {last!r})", rest, self.result_of(last))

    def result_of(self, cid: str) -> Fields:
        """The fields of ``cid``'s result; None for a conversation that is not there."""
        return result_fields(self.flow, cid) if cid in self.flow.conversations else None

    @cached_property
    def positions(self) -> dict[str, set[int]]:
        """For each conversation, the places in the sequence it can run under.

        A conversation of the sequence runs at its own place; a sub-conversation
        at every place of every conversation that calls it, however deep.
        """
        found: dict[str, set[int]] = {cid: set() for cid in self.flow.conversations}
        for index, cid in enumerate(self.flow.agent.sequence):
            found.setdefault(cid, set()).add(index)
        changed = True
        while changed:
            changed = False
            for cid, conv in self.flow.conversations.items():
                for callee in _called(conv):
                    if callee in found and not found[cid] <= found[callee]:
                        found[callee] |= found[cid]
                        changed = True
        return found

    # ── models and embedded schemas ───────────────────────────────────────────

    def check_models(self) -> None:
        for mid, model in self.flow.models.items():
            if model.provider == "system" and model.model is not None:
                self.warn(
                    f"/models/{mid}/model",
                    "ignored: the system provider runs whatever model wactorz is configured with",
                )

    def check_schedule(self) -> None:
        """The schedule itself, and the input each of its runs is given."""
        agent = self.flow.agent
        if agent.schedule is None:
            if agent.schedule_input is not None:
                self.warn("/agent/schedule_input", "ignored: the agent has no schedule")
            return
        self.problems += schedule_problems("/agent/schedule", agent.schedule)
        if agent.input_schema is None:
            return
        given: JsonObject = {} if agent.schedule_input is None else agent.schedule_input
        at = "/agent/schedule_input" if agent.schedule_input is not None else "/agent/schedule"
        try:
            Draft202012Validator.check_schema(agent.input_schema)
        except SchemaError:  # said where the schema is (`check_schemas`)
            return
        if ref_problems(agent.input_schema) != []:
            return
        if next(schema_refusals(agent.input_schema), None) is not None:
            # A flow is checked as it is opened, whoever wrote it: that may not go on for ever.
            self.warn(
                at,
                "not checked against input_schema, which can take time without bound to match:"
                " a run whose input breaks it is refused as it starts",
            )
            return
        errors = reply_problems(agent.input_schema, given)
        if errors != []:
            self.error(at, "a scheduled run's input breaks input_schema: " + "; ".join(errors))

    def check_schemas(self) -> None:
        for at, schema in self.flow.schemas():
            self.check_schema(at, schema)

    def check_schema(self, at: str, schema: JsonObject) -> None:
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as problem:
            self.error(at, f"not a valid JSON Schema: {problem.message}")
            return
        for parts, why in ref_problems(schema):
            self.error(at + pointer(parts), why)

    # ── context ───────────────────────────────────────────────────────────────

    def context_problem(self, cid: str, parts: list[str]) -> str | None:
        key, rest = parts[0], parts[1:]
        if cid not in self.writers:  # asked again for every template that reads one
            self.writers[cid] = self.context_writers(self.flow.conversations[cid])
        writers = self.writers[cid]
        if key not in writers:
            return (
                "nothing in this conversation writes this key"
                " (its initial context, a participant's writes, a transition's set,"
                " or a conversation target's writes)"
            )
        known = writers[key]
        if (
            rest != []
            and None not in known
            and not any(rest[0] in f for f in known if f is not None)
        ):
            return f"nothing that writes {key!r} has a field {rest[0]!r}"
        return None

    def context_writers(self, conv: Conversation) -> Writers:
        """Each key a run of ``conv`` can hold, with the field names known for it."""
        writers: Writers = {}
        for key, value in conv.context.items():
            writers.setdefault(key, []).append(
                frozenset(value) if isinstance(value, dict) else frozenset()
            )
        for pid in conv.participants:
            part = self.flow.participants.get(pid)
            if part is not None and part.writes is not None:
                writers.setdefault(part.writes, []).append(turn_fields(part))
        for tr in conv.routing.transitions:
            for key in {} if tr.set is None else tr.set:
                writers.setdefault(key, []).append(None)
        for tgt in _targets(conv):
            if isinstance(tgt, ToConversation) and tgt.writes is not None:
                writers.setdefault(tgt.writes, []).append(self.result_of(tgt.conversation))
        return writers

    # ── what is never used ────────────────────────────────────────────────────

    def conversations_of(self, pid: str) -> list[str]:
        """The conversations a participant speaks in, or picks the speaker for."""
        return [
            cid
            for cid, conv in self.flow.conversations.items()
            if pid in conv.participants or pid in _coordinators(conv)
        ]

    def check_unused(self) -> None:
        reachable = set(self.flow.agent.sequence)
        frontier = list(reachable)
        while frontier != []:
            conv = self.flow.conversations.get(frontier.pop())
            for callee in () if conv is None else _called(conv):
                if callee not in reachable:
                    reachable.add(callee)
                    frontier.append(callee)
        for cid in self.flow.conversations:
            if cid not in reachable:
                self.warn(f"/conversations/{cid}", "never runs: not in the sequence nor called")
        for pid in self.flow.participants:
            if self.conversations_of(pid) == []:
                self.warn(f"/participants/{pid}", "takes part in no conversation")


def _last_problem(rest: list[str], scope: Scope) -> str | None:
    if not scope.last:
        return "no turn has been taken here yet"
    return None if rest in (["text"], ["speaker"]) else "use {last.text} or {last.speaker}"


def _cycles(
    cid: str, calls: dict[str, list[str]], trail: list[str], done: set[str]
) -> Iterator[list[str]]:
    """Each cycle reachable from ``cid`` along ``trail``, as the ids around it."""
    for callee in calls[cid]:
        if callee in trail:
            yield [*trail[trail.index(callee) :], callee]
        elif callee not in done:
            yield from _cycles(callee, calls, [*trail, callee], done)
    done.add(cid)


def _targets(conv: Conversation) -> Iterator[Target]:
    """Every target in a conversation's routing, nested ones included."""
    for _at, tgt in conv.targets():
        yield tgt


def _called(conv: Conversation) -> Iterator[str]:
    for tgt in _targets(conv):
        if isinstance(tgt, ToConversation):
            yield tgt.conversation


def _coordinators(conv: Conversation) -> set[str]:
    return {
        tgt.by.participant
        for tgt in _targets(conv)
        if isinstance(tgt, Choose) and isinstance(tgt.by, ByParticipant)
    }


def _conversation_texts(cid: str, conv: Conversation) -> Iterator[tuple[str, str, bool]]:
    """Every template a conversation holds: pointer, text, whether a turn was taken."""
    at = f"/conversations/{cid}"
    yield f"{at}/start/message", conv.start.message, False
    for i, tr in enumerate(conv.routing.transitions):
        here = f"{at}/routing/transitions/{i}"
        sets: JsonValue = {} if tr.set is None else dict(tr.set)
        for ptr, text in leaves(sets, f"{here}/set"):
            yield ptr, text, True
        for ptr, text in _target_texts(tr.then, f"{here}/then"):
            yield ptr, text, True
    if conv.routing.default is not None:
        for ptr, text in _target_texts(conv.routing.default, f"{at}/routing/default"):
            yield ptr, text, True
    summary = conv.result.summary
    if summary is not None and summary.prompt is not None:
        yield f"{at}/result/summary/prompt", summary.prompt, True


def _target_texts(tgt: Target, at: str) -> Iterator[tuple[str, str]]:
    if isinstance(tgt, Choose) and tgt.prompt is not None:
        yield f"{at}/prompt", tgt.prompt
    if isinstance(tgt, ToConversation):
        if tgt.message is not None:
            yield f"{at}/message", tgt.message
        if tgt.return_to is not None:
            yield from _target_texts(tgt.return_to, f"{at}/return_to")


def _participant_texts(pid: str, part: Participant) -> Iterator[tuple[str, str]]:
    at = f"/participants/{pid}"
    if isinstance(part, LlmParticipant):
        prompt: JsonValue = (
            part.prompt if isinstance(part.prompt, str) else list[JsonValue](part.prompt)
        )
        yield from leaves(prompt, f"{at}/prompt")
    elif isinstance(part, HumanParticipant) and part.prompt is not None:
        yield f"{at}/prompt", part.prompt
    elif isinstance(part, FunctionParticipant):
        yield from leaves(part.call_args, f"{at}/args")


def check(flow: Flow) -> list[Problem]:
    """Every cross-reference problem in ``flow``, errors and warnings."""
    return _Checker(flow).run()


__all__ = ["ROOTS", "Scope", "check"]
