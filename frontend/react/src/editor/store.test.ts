/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined, example } from "../../../testing/flows";
import { flowGraph, type Graph, type GraphNode } from "../canvas";
import type { JsonObject } from "../flow";
import { addConversation } from "./changes";
import { getIn, setIn } from "./doc";
import {
    canRedo,
    canUndo,
    editorReducer,
    hasPlaces,
    HISTORY,
    opened,
    type EditorAction,
    type EditorState,
} from "./store";

const review = (): JsonObject => example("review.waldiez") as JsonObject;

function after(state: EditorState, ...actions: EditorAction[]): EditorState {
    return actions.reduce(editorReducer, state);
}

const name = (value: string): EditorAction => ({
    type: "edit",
    path: ["participants", "writer", "name"],
    value,
});

test("a document just opened is drawn and checked, with nothing to undo", () => {
    const state = opened(review());
    expect(state.flow?.name).toBe("Draft review");
    expect(state.problems).toEqual([]);
    expect(state.selection).toEqual({ kind: "flow" });
    expect([canUndo(state), canRedo(state)]).toEqual([false, false]);
});

test("typing in one field is one step to undo", () => {
    const state = after(opened(review()), name("W"), name("Wr"), name("Wri"));
    expect(state.past).toHaveLength(1);
    expect(state.flow?.participants["writer"]?.name).toBe("Wri");
    const undone = after(state, { type: "undo" });
    expect(undone.flow?.participants["writer"]?.name).toBe("writer");
    expect(canRedo(undone)).toBe(true);
    expect(after(undone, { type: "redo" }).flow?.participants["writer"]?.name).toBe("Wri");
});

test("leaving a field, or picking something else, ends its step", () => {
    const settled = after(opened(review()), name("A"), { type: "settle" }, name("B"));
    expect(settled.past).toHaveLength(2);
    const picked = after(
        opened(review()),
        name("A"),
        { type: "select", selection: { kind: "model", id: "m" } },
        name("B"),
    );
    expect(picked.past).toHaveLength(2);
    expect(picked.selection).toEqual({ kind: "model", id: "m" });
});

test("an edit after undo drops what could be redone", () => {
    const state = after(opened(review()), name("A"), { type: "undo" }, name("B"));
    expect(canRedo(state)).toBe(false);
});

test("nothing to undo or redo changes nothing", () => {
    const state = opened(review());
    expect(after(state, { type: "undo" })).toBe(state);
    expect(after(state, { type: "redo" })).toBe(state);
});

test("a document that is not a flow is said to be wrong, and the last flow is still drawn", () => {
    const state = after(opened(review()), name(""));
    expect(state.flow?.participants["writer"]?.name).toBe("writer");
    expect(state.problems.map(p => p.pointer)).toEqual(["/participants/writer/name"]);
    expect(opened({ schema: 1 }).flow).toBeUndefined();
});

test("the canvas draws the document as it is now: what is deleted goes, though the flow is not whole", () => {
    const emptied = after(
        opened(review()),
        { type: "edit", path: ["conversations"], value: {} },
        { type: "edit", path: ["participants"], value: {} },
    );
    expect(emptied.flow?.conversations).toEqual({});
    expect(emptied.flow?.participants).toEqual({});
    expect(emptied.partial).toBe(false); // nothing left out: there is nothing
    expect(emptied.problems.map(p => p.pointer)).toEqual(["/participants", "/conversations"]);
    const cleared = after(opened(review()), name(""));
    expect(cleared.partial).toBe(true); // the name as it was drawn, until it is typed again
});

test("what the checks find is said as the document changes", () => {
    const state = after(opened(review()), {
        type: "edit",
        path: ["participants", "writer", "model"],
        value: "missing",
    });
    expect(state.problems.map(p => p.message)).toEqual(["no model 'missing'"]);
});

test("undo goes back so far, at most", () => {
    const steps = Array.from({ length: HISTORY + 5 }, (_, i): EditorAction[] => [
        name(String(i)),
        { type: "settle" },
    ]);
    expect(after(opened(review()), ...steps.flat()).past).toHaveLength(HISTORY);
});

// ── places ────────────────────────────────────────────────────────────────────

const graphOf = (state: EditorState): Graph => flowGraph(defined(state.flow, "a flow"));
const nodeOf = (state: EditorState, id: string): GraphNode =>
    defined(
        graphOf(state).nodes.find(n => n.id === id),
        id,
    );

