/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow to edit: the canvas to pick from, the inspector for what is picked,
 * the problems the loader's checks find as it changes, undo and redo, and the
 * file to download.
 *
 * Ctrl+Z undoes and Ctrl+Shift+Z (or Ctrl+Y) redoes, except in a text field,
 * where they are the field's own. Typing in one field is one step.
 */
import { ReactFlowProvider } from "@xyflow/react";
import { useCallback, useMemo, useReducer, type KeyboardEvent, type ReactElement } from "react";

import { FlowCanvas, ProblemList, Styles, type ColorScheme, type GraphEdge, type GraphNode } from "../canvas";
import {
    DEFAULT_POLICY,
    refusals,
    type DataPathPolicy,
    type JsonObject,
    type JsonValue,
    type Problem,
} from "../flow";
import type { Changed } from "./changes";
import type { Path } from "./doc";
import { Inspector } from "./Inspector";
import { ProblemsAtFields } from "./marks";
import { placeWords } from "./places";
import { Library } from "./Library";
import {
    FLOW,
    isEdgeSelected,
    isSelected,
    pickedTransition,
    selectionOfEdge,
    selectionOfNode,
    selectionOfPointer,
    type Selection,
} from "./selection";
import { canRedo, canUndo, editorReducer, hasPlaces, opened, type Follow } from "./store";

export interface EditorProps {
    /** The document to start from: a flow, or a file that should be one. */
    readonly doc: JsonObject;
    /** Light, dark, or the reader's system setting (the default). */
    readonly colorMode?: ColorScheme;
    /**
     * How the flow runner the flow is for is set (its deployment's `WALDIEZ_*`
     * settings), when the host knows; else a flow runner's defaults judge it.
     */
    readonly policy?: DataPathPolicy;
}

export function Editor({ doc, colorMode = "system", policy }: EditorProps): ReactElement {
    const [state, dispatch] = useReducer(editorReducer, doc, opened);
    const { selection, flow } = state;
    // Judged only of a flow that loads: the one drawn while the file has errors is an older one.
    const loads = flow !== undefined && !state.problems.some(p => p.severity === "error");
    const refused = useMemo(
        () => (loads ? refusals(flow, policy ?? DEFAULT_POLICY) : undefined),
        [loads, flow, policy],
    );
    const put = useCallback((path: Path, value: JsonValue | undefined) => {
        dispatch({ type: "edit", path, value });
    }, []);
    const settle = useCallback(() => {
        dispatch({ type: "settle" });
    }, []);
    const settleWith = useCallback((follow: Follow) => {
        dispatch({ type: "settle", follow });
    }, []);
    const select = useCallback((next: Selection) => {
        dispatch({ type: "select", selection: next });
    }, []);
    const onPick = useCallback(
        (node: GraphNode | undefined) => {
            select(node === undefined ? FLOW : selectionOfNode(node));
        },
        [select],
    );
    const change = useCallback((made: (doc: JsonObject) => Changed) => {
        dispatch({ type: "change", change: made });
    }, []);
    const onMove = useCallback((node: GraphNode, at: { readonly x: number; readonly y: number }) => {
        dispatch({ type: "place", node, at });
    }, []);
    const isPicked = useCallback((node: GraphNode) => isSelected(node, selection), [selection]);
    const current = state.doc;
    const onPickEdge = useCallback(
        (edge: GraphEdge) => {
            select(selectionOfEdge(edge, current));
        },
        [select, current],
    );
    const picked = pickedTransition(selection, current);
    const pickedConversation = picked?.conversation;
    const pickedId = picked?.id;
    const isEdgePicked = useCallback(
        (edge: GraphEdge) =>
            isEdgeSelected(
                edge,
                pickedConversation === undefined || pickedId === undefined
                    ? undefined
                    : { conversation: pickedConversation, id: pickedId },
            ),
        [pickedConversation, pickedId],
    );
    const place = useCallback((pointer: string) => placeWords(current, pointer), [current]);
    const onProblem = useCallback(
        (problem: Problem) => {
            select(selectionOfPointer(problem.pointer));
        },
        [select],
    );
    const onKeyDown = (event: KeyboardEvent): void => {
        const step = historyKey(event);
        if (step !== undefined) {
            event.preventDefault();
            dispatch({ type: step });
        }
    };
    return (
        // The keys are the toolbar's buttons' too; this only listens for them, for those who type.
        // eslint-disable-next-line jsx-a11y/no-static-element-interactions
        <div className="waldiez wz-editor" data-color-mode={colorMode} onKeyDown={onKeyDown}>
            <Styles />
            <header className="wz-bar">
                <h2 className="wz-title">{flow?.name ?? "Untitled flow"}</h2>
                <div className="wz-tools" role="toolbar" aria-label="Edit">
                    <button
                        type="button"
                        disabled={!canUndo(state)}
                        onClick={() => {
                            dispatch({ type: "undo" });
                        }}
                    >
                        Undo
                    </button>
                    <button
                        type="button"
                        disabled={!canRedo(state)}
                        onClick={() => {
                            dispatch({ type: "redo" });
                        }}
                    >
                        Redo
                    </button>
                    <button
                        type="button"
                        disabled={!hasPlaces(state)}
                        title="Forget where things were moved, and lay the flow out again"
                        onClick={() => {
                            dispatch({ type: "unplace" });
                        }}
                    >
                        Reset layout
                    </button>
                    <button
                        type="button"
                        onClick={() => {
                            download(state.doc);
                        }}
                    >
                        Download
                    </button>
                </div>
            </header>
            <div className="wz-body">
                <Library doc={state.doc} selection={selection} select={select} change={change} />
                <div className="wz-stage">
                    {flow === undefined ? (
                        <p className="wz-stage-empty">Nothing to draw until the document is a flow.</p>
                    ) : (
                        <ReactFlowProvider>
                            <FlowCanvas
                                flow={flow}
                                colorMode={colorMode}
                                isPicked={isPicked}
                                onPick={onPick}
                                isEdgePicked={isEdgePicked}
                                onPickEdge={onPickEdge}
                                onMove={onMove}
                            />
                        </ReactFlowProvider>
                    )}
                </div>
                <ProblemsAtFields value={state.problems}>
                    <Inspector
                        doc={state.doc}
                        flow={flow}
                        selection={selection}
                        change={change}
                        put={put}
                        settle={settle}
                        settleWith={settleWith}
                        select={select}
                    />
                </ProblemsAtFields>
            </div>
            <ProblemList
                problems={state.problems}
                {...(refused === undefined ? {} : { refusals: refused })}
                judgedBy={
                    policy === undefined ? "a flow runner's default settings" : "this deployment's settings"
                }
                onPick={onProblem}
                place={place}
            />
        </div>
    );
}

/** The history step a key press asks for, unless a text field has it. */
export function historyKey(
    event: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "shiftKey" | "target">,
): "undo" | "redo" | undefined {
    const target = event.target as Partial<HTMLElement>;
    const typing = target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT";
    if (typing || !(event.ctrlKey || event.metaKey)) {
        return undefined;
    }
    const key = event.key.toLowerCase();
    if (key === "y" || (key === "z" && event.shiftKey)) {
        return "redo";
    }
    return key === "z" ? "undo" : undefined;
}

/** Saves ``doc`` as the reader's download, named for the flow's id. */
function download(doc: JsonObject): void {
    const blob = new Blob([`${JSON.stringify(doc, null, 2)}\n`], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    const id = doc["id"];
    link.download = `${typeof id === "string" && id !== "" ? id : "flow"}.waldiez`;
    link.click();
    URL.revokeObjectURL(url);
}
