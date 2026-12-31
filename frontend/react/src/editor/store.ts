/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The editor's state: the flow document, what was before and after it for
 * undo and redo, and what is selected. A pure reducer, so every change is one
 * step a test can make.
 *
 * The document is plain JSON and may be wrong while it is edited (a name
 * cleared before it is typed again). What is wrong is said beside it
 * (`problems`); the canvas draws as much of it as is a flow (`drawableFlow`:
 * the parts with errors left out), so it shows the document as it is now.
 */
import { isFramed, placeName, type GraphNode } from "../canvas";
import {
    checkFlow,
    drawableFlow,
    parseFlow,
    type Flow,
    type JsonObject,
    type JsonValue,
    type Point,
    type Problem,
} from "../flow";
import { calledOnly, type Changed } from "./changes";
import { getIn, isObject, setIn, type Path } from "./doc";
import { FLOW, type Selection } from "./selection";

/** How many steps undo goes back, at most. */
export const HISTORY = 200;

/** A step of history: a document, and what was selected in it. */
export interface Step {
    readonly doc: JsonObject;
    readonly selection: Selection;
}

export interface EditorState {
    readonly doc: JsonObject;
    /**
     * The steps before this one, oldest first, for undo. Each keeps its selection, so an
     * undo shows what was being edited then (the old id of what was renamed, not the new).
     */
    readonly past: readonly Step[];
    /** The steps undone, the next one to redo last. */
    readonly future: readonly Step[];
    readonly selection: Selection;
    /** What the canvas draws: the document, less any parts with errors (`drawableFlow`). */
    readonly flow: Flow | undefined;
    /** Whether parts with errors are left out of ``flow`` (or it is an earlier version of it). */
    readonly partial: boolean;
    /** What is wrong with the document now, or worth saying. */
    readonly problems: readonly Problem[];
    /**
     * The path of the last edit (or the node an arrow key moves), while edits there
     * go on: typing in one field is one step to undo, not one per key.
     */
    readonly typing: string | undefined;
}

export type EditorAction =
    /** Put ``value`` at ``path`` (undefined removes it); a conversation this calls leaves the sequence (`calledOnly`). */
    | { readonly type: "edit"; readonly path: Path; readonly value: JsonValue | undefined }
    /**
     * The document was changed outside the editor, to ``doc``: one of this editor's own steps
     * is gone back (or on) to, with what was selected in it; any other is a step of its own.
     */
    | { readonly type: "arrive"; readonly doc: JsonObject }
    | { readonly type: "undo" }
    | { readonly type: "redo" }
    | { readonly type: "select"; readonly selection: Selection }
    /**
     * The end of a run of edits at one path (a field left), so the next edit is a step of its own.
     * With ``follow``, what the edits there lead to (a new thing's id following its name) joins
     * their step: told the document before them and now, it gives the change, or undefined for none.
     */
    | { readonly type: "settle"; readonly follow?: Follow }
    /**
     * Keep where ``node`` was dropped on the canvas (`ui.conversations`): one step to undo.
     * ``nudged`` there by an arrow key: one step with the presses before it on that node.
     */
    | { readonly type: "place"; readonly node: GraphNode; readonly at: Point; readonly nudged: boolean }
    /** Forget every place kept, so the canvas lays the flow out itself again: one step. */
    | { readonly type: "unplace" }
    /** A change larger than one field (`changes.ts`), from the document as it is: one step, and its selection. */
    | { readonly type: "change"; readonly change: (doc: JsonObject) => Changed };

/** What edits at ``at`` lead to once they settle: a change, or undefined for none. */
export interface Follow {
    readonly at: Path;
    readonly change: (before: JsonObject, doc: JsonObject) => Changed | undefined;
}

/** The state of a document just opened. */
export function opened(doc: JsonObject, selection: Selection = FLOW): EditorState {
    return { doc, past: [], future: [], selection, typing: undefined, ...judged(doc, undefined) };
}

export function editorReducer(state: EditorState, action: EditorAction): EditorState {
    switch (action.type) {
        case "edit":
            return edited(state, action.path, action.value);
        case "arrive":
            return arrived(state, action.doc);
        case "undo":
            return undone(state);
        case "redo":
            return redone(state);
        case "select":
            return { ...state, selection: action.selection, typing: undefined };
        case "settle":
            return { ...followed(state, action.follow), typing: undefined };
        case "place":
            return placed(state, action.node, action.at, action.nudged);
        case "unplace":
            return { ...edited(state, ["ui", "conversations"], undefined), typing: undefined };
        case "change": {
            const { doc, selection } = action.change(state.doc);
            return { ...replaced(state, doc), selection, typing: undefined };
        }
    }
}

/** ``state`` with where ``node`` was put kept, a step of its own; unchanged for a node with no place to keep. */
function placed(state: EditorState, node: GraphNode, at: Point, nudged: boolean): EditorState {
    const kept = placing(state.doc, node, at);
    if (kept === undefined) {
        return state;
    }
    const pressing = `nudging ${node.id}`;
    return nudged ? edited(state, ...kept, pressing) : { ...edited(state, ...kept), typing: undefined };
}