/** The review flow with no place of its own, as one never moved. */
function unplaced(): JsonObject {
    return { ...review(), ui: {} };
}

test("a node dropped inside a frame is kept by its name there; a frame beside what it holds", () => {
    const start = opened(unplaced());
    expect(hasPlaces(start)).toBe(false);
    const card = after(start, {
        type: "place",
        node: nodeOf(start, "participant:review:critic"),
        at: { x: 9, y: 70 },
        nudged: false,
    });
    const frame = after(card, {
        type: "place",
        node: nodeOf(card, "frame:review"),
        at: { x: -5, y: 4 },
        nudged: false,
    });
    expect(frame.doc["ui"]).toMatchObject({
        conversations: { review: { x: -5, y: 4, nodes: { critic: { x: 9, y: 70 } } } },
    });
    expect(frame.past).toHaveLength(2);
    expect(hasPlaces(frame)).toBe(true);
});

test("the agent's binding has no place to keep: dropping it changes nothing", () => {
    const start = opened(unplaced());
    expect(
        after(start, { type: "place", node: nodeOf(start, "agent:in"), at: { x: 1, y: 2 }, nudged: false }),
    ).toBe(start);
});

test("two drops of one node are two steps; forgetting every place is one", () => {
    const start = opened(review());
    const card = nodeOf(start, "participant:review:writer");
    const moved = after(
        start,
        { type: "place", node: card, at: { x: 1, y: 70 }, nudged: false },
        { type: "place", node: card, at: { x: 2, y: 70 }, nudged: false },
    );
    expect(moved.past).toHaveLength(2);
    const reset = after(moved, { type: "unplace" });
    expect(hasPlaces(reset)).toBe(false);
    expect(reset.past).toHaveLength(3);
    expect(reset.typing).toBeUndefined();
});

test("a frame's place replaces what was there when that was not an object", () => {
    const start = opened(review());
    const frame = after(
        start,
        { type: "edit", path: ["ui", "conversations", "review"], value: 3 },
        { type: "place", node: nodeOf(start, "frame:review"), at: { x: 1, y: 2 }, nudged: false },
    );
    expect(frame.doc["ui"]).toMatchObject({ conversations: { review: { x: 1, y: 2 } } });
});

test("a change is one step, and selects what it made", () => {
    const state = after(opened(review()), {
        type: "change",
        change: doc => ({ doc: { ...doc, name: "Changed" }, selection: { kind: "model", id: "default" } }),
    });
    expect(state.flow?.name).toBe("Changed");
    expect(state.selection).toEqual({ kind: "model", id: "default" });
    expect(state.past).toHaveLength(1);
    expect(after(state, { type: "undo" }).flow?.name).toBe("Draft review");
});

test("undo shows what was selected before the change; redo what the change selected", () => {
    const changed = after(opened(review(), { kind: "model", id: "default" }), {
        type: "change",
        change: doc => ({ doc: { ...doc, name: "Changed" }, selection: { kind: "model", id: "renamed" } }),
    });
    const undone = after(changed, { type: "undo" });
    expect(undone.selection).toEqual({ kind: "model", id: "default" });
    expect(after(undone, { type: "redo" }).selection).toEqual({ kind: "model", id: "renamed" });
});

test("a settle's follow-up joins the typing's step, and only follows edits at its own path", () => {
    const at = ["participants", "writer", "name"];
    const follow = {
        at,
        change: (before: JsonObject, doc: JsonObject) =>
            getIn(before, at) === "writer"
                ? { doc: setIn(doc, ["description"], "followed"), selection: { kind: "flow" } as const }
                : undefined,
    };
    const typed = after(opened(review()), name("W"), name("Wr"), { type: "settle", follow });
    expect(typed.doc["description"]).toBe("followed");
    expect(typed.past).toHaveLength(1);
    expect(typed.typing).toBeUndefined();
    const undone = after(typed, { type: "undo" });
    expect([getIn(undone.doc, at), undone.doc["description"]]).toEqual(["writer", review()["description"]]);
    const elsewhere = after(
        opened(review()),
        { type: "edit", path: ["name"], value: "x" },
        { type: "settle", follow },
    );
    expect(elsewhere.doc["description"]).toBe(review()["description"]);
    expect(after(opened(review()), { type: "settle", follow }).doc).toEqual(review());
    const declined = after(opened(review()), name("A"), { type: "settle", follow }, name("B"), {
        type: "settle",
        follow,
    });
    expect(declined.past).toHaveLength(2);
});

