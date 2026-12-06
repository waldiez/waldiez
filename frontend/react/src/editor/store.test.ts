/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import {
    canRedo,
    canUndo,
    editorReducer,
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

test("opening another document starts its history again", () => {
    const state = after(opened(review()), name("A"), { type: "open", doc: review() });
    expect(canUndo(state)).toBe(false);
});
