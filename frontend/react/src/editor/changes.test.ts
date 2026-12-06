/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example } from "../../../testing/flows";
import { checkFlow, parseFlow, type JsonObject } from "../flow";
import {
    addConversation,
    addParticipant,
    deleteConversation,
    deleteParticipant,
    duplicateParticipant,
    freeId,
    join,
    leave,
} from "./changes";
import { getIn } from "./doc";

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

test("a new conversation holds a new llm who starts it, and runs last", () => {
    const { doc, selection } = addConversation(review());
    expect(getIn(doc, ["conversations", "conversation-1"])).toEqual({
        participants: ["llm-1"],
        start: { speaker: "llm-1", message: "{previous.result}" },
    });
    expect(getIn(doc, ["agent", "then"])).toEqual(["conversation-1"]);
    expect(selection).toEqual({ kind: "conversation", id: "conversation-1" });
    expect(said(doc)).toEqual([EMPTY("llm-1")]);
    const second = addConversation(doc).doc;
    expect(getIn(second, ["agent", "then"])).toEqual(["conversation-1", "conversation-2"]);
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

test("a deleted conversation goes from the sequence and the canvas; the entry is left to the checks", () => {
    const added = addConversation(review()).doc;
    const gone = deleteConversation(added, "conversation-1").doc;
    expect(getIn(gone, ["conversations", "conversation-1"])).toBeUndefined();
    expect(getIn(gone, ["agent", "then"])).toEqual([]);
    const entry = deleteConversation(review(), "review");
    expect(getIn(entry.doc, ["ui", "conversations", "review"])).toBeUndefined();
    expect(getIn(entry.doc, ["agent", "entry"])).toBe("review");
    expect(getIn(entry.doc, ["agent", "then"])).toBeUndefined();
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
