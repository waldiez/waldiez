/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Changes to a flow larger than one field: adding a participant or a
 * conversation, putting a participant in a conversation or taking it out, and
 * deleting either (decisions.md, deleting in the editor: what is deleted goes
 * with its own memberships and its places on the canvas; every other reference
 * to it stays, for the problems panel to point at). Each is pure, from one
 * document to the next, and one step to undo.
 */
import type { Id, JsonObject, JsonValue } from "../flow";
import { getIn, isObject, setIn, stringsAt, type Path } from "./doc";
import type { Selection } from "./selection";

/** What a change made: the document, and what to select in it. */
export interface Changed {
    readonly doc: JsonObject;
    readonly selection: Selection;
}

/** The kinds of participant the editor can add: every kind the format has. */
export type NewKind = "llm" | "human" | "function" | "agent";

/** Every kind of participant, in the order the Library offers them. */
export const NEW_KINDS: readonly NewKind[] = ["llm", "human", "function", "agent"];

/** The first of ``base``-1, ``base``-2… that is not a key of the object at ``path``. */
export function freeId(doc: JsonObject, path: Path, base: string): Id {
    const taken = keysAt(doc, path);
    let n = 1;
    while (taken.includes(`${base}-${String(n)}`)) {
        n += 1;
    }
    return `${base}-${String(n)}`;
}

function keysAt(doc: JsonObject, path: Path): readonly string[] {
    const value = getIn(doc, path);
    return isObject(value) ? Object.keys(value) : [];
}

function listAt(doc: JsonObject, path: Path): readonly JsonValue[] {
    const value = getIn(doc, path);
    return Array.isArray(value) ? (value as readonly JsonValue[]) : [];
}

/** Why a participant of ``kind`` cannot be added to ``doc``: a function, to a flow with no tool to call. */
export function cannotAddKind(doc: JsonObject, kind: NewKind): string | undefined {
    return kind === "function" && keysAt(doc, ["tools"]).length === 0
        ? "A function calls one of the flow's tools: add a tool first."
        : undefined;
}

/**
 * A new participant of ``kind``, named for its id, with what it needs left to
 * fill, for the problem list to say so: an llm's prompt, an agent's actor. A
 * function calls the flow's first tool (with none, `cannotAddKind`, it would have one to pick).
 */
function fresh(doc: JsonObject, kind: NewKind, id: Id): JsonObject {
    switch (kind) {
        case "llm":
            return { kind, name: id, prompt: "" };
        case "function": {
            const [tool] = keysAt(doc, ["tools"]);
            return tool === undefined ? { kind, name: id } : { kind, name: id, tool };
        }
        case "human":
        case "agent":
            return { kind, name: id };
    }
}

/** A new participant, in ``conversation`` when one is given; it is selected. Check `cannotAddKind` first. */
export function addParticipant(doc: JsonObject, kind: NewKind, conversation?: Id): Changed {
    const id = freeId(doc, ["participants"], kind);
    const added = setIn(doc, ["participants", id], fresh(doc, kind, id));
    return {
        doc: conversation === undefined ? added : join(added, id, conversation),
        selection: { kind: "participant", id, ...(conversation === undefined ? {} : { conversation }) },
    };
}

/** What a conversation a run starts with starts from, unless it says otherwise: the run's input. */
export const FIRST_MESSAGE = "{input}";
/** What one run after another starts from: what the one before it ended with. */
export const NEXT_MESSAGE = "{previous.result}";

/**
 * A new conversation (decisions.md, a new conversation), taking turns (round
 * robin, as a new flow's does) for at most 10. Its participant, who starts it,
 * is the first one in no conversation, or else a new llm. It is the one a run
 * starts with when the flow has none (given the run's input), else run last,
 * at the end of `agent.then` (given the result of the one before). It is selected.
 */
export function addConversation(doc: JsonObject): Changed {
    const cid = freeId(doc, ["conversations"], "conversation");
    const idle = keysAt(doc, ["participants"]).find(pid => !inAnyConversation(doc, pid));
    const pid = idle ?? freeId(doc, ["participants"], "llm");
    const conversation = {
        participants: [pid],
        start: { speaker: pid, message: startsFrom(doc) },
        routing: { default: { kind: "round_robin" } },
        max_turns: 10,
    };
    const next = idle === undefined ? setIn(doc, ["participants", pid], fresh(doc, "llm", pid)) : doc;
    return {
        doc: runLast(setIn(next, ["conversations", cid], conversation), cid),
        selection: { kind: "conversation", id: cid },
    };
}

