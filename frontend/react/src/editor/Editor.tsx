/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow to edit: the canvas to pick from, the inspector for what is picked,
 * the problems the loader's checks find as it changes, undo and redo, the
 * file to download, and Run: the host's, or "Run this flow" where it has none.
 *
 * Ctrl+Z undoes and Ctrl+Shift+Z (or Ctrl+Y) redoes, except in a text field,
 * where they are the field's own. Typing in one field is one step. A host that keeps
 * the document's history (`EditorHost.history`) is asked to undo and redo instead.
 */
import { ReactFlowProvider } from "@xyflow/react";
import { useCallback, useReducer, useRef, useState, type KeyboardEvent, type ReactElement } from "react";

import {
    FlowCanvas,
    FlowChips,
    ProblemList,
    Standing,
    Styles,
    type ColorScheme,
    type GraphEdge,
    type GraphNode,
} from "../canvas";
import { inputTemplates, type Id, type JsonObject, type JsonValue, type Point, type Problem } from "../flow";
import type { Changed } from "./changes";
import type { Path } from "./doc";
import { DownloadButton } from "./DownloadButton";
import { useJudging, type EditorHost } from "./host";
import { CatalogAtFields } from "./catalog";
import { DraftsAtFields, useDrafts } from "./drafts";
import { ExportButton } from "./ExportButton";
import { dropped, readDragged } from "./dragged";
import { useFocusKept, useFocusOnPick } from "./focus";
import { Inspector } from "./Inspector";
import { Notice, type Said } from "./Notice";
import { Unplaced } from "./Unplaced";
import { useDocument, useHistory } from "./history";
import { deletion, selectionKey } from "./keys";
import { ProblemsAtFields } from "./marks";
import { placeWords } from "./places";
import { Library } from "./Library";
import { RunButton } from "./RunThisFlow";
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
import { editorReducer, hasPlaces, opened, type Follow } from "./store";

export interface EditorProps {
    /**
     * The document to start from: a flow, or a file that should be one. Another one given later
     * is a change made outside the editor (its host's undo, the file changed on disk): it is
     * shown with the reader's place kept, as a step. For another flow, give another ``key``.
     */
    readonly doc: JsonObject;
    /** Light, dark, or the reader's system setting (the default). */
    readonly colorMode?: ColorScheme;
    /** What the page the editor is on does for it: runs the flow, and knows the flow runner's settings. */
    readonly host?: EditorHost | undefined;
    /**
     * Told the document each time it changes (an undo back to the first is the first again), one
     * given as ``doc`` included. ``typing``: more may be typed in the same field, in the same step;
     * told again, with false, once the field is left.
     */
    readonly onChange?: ((doc: JsonObject, typing: boolean) => void) | undefined;
    /** Told whether a JSON box holds text that does not read yet, so is not in the document: leaving loses it. */
    readonly onUnread?: ((unread: boolean) => void) | undefined;
}

/** A flow to edit; where it cannot be drawn, its document as it was last can still be saved. */
export function Editor(props: EditorProps): ReactElement {
    const { doc, host, onChange } = props;
    const latestRef = useRef(doc);
    const told = useCallback(
        (now: JsonObject, isTyping: boolean) => {
            latestRef.current = now;
            onChange?.(now, isTyping);
        },
        [onChange],
    );
    const left = <DownloadButton doc={() => latestRef.current} host={host} />;
    return (
        <Standing given={doc} what="This flow" left={left}>
            <Editing {...props} onChange={told} />
        </Standing>
    );
}

