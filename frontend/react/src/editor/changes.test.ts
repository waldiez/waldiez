/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example } from "../../../testing/flows";
import { checkFlow, parseFlow, type JsonObject } from "../flow";
import {
    addConversation,
    addParticipant,
    cannotAddKind,
    deleteConversation,
    deleteParticipant,
    duplicateParticipant,
    FIRST_MESSAGE,
    freeId,
    join,
    leave,
    startWith,
} from "./changes";
import { getIn, setIn } from "./doc";

const review = (): JsonObject => example("review.waldiez") as JsonObject;

/** What the loader's checks say of ``doc``, which must still be a flow. */
function said(doc: JsonObject): string[] {
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return checkFlow(parsed.flow).map(p => `${p.pointer}: ${p.message}`);
}

/** What the checks say of a new llm until its prompt is written. */
const EMPTY = (pid: string): string =>
    `/participants/${pid}/prompt: an empty prompt: the model is told nothing of its part`;

test("a new id is the first free one of its kind", () => {
    const doc = { participants: { "llm-1": {}, "llm-3": {} } };
    expect(freeId(doc, ["participants"], "llm")).toBe("llm-2");
    expect(freeId(doc, ["nothing"], "human")).toBe("human-1");
});

test("a new participant is a flow's at once, its empty prompt warned of, in the conversation given, and selected", () => {
    const { doc, selection } = addParticipant(review(), "llm", "review");
    expect(getIn(doc, ["participants", "llm-1"])).toEqual({ kind: "llm", name: "llm-1", prompt: "" });
    expect(getIn(doc, ["conversations", "review", "participants"])).toEqual(["writer", "critic", "llm-1"]);
    expect(selection).toEqual({ kind: "participant", id: "llm-1", conversation: "review" });
    expect(said(doc)).toEqual([EMPTY("llm-1")]);
});

test("a new person, in no conversation, is said to be unused", () => {
    const { doc, selection } = addParticipant(review(), "human");
    expect(getIn(doc, ["participants", "human-1"])).toEqual({ kind: "human", name: "human-1" });
    expect(selection).toEqual({ kind: "participant", id: "human-1" });
    expect(said(doc).some(line => line.startsWith("/participants/human-1"))).toBe(true);
});

test("a new function calls the flow's first tool, or has one to pick; a new agent has its actor to name", () => {
    const withTools = setIn(review(), ["tools"], {
        kb: { kind: "registered", name: "kb" },
        web: { kind: "registered", name: "web" },
    });
    expect(getIn(addParticipant(withTools, "function").doc, ["participants", "function-1"])).toEqual({
        kind: "function",
        name: "function-1",
        tool: "kb",
    });
    expect(cannotAddKind(withTools, "function")).toBeUndefined();
    // With no tool to call it cannot be added; made anyway, it has one to pick.
    expect(cannotAddKind(review(), "function")).toBe(
        "A function calls one of the flow's tools: add a tool first.",
    );
    expect(cannotAddKind(review(), "agent")).toBeUndefined();
    const bare = addParticipant(review(), "function").doc;
    expect(getIn(bare, ["participants", "function-1"])).toEqual({ kind: "function", name: "function-1" });
    const agent = addParticipant(review(), "agent", "review").doc;
    expect(getIn(agent, ["participants", "agent-1"])).toEqual({ kind: "agent", name: "agent-1" });
    // Its actor is left to name: the loader says so, at it.
    const parsed = parseFlow(agent);
    expect(parsed.ok ? [] : parsed.problems.map(p => p.message)).toEqual(["needs “actor”"]);
});

test("a new conversation takes turns, its new llm starting it with the result before, and runs last", () => {
    const { doc, selection } = addConversation(review());
    expect(getIn(doc, ["conversations", "conversation-1"])).toEqual({
        participants: ["llm-1"],
        start: { speaker: "llm-1", message: "{previous.result}" },
        routing: { default: { kind: "round_robin" } },
        max_turns: 10,
    });
    expect(getIn(doc, ["agent", "then"])).toEqual(["conversation-1"]);
    expect(selection).toEqual({ kind: "conversation", id: "conversation-1" });
    expect(said(doc)).toEqual([EMPTY("llm-1")]);
    const second = addConversation(doc).doc;
    expect(getIn(second, ["agent", "then"])).toEqual(["conversation-1", "conversation-2"]);
});

test("a new conversation is started by one in no conversation yet, when there is one", () => {
    const idle = addParticipant(review(), "human").doc;
    const { doc } = addConversation(idle);
    expect(getIn(doc, ["conversations", "conversation-1", "participants"])).toEqual(["human-1"]);
    expect(getIn(doc, ["participants", "llm-1"])).toBeUndefined();
});

test("with no conversation to start with, a new one is it, given the run's input", () => {
    const none = deleteConversation(review(), "review").doc;
    const { doc } = addConversation(none);
    expect(getIn(doc, ["agent", "entry"])).toBe("conversation-1");
    expect(getIn(doc, ["conversations", "conversation-1", "start", "message"])).toBe(FIRST_MESSAGE);
    expect(getIn(doc, ["agent", "then"])).toBeUndefined();
    const { then: _then, entry: _entry, ...agent } = getIn(review(), ["agent"]) as JsonObject;
    expect(getIn(addConversation({ ...review(), agent }).doc, ["agent", "entry"])).toBe("conversation-1");
});