/** Whether a run of ``doc`` starts with none of its conversations yet (no entry, or one that is gone). */
function startsWithNone(doc: JsonObject): boolean {
    const entry = getIn(doc, ["agent", "entry"]);
    return typeof entry !== "string" || getIn(doc, ["conversations", entry]) === undefined;
}

/** What a conversation run last in ``doc`` starts from: the run's input when it is the first, else the result before it. */
export function startsFrom(doc: JsonObject): string {
    return startsWithNone(doc) ? FIRST_MESSAGE : NEXT_MESSAGE;
}

/** ``cid`` run last: the one a run starts with when there is none, else at the end of `agent.then`. */
export function runLast(doc: JsonObject, cid: Id): JsonObject {
    return startsWithNone(doc)
        ? setIn(doc, ["agent", "entry"], cid)
        : setIn(doc, ["agent", "then"], [...listAt(doc, ["agent", "then"]), cid]);
}

/**
 * ``cid`` the conversation a run starts with: out of `agent.then` if it was
 * there, and given the run's input when it was waiting for a result before it.
 */
export function startWith(doc: JsonObject, cid: Id): Changed {
    return { doc: afterNone(setIn(doc, ["agent", "entry"], cid), cid), selection: { kind: "flow" } };
}

/** ``cid`` run after no other: out of `agent.then`, and given the run's input if it waited for a result. */
function afterNone(doc: JsonObject, cid: Id): JsonObject {
    const then = listAt(doc, ["agent", "then"]).filter(c => c !== cid);
    const next = setIn(doc, ["agent", "then"], then.length === 0 ? undefined : then);
    const message = ["conversations", cid, "start", "message"];
    return getIn(next, message) === NEXT_MESSAGE ? setIn(next, message, FIRST_MESSAGE) : next;
}

/**
 * ``doc``, edited from ``before``, with each conversation the edit made a routing target taken
 * out of `agent.then`: called, it would run twice. One called already is left where the reader
 * has put it, for the checks to warn of.
 */
export function calledOnly(before: JsonObject, doc: JsonObject): JsonObject {
    const already = calledIn(before["conversations"]);
    const called = calledIn(doc["conversations"]);
    return stringsAt(doc, ["agent", "then"])
        .filter(cid => called.has(cid) && !already.has(cid))
        .reduce(afterNone, doc);
}

/** The conversations ``value``'s targets call, however deep (`return_to`); it may be wrong, mid-edit. */
function calledIn(value: JsonValue | undefined): ReadonlySet<Id> {
    if (typeof value !== "object" || value === null) {
        return new Set();
    }
    const found = new Set(Object.values(value).flatMap(inner => [...calledIn(inner)]));
    if (isObject(value) && value["kind"] === "conversation" && typeof value["conversation"] === "string") {
        found.add(value["conversation"]);
    }
    return found;
}

/** Whether ``pid`` is in any of the conversations of ``doc``. */
export function inAnyConversation(doc: JsonObject, pid: Id): boolean {
    return keysAt(doc, ["conversations"]).some(cid =>
        listAt(doc, ["conversations", cid, "participants"]).includes(pid),
    );
}

/**
 * A copy of ``pid``: everything it says (prompt, description, model, tools,
 * writes…) and how it looks, under a new id (``<id>-2``, ``-3``…) and its name
 * marked as a copy. It joins ``conversation`` when one is given (the frame it
 * was picked in), else none, and is selected.
 */