test("a document from outside that is one of the steps goes there, with what was selected in it", () => {
    const start = opened(review());
    const picked: EditorAction = { type: "select", selection: { kind: "participant", id: "writer" } };
    const typed = after(start, picked, name("Ann"), { type: "settle" }, name("Bea"), { type: "settle" });
    const there = after(typed, { type: "select", selection: { kind: "model", id: "default" } });
    // As it is read back from a file: the same document, another object.
    const back = after(there, { type: "arrive", doc: review() });
    expect(back.doc).toEqual(review());
    expect(back.selection).toEqual({ kind: "participant", id: "writer" });
    expect([back.past, back.future].map(steps => steps.length)).toEqual([0, 2]);
    const on = after(back, { type: "arrive", doc: structuredClone(typed.doc) });
    expect(on.doc).toEqual(typed.doc);
    expect([on.past, on.future].map(steps => steps.length)).toEqual([2, 0]);
    expect(after(on, { type: "arrive", doc: structuredClone(typed.doc) })).toBe(on);
});

test("any other document from outside is a step of its own, and what is selected stays", () => {
    const selection = { kind: "participant", id: "writer" } as const;
    const state = after(opened(review()), { type: "select", selection }, name("Ann"));
    const changed = after(state, { type: "arrive", doc: setIn(review(), ["name"], "Changed on disk") });
    expect([changed.flow?.name, changed.selection, changed.typing]).toEqual([
        "Changed on disk",
        selection,
        undefined,
    ]);
    expect(after(changed, { type: "undo" }).flow?.participants["writer"]?.name).toBe("Ann");
});

const target = ["conversations", "review", "routing", "default"];

/** The review, then two conversations run after it. */
const inOrder = (): JsonObject => addConversation(addConversation(review()).doc).doc;

test("a conversation that a turn is made to call leaves the sequence, in the same step", () => {
    const start = opened(inOrder());
    const called = after(start, {
        type: "edit",
        path: target,
        value: { kind: "conversation", conversation: "conversation-1" },
    });
    expect(getIn(called.doc, ["agent", "then"])).toEqual(["conversation-2"]);
    // It waited for the result before it: there is none now.
    expect(getIn(called.doc, ["conversations", "conversation-1", "start", "message"])).toBe("{input}");
    expect(called.problems.map(p => p.message)).not.toContainEqual(expect.stringContaining("runs twice"));
    const both = after(called, {
        type: "edit",
        path: [...target, "return_to"],
        value: { kind: "conversation", conversation: "conversation-2" },
    });
    expect(getIn(both.doc, ["agent", "then"])).toBeUndefined();
    expect(after(both, { type: "undo" }, { type: "undo" }).doc).toEqual(start.doc);
});

test("a called conversation put back in the sequence stays there, with a warning", () => {
    const called = after(
        opened(inOrder()),
        { type: "edit", path: target, value: { kind: "conversation", conversation: "conversation-1" } },
        { type: "edit", path: ["agent", "then"], value: ["conversation-1"] },
        { type: "edit", path: ["name"], value: "Mine" },
    );
    expect(getIn(called.doc, ["agent", "then"])).toEqual(["conversation-1"]);
    expect(called.problems.map(p => `${p.pointer}: ${p.message}`)).toContain(
        "/agent/then/0: runs twice: called by 'review', and in the sequence",
    );
});

test("arrow presses on one node are one step; a drop, another node or a settle begins another", () => {
    const start = opened(review());
    const card = nodeOf(start, "participant:review:writer");
    const other = nodeOf(start, "participant:review:critic");
    const press = (node: GraphNode, x: number): EditorAction => ({
        type: "place",
        node,
        at: { x, y: 70 },
        nudged: true,
    });
    const pressed = after(start, press(card, 1), press(card, 2), press(card, 3));
    expect(pressed.past).toHaveLength(1);
    expect(after(pressed, { type: "undo" }).doc).toEqual(start.doc);
    expect(after(pressed, press(other, 1)).past).toHaveLength(2);
    expect(after(pressed, { type: "settle" }, press(card, 4)).past).toHaveLength(2);
    expect(
        after(pressed, { type: "place", node: card, at: { x: 9, y: 70 }, nudged: false }).past,
    ).toHaveLength(2);
});