/**
 * Where a node's place is kept, and what is kept there: a frame's own `x` and
 * `y` beside what it holds; a node inside a frame by its name in the frame.
 */
function placing(doc: JsonObject, node: GraphNode, at: Point): [Path, JsonValue] | undefined {
    const { x, y } = at;
    if (node.type === "frame") {
        const path = ["ui", "conversations", node.conversation];
        const kept = getIn(doc, path);
        return [path, { ...(isObject(kept) ? kept : {}), x, y }];
    }
    // The flow agent's binding goes where the layout puts it: it has no place of its own.
    if (!isFramed(node)) {
        return undefined;
    }
    // A node's frame is `frame:<conversation>`.
    const conversation = node.frame.slice(node.frame.indexOf(":") + 1);
    return [["ui", "conversations", conversation, "nodes", placeName(node)], { x, y }];
}

/** Whether the document keeps any place of its own, which `unplace` would forget. */
export function hasPlaces(state: EditorState): boolean {
    return getIn(state.doc, ["ui", "conversations"]) !== undefined;
}

/**
 * What edits at ``follow.at`` lead to, in their own step: undo takes back both.
 * Nothing when the last edits were elsewhere, or there were none.
 */
function followed(state: EditorState, follow: Follow | undefined): EditorState {
    const before = state.past.at(-1);
    if (follow === undefined || before === undefined || state.typing !== JSON.stringify(follow.at)) {
        return state;
    }
    const made = follow.change(before.doc, state.doc);
    return made === undefined ? state : { ...replaced(state, made.doc, true), selection: made.selection };
}

function edited(
    state: EditorState,
    path: Path,
    value: JsonValue | undefined,
    at = JSON.stringify(path),
): EditorState {
    // A run of edits at one path replaces its own step, rather than adding one a key.
    const doc = calledOnly(state.doc, setIn(state.doc, path, value));
    return { ...replaced(state, doc, state.typing === at), typing: at };
}

/** ``doc`` in place of the document, the one before it a step to undo (unless it joins the step before). */
function replaced(state: EditorState, doc: JsonObject, joins = false): EditorState {
    const past = joins ? state.past : [...state.past, stepOf(state)].slice(-HISTORY);
    return { ...state, doc, past, future: [], ...judged(doc, state.flow) };
}

function stepOf(state: EditorState): Step {
    return { doc: state.doc, selection: state.selection };
}

function undone(state: EditorState): EditorState {
    const before = state.past.at(-1);
    if (before === undefined) {
        return state;
    }
    return {
        ...state,
        ...before,
        past: state.past.slice(0, -1),
        future: [...state.future, stepOf(state)],
        typing: undefined,
        ...judged(before.doc, state.flow),
    };
}

/**
 * The step undone last, again. It shows what was selected when it was undone, which is
 * what the change selected (a rename's new id, a new participant).
 */
function redone(state: EditorState): EditorState {
    const after = state.future.at(-1);
    if (after === undefined) {
        return state;
    }
    return {
        ...state,
        ...after,
        past: [...state.past, stepOf(state)],
        future: state.future.slice(0, -1),
        typing: undefined,
        ...judged(after.doc, state.flow),
    };
}

/** ``state`` at ``doc``, which came from outside: at the nearest of its steps that is ``doc``, else a new one. */
function arrived(state: EditorState, doc: JsonObject): EditorState {
    if (doc === state.doc) {
        return state; // a page that keeps what `onChange` told it gives it back at each key
    }
    const text = JSON.stringify(doc);
    const isIt = (step: Pick<Step, "doc">): boolean => JSON.stringify(step.doc) === text;
    if (isIt(state)) {
        return state;
    }
    const before = state.past.findLastIndex(isIt);
    if (before !== -1) {
        return times(state.past.length - before, undone, state);
    }
    const after = state.future.findLastIndex(isIt);
    if (after !== -1) {
        return times(state.future.length - after, redone, state);
    }
    // What was selected may be gone from it: the inspector says so.
    return { ...replaced(state, doc), typing: undefined };
}

function times(count: number, step: (state: EditorState) => EditorState, from: EditorState): EditorState {
    return Array.from({ length: count }).reduce<EditorState>(step, from);
}

/**
 * What is said about ``doc``, and the flow to draw: it, when it is one; else as
 * much of it as is; else (nothing of it is) the last drawn.
 */
function judged(
    doc: JsonObject,
    drawn: Flow | undefined,
): Pick<EditorState, "flow" | "partial" | "problems"> {
    const parsed = parseFlow(doc);
    if (parsed.ok) {
        return { flow: parsed.flow, partial: false, problems: checkFlow(parsed.flow) };
    }
    const drawable = drawableFlow(doc, drawn);
    return drawable === undefined
        ? { flow: drawn, partial: drawn !== undefined, problems: parsed.problems }
        : { flow: drawable.flow, partial: drawable.partial, problems: parsed.problems };
}

/** Whether there is a step to undo, or to redo. */
export function canUndo(state: EditorState): boolean {
    return state.past.length > 0;
}

export function canRedo(state: EditorState): boolean {
    return state.future.length > 0;
}