test("the one a run starts with leaves the sequence, and waits for no result before it", () => {
    const two = addConversation(review()).doc;
    const started = startWith(two, "conversation-1").doc;
    expect(getIn(started, ["agent", "entry"])).toBe("conversation-1");
    expect(getIn(started, ["agent", "then"])).toBeUndefined();
    expect(getIn(started, ["conversations", "conversation-1", "start", "message"])).toBe(FIRST_MESSAGE);
    // What it was told to start from otherwise is kept.
    const kept = startWith(two, "review").doc;
    expect(getIn(kept, ["conversations", "review", "start", "message"])).toBe(
        getIn(review(), ["conversations", "review", "start", "message"]),
    );
    expect(getIn(kept, ["agent", "then"])).toEqual(["conversation-1"]);
});

test("joining twice changes nothing; leaving forgets the place in that frame", () => {
    const doc = review();
    expect(join(doc, "writer", "review")).toBe(doc);
    const left = leave(doc, "critic", "review");
    expect(getIn(left, ["conversations", "review", "participants"])).toEqual(["writer"]);
    expect(getIn(left, ["ui", "conversations", "review", "nodes", "critic"])).toBeUndefined();
    expect(getIn(left, ["ui", "conversations", "review", "nodes", "writer"])).toBeDefined();
});

test("a deleted participant goes with its memberships and looks; what else names it is left to the checks", () => {
    const start = { ...review(), ui: { participants: { critic: { color: "#000" } } } };
    const { doc, selection } = deleteParticipant(start, "critic");
    expect(getIn(doc, ["participants", "critic"])).toBeUndefined();
    expect(getIn(doc, ["conversations", "review", "participants"])).toEqual(["writer"]);
    expect(getIn(doc, ["ui", "participants", "critic"])).toBeUndefined();
    expect(selection).toEqual({ kind: "flow" });
    expect(said(doc)).toEqual([
        "/conversations/review/routing/transitions/0/when/of/0/participant: 'critic' is not a participant of this conversation",
    ]);
});

test("a deleted conversation goes from the sequence and the canvas; the next starts a run in its place", () => {
    const added = addConversation(review()).doc;
    const gone = deleteConversation(added, "conversation-1").doc;
    expect(getIn(gone, ["conversations", "conversation-1"])).toBeUndefined();
    expect(getIn(gone, ["agent", "then"])).toEqual([]);
    const first = deleteConversation(added, "review").doc;
    expect(getIn(first, ["ui", "conversations", "review"])).toBeUndefined();
    expect(getIn(first, ["agent", "entry"])).toBe("conversation-1");
    expect(getIn(first, ["agent", "then"])).toBeUndefined();
    // Not in the sequence, the first conversation left starts it all the same.
    const unscheduled = { ...added, agent: { ...(getIn(added, ["agent"]) as JsonObject), then: [] } };
    expect(getIn(deleteConversation(unscheduled, "review").doc, ["agent", "entry"])).toBe("conversation-1");
    // None left: the entry is left to the checks, and to the next one added.
    expect(getIn(deleteConversation(review(), "review").doc, ["agent", "entry"])).toBe("review");
});

test("a duplicate says all its original says, under a new id, its name marked, in the frame it was picked in", () => {
    const start = { ...review(), ui: { participants: { writer: { color: "#123456" } } } };
    const { doc, selection } = duplicateParticipant(start, "writer", "review");
    const original = getIn(doc, ["participants", "writer"]) as JsonObject;
    expect(getIn(doc, ["participants", "writer-2"])).toEqual({ ...original, name: "writer (copy)" });
    expect(getIn(doc, ["ui", "participants", "writer-2"])).toEqual({ color: "#123456" });
    expect(getIn(doc, ["conversations", "review", "participants"])).toEqual(["writer", "critic", "writer-2"]);
    expect(selection).toEqual({ kind: "participant", id: "writer-2", conversation: "review" });
    expect(said(doc)).toEqual([]);
});

test("a second duplicate takes the next id; one picked in no frame joins none", () => {
    const once = duplicateParticipant(review(), "critic").doc;
    const twice = duplicateParticipant(once, "critic");
    expect(twice.selection).toEqual({ kind: "participant", id: "critic-3" });
    expect(getIn(twice.doc, ["conversations", "review", "participants"])).toEqual(["writer", "critic"]);
    expect(getIn(twice.doc, ["ui", "participants"])).toBeUndefined();
});

test("a participant with no name of its own, or not there at all, is copied as its id", () => {
    const unnamed = duplicateParticipant({ participants: { p: { kind: "human", name: "" } } }, "p").doc;
    expect(getIn(unnamed, ["participants", "p-2", "name"])).toBe("p (copy)");
    const missing = duplicateParticipant({}, "ghost").doc;
    expect(getIn(missing, ["participants", "ghost-2"])).toEqual({ name: "ghost (copy)" });
});