export function duplicateParticipant(doc: JsonObject, pid: Id, conversation?: Id): Changed {
    const original = getIn(doc, ["participants", pid]);
    const taken = keysAt(doc, ["participants"]);
    let n = 2;
    while (taken.includes(`${pid}-${String(n)}`)) {
        n += 1;
    }
    const id = `${pid}-${String(n)}`;
    const copy: JsonObject = isObject(original) ? { ...original } : {};
    const name = typeof copy["name"] === "string" && copy["name"] !== "" ? copy["name"] : pid;
    let next = setIn(doc, ["participants", id], { ...copy, name: `${name} (copy)` });
    const look = getIn(doc, ["ui", "participants", pid]);
    if (look !== undefined) {
        next = setIn(next, ["ui", "participants", id], look);
    }
    return {
        doc: conversation === undefined ? next : join(next, id, conversation),
        selection: { kind: "participant", id, ...(conversation === undefined ? {} : { conversation }) },
    };
}

/** ``pid`` in ``cid``, last of its participants (as it was, when it is in it already). */
export function join(doc: JsonObject, pid: Id, cid: Id): JsonObject {
    const members = listAt(doc, ["conversations", cid, "participants"]);
    return members.includes(pid)
        ? doc
        : setIn(doc, ["conversations", cid, "participants"], [...members, pid]);
}

/** ``pid`` out of ``cid``, and its place in that frame forgotten. */
export function leave(doc: JsonObject, pid: Id, cid: Id): JsonObject {
    const members = listAt(doc, ["conversations", cid, "participants"]).filter(m => m !== pid);
    const out = setIn(doc, ["conversations", cid, "participants"], members);
    return forget(out, ["ui", "conversations", cid, "nodes", pid]);
}

/** ``pid`` deleted, out of every conversation, its look and places forgotten. */
export function deleteParticipant(doc: JsonObject, pid: Id): Changed {
    let next = setIn(doc, ["participants", pid], undefined);
    for (const cid of keysAt(next, ["conversations"])) {
        if (listAt(next, ["conversations", cid, "participants"]).includes(pid)) {
            next = leave(next, pid, cid);
        }
    }
    next = forget(next, ["ui", "participants", pid]);
    return { doc: next, selection: { kind: "flow" } };
}

/**
 * ``cid`` deleted, out of `agent.then`, its frame's places forgotten. When a
 * run started with it, one starts with the next in `agent.then`, or else with
 * the first conversation left (`startWith`).
 */
export function deleteConversation(doc: JsonObject, cid: Id): Changed {
    let next = setIn(doc, ["conversations", cid], undefined);
    const then = listAt(next, ["agent", "then"]);
    if (then.includes(cid)) {
        next = setIn(
            next,
            ["agent", "then"],
            then.filter(c => c !== cid),
        );
    }
    const following =
        listAt(next, ["agent", "then"]).find(c => typeof c === "string") ??
        keysAt(next, ["conversations"])[0];
    if (getIn(next, ["agent", "entry"]) === cid && typeof following === "string") {
        next = startWith(next, following).doc;
    }
    next = forget(next, ["ui", "conversations", cid]);
    return { doc: next, selection: { kind: "flow" } };
}

/** ``doc`` without what is at ``path``, when something is: nothing is made on the way to it. */
function forget(doc: JsonObject, path: Path): JsonObject {
    return getIn(doc, path) === undefined ? doc : setIn(doc, path, undefined);
}

/** The kinds of tool the editor can add. */
export type NewTool = "registered" | "module" | "mcp";

/** What a new tool of each kind starts as: the field it is named by, empty, for the problem list to ask for. */
const NEW_TOOLS: Readonly<Record<NewTool, JsonObject>> = {
    registered: { kind: "registered", name: "" },
    module: { kind: "module", ref: "" },
    mcp: { kind: "mcp", url: "" },
};

/** A new model: the system's, until another provider is chosen. It is selected. */
export function addModel(doc: JsonObject): Changed {
    const id = freeId(doc, ["models"], "model");
    return { doc: setIn(doc, ["models", id], { provider: "system" }), selection: { kind: "model", id } };
}

/** A new tool of ``kind``, selected. */
export function addTool(doc: JsonObject, kind: NewTool): Changed {
    const id = freeId(doc, ["tools"], kind);
    return { doc: setIn(doc, ["tools", id], NEW_TOOLS[kind]), selection: { kind: "tool", id } };
}

/** ``id`` deleted from the models or tools; what names it is left for the problems panel. */
export function deleteEntry(doc: JsonObject, section: "models" | "tools", id: Id): Changed {
    return { doc: setIn(doc, [section, id], undefined), selection: { kind: "flow" } };
}