function Editing({ doc, colorMode = "system", host, onChange, onUnread }: EditorProps): ReactElement {
    const [state, dispatch] = useReducer(editorReducer, doc, opened);
    const { selection, flow } = state;
    const { loaded, refused, judgedBy } = useJudging(state, host);
    const catalog = host?.catalog;
    const current = state.doc;
    const history = useHistory(state, dispatch, host);
    useDocument(state, dispatch, doc, onChange);
    const drafts = useDrafts(current, onUnread);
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
    const [said, setSaid] = useState<Said | undefined>(undefined);
    const unsay = useCallback(() => {
        setSaid(undefined);
    }, []);
    const { undo } = history;
    const undoSaid = useCallback(() => {
        setSaid(undefined);
        undo();
    }, [undo]);
    const onDrop = useCallback(
        (text: string, conversation: Id | undefined) => {
            const item = readDragged(text);
            const made = item === undefined ? undefined : dropped(state.doc, item, conversation);
            if (made !== undefined) {
                change(() => made);
                setSaid(made.notice === undefined ? undefined : { text: made.notice, doc: made.doc });
            }
        },
        [state.doc, change],
    );
    const onMove = useCallback((node: GraphNode, at: Point, nudged: boolean) => {
        dispatch({ type: "place", node, at, nudged });
    }, []);
    const isPicked = useCallback((node: GraphNode) => isSelected(node, selection), [selection]);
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
    const [fieldsRef, focusAt] = useFocusOnPick<HTMLDivElement>();
    const { onFocus, onBlur: onLeft } = useFocusKept(fieldsRef);
    const onBlur = (): void => {
        onLeft();
        settle(); // a node moved by its arrow keys has no blur of its own to tell
    };
    const onProblem = useCallback(
        (problem: Problem) => {
            select(selectionOfPointer(problem.pointer));
            focusAt(problem.pointer);
        },
        [select, focusAt],
    );
    const onKeyDown = (event: KeyboardEvent): void => {
        const asked = selectionKey(event);
        const deleting = asked === "delete" ? deletion(selection) : undefined;
        if (history.onKey(event)) {
            return;
        }
        if (asked === "flow") {
            select(FLOW);
        } else if (deleting === undefined) {
            return;
        } else {
            change(deleting);
        }
        event.preventDefault();
    };
    return (
        // The keys are the toolbar's buttons' too; this only listens for them, for those who type.
        // eslint-disable-next-line jsx-a11y/no-static-element-interactions
        <div
            className="waldiez wz-editor"
            data-color-mode={colorMode}
            onKeyDown={onKeyDown}
            onFocus={onFocus}
            onBlur={onBlur}
        >
            <Styles />
            <header className="wz-bar">
                <h2 className="wz-title">{flow?.name ?? "Untitled flow"}</h2>
                <FlowChips flow={flow} />
                <div className="wz-tools" role="toolbar" aria-label="Edit">
                    <button type="button" disabled={!history.canUndo} onClick={history.undo}>
                        Undo
                    </button>
                    <button type="button" disabled={!history.canRedo} onClick={history.redo}>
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
                    <DownloadButton doc={() => state.doc} host={host} />
                    <ExportButton doc={state.doc} flow={loaded} host={host} />
                    <RunButton
                        doc={state.doc}
                        flow={loaded}
                        refused={refused}
                        judgedBy={judgedBy}
                        host={host}
                    />
                </div>
            </header>
            <div className="wz-body" ref={fieldsRef}>
                <Library
                    doc={state.doc}
                    selection={selection}
                    select={select}
                    change={change}
                    catalog={catalog}
                    refused={refused}
                    judgedBy={judgedBy}
                />
                <div className="wz-stage">
                    {state.partial ? (
                        <p className="wz-stage-partial" role="status">
                            Parts with errors are left out of the drawing until they are fixed.
                        </p>
                    ) : null}
                    <Notice said={said} doc={state.doc} onUndo={undoSaid} onDismiss={unsay} />
                    <Unplaced doc={state.doc} selection={selection} select={select} />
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
                                onDrop={onDrop}
                            />
                        </ReactFlowProvider>
                    )}
                </div>
                <ProblemsAtFields value={state.problems}>
                    <CatalogAtFields value={catalog}>
                        <DraftsAtFields value={drafts}>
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
                        </DraftsAtFields>
                    </CatalogAtFields>
                </ProblemsAtFields>
            </div>
            <ProblemList
                problems={state.problems}
                {...(refused === undefined ? {} : { refusals: refused })}
                judgedBy={judgedBy}
                onPick={onProblem}
                place={place}
                templates={inputTemplates(flow)}
            />
        </div>
    );
}
