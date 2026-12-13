/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow drawn on a canvas, with one of its runs laid over it. The canvas can
 * be panned and zoomed, and nothing on it joins by hand. Given `onPick`, a node
 * can be picked (clicked, or focused and Enter pressed): an editor shows what
 * it stands for. Given `onMove`, a node can be dragged: where it is dropped is
 * the editor's to keep (`ui.conversations`), and the canvas draws it there
 * once the flow it is given says so.
 */
import {
    Background,
    BackgroundVariant,
    Controls,
    MarkerType,
    ReactFlow,
    useReactFlow,
    useViewportStore,
    type Edge,
    type NodeChangeset,
    type Viewport,
    type XYPosition,
} from "@xyflow/react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactElement } from "react";

import { known, type Flow } from "../flow";
import type { Run } from "../run";
import { dropping, type OnDrop } from "./dropping";
import { flowGraph, type Graph, type GraphEdge, type GraphNode, type ParticipantNode } from "./graph";
import { triggerLines } from "./binding";
import { Legend } from "./Legend";
import { layout, type Placements } from "./layout";
import { liveOf, type Live } from "./live";
import { CARD_HANDLES, FRAME_HANDLES, MOOD_WORDS, NODE_TYPES, type CanvasNode, type CardData } from "./nodes";

/** Light, dark, or whatever the reader's system is set to. */
export type ColorScheme = "light" | "dark" | "system";

export interface FlowCanvasProps {
    readonly flow: Flow;
    /** The run to show, if any. */
    readonly run?: Run | undefined;
    /** Light, dark, or the reader's system setting (the default). */
    readonly colorMode?: ColorScheme;
    /** Whether a node is drawn as picked. */
    readonly isPicked?: (node: GraphNode) => boolean;
    /** Makes nodes pickable: told of the node picked, or of none when the canvas around them is. */
    readonly onPick?: (node: GraphNode | undefined) => void;
    /** Whether an edge is drawn as picked. */
    readonly isEdgePicked?: (edge: GraphEdge) => boolean;
    /** Makes edges pickable (clicked): told of the edge picked. */
    readonly onPickEdge?: (edge: GraphEdge) => void;
    /** Makes nodes draggable: told of the node dropped, and where (in its frame, for one inside a frame). */
    readonly onMove?: (node: GraphNode, at: { readonly x: number; readonly y: number }) => void;
    /** Takes things dragged onto it from outside (`DROP_TYPE`): told what, and on which conversation's frame. */
    readonly onDrop?: OnDrop;
}

const NOTHING_PICKED = (): boolean => false;

export function FlowCanvas({
    flow,
    run,
    colorMode = "system",
    isPicked = NOTHING_PICKED,
    onPick,
    isEdgePicked = NOTHING_PICKED,
    onPickEdge,
    onMove,
    onDrop,
}: FlowCanvasProps): ReactElement {
    const graph = useMemo(() => flowGraph(flow), [flow]);
    const live = useMemo(() => liveOf(graph, run), [graph, run]);
    const placements = flow.ui?.conversations;
    const placed = useMemo(() => canvasNodes(graph, live, placements), [graph, live, placements]);
    const byId = useMemo(() => new Map(graph.nodes.map(node => [node.id, node])), [graph]);
    const dragging = useDragging(byId, onMove);
    const nodes = useMemo(
        () =>
            placed.map(node => ({
                ...node,
                selected: isPicked(node.data.node),
                position: dragging.moving.get(node.id) ?? node.position,
            })),
        [placed, isPicked, dragging.moving],
    );
    const edges = useMemo(() => canvasEdges(graph, isEdgePicked), [graph, isEdgePicked]);
    const pickEdge = useMemo(() => edgePicker(graph, onPickEdge), [graph, onPickEdge]);
    // Picking comes as a selection change, from a click or from Enter on a focused node.
    const onNodesChange = useCallback(
        (changes: NodeChangeset<CanvasNode>) => {
            const picked = changes.getByType("select").find(change => change.selected);
            if (picked !== undefined) {
                onPick?.(byId.get(picked.id));
            }
            dragging.follow(changes);
        },
        [byId, onPick, dragging],
    );
    const drops = useMemo(() => (onDrop === undefined ? {} : dropping(byId, onDrop)), [byId, onDrop]);
    const pickNothing = useCallback(() => {
        onPick?.(undefined);
    }, [onPick]);
    return (
        <ReactFlow
            className={onPick === undefined ? "wz-canvas" : "wz-canvas wz-pickable"}
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            {...(colorMode === "system" ? {} : { forceColorMode: colorMode })}
            nodesDraggable={onMove !== undefined}
            // A click that wanders a pixel or two is still a click, not a move.
            nodeDragThreshold={4}
            onNodeDragStop={dragging.drop}
            nodesConnectable={false}
            edgesReconnectable={false}
            elementsSelectable={onPick !== undefined}
            edgesFocusable={false}
            multiSelectionKeyCode={null}
            selectionKeyCode={null}
            onNodesChange={onNodesChange}
            {...(onPick === undefined ? {} : { onPaneClick: pickNothing })}
            {...(onPickEdge === undefined ? {} : { onEdgeClick: pickEdge })}
            deleteKeyCode={null}
            {...drops}
            fitView
            minZoom={0.2}
            aria-label={`Flow ${flow.name}`}
        >
            <FitToFlow nodes={nodes} />
            <Background variant={BackgroundVariant.Dots} gap={20} size={1.2} />
            <Legend />
        </ReactFlow>
    );
}

/** What the canvas calls when an edge is clicked: told of the graph's edge it draws. */
export function edgePicker(
    graph: Graph,
    onPickEdge: ((edge: GraphEdge) => void) | undefined,
): (event: unknown, edge: Edge) => void {
    const byId = new Map(graph.edges.map(edge => [edge.id, edge]));
    return (_event, edge) => {
        onPickEdge?.(known(byId, edge.id));
    };
}

export interface Dragging {
    /** Where the nodes being dragged are now, until they are dropped. */
    readonly moving: ReadonlyMap<string, XYPosition>;
    /** Follows a drag, from the canvas's changes. */
    readonly follow: (changes: NodeChangeset<CanvasNode>) => void;
    /** Tells of the node dropped, and where. */
    readonly drop: (event: unknown, node: CanvasNode) => void;
}

/**
 * A drag, while it lasts. The nodes are the flow's, not the canvas's to move:
 * a dragged node is drawn where the pointer has it until it is dropped, and
 * from then where the flow (changed by whoever was told) says it is.
 */
export function useDragging(
    byId: ReadonlyMap<string, GraphNode>,
    onMove: FlowCanvasProps["onMove"],
): Dragging {
    const [moving, setMoving] = useState<ReadonlyMap<string, XYPosition>>(NOT_MOVING);
    // The nodes being dragged now: a drag's last change, not dragging, is its drop's (`drop`).
    const draggedRef = useRef<ReadonlySet<string>>(new Set());
    const follow = useCallback(
        (changes: NodeChangeset<CanvasNode>) => {
            const positions = changes.getByType("position");
            const moves = positions.flatMap(({ id, position, dragging }) =>
                dragging === true && position !== undefined ? [[id, position] as const] : [],
            );
            if (moves.length > 0) {
                draggedRef.current = new Set([...draggedRef.current, ...moves.map(([id]) => id)]);
                setMoving(before => new Map([...before, ...moves]));
            }
            // An arrow key moves the picked node a step: placed at once, as a drop is.
            for (const { id, position, dragging } of positions) {
                const node = byId.get(id);
                if (
                    node !== undefined &&
                    dragging !== true &&
                    position !== undefined &&
                    !draggedRef.current.has(id)
                ) {
                    onMove?.(node, { x: Math.round(position.x), y: Math.round(position.y) });
                }
            }
        },
        [byId, onMove],
    );
    const drop = useCallback(
        (_event: unknown, node: CanvasNode) => {
            // Only a node of the graph is drawn, so only one can be dropped.
            onMove?.(known(byId, node.id), {
                x: Math.round(node.position.x),
                y: Math.round(node.position.y),
            });
            setMoving(NOT_MOVING);
            draggedRef.current = new Set();
        },
        [byId, onMove],
    );
    return useMemo(() => ({ moving, follow, drop }), [moving, follow, drop]);
}

const NOT_MOVING: ReadonlyMap<string, XYPosition> = new Map();

/**
 * Keeps the flow in view: the whole of it when a flow is opened, or another
 * one; what was just added, when something was (a conversation inserted far
 * along the sequence would be out of sight, or too small to read). A run's
 * turns leave the flow's shape alone, so they do not move the view. When the
 * canvas is resized (a run's timeline opening beside it, the page around it,
 * a scrollbar), a view still as a fit of the whole flow left it is fitted
 * again; one the reader has zoomed or moved is kept, its middle in the middle.
 * The zoom buttons are drawn here, so that their fit counts as one.
 */
function FitToFlow({ nodes }: { readonly nodes: readonly CanvasNode[] }): ReactElement {
    const { fitView, getViewport, setViewport } = useReactFlow();
    const width = useViewportStore(state => state.width);
    const height = useViewportStore(state => state.height);
    // Each node and the frame it is in (itself, for a frame): what of the nodes counts here.
    const shape = nodes.map(node => `${node.id}\t${node.parentId ?? node.id}`).join("\n");
    const shownRef = useRef<ReadonlySet<string> | undefined>(undefined);
    const shapeRef = useRef<string | undefined>(undefined);
    const sizeRef = useRef<Size | undefined>(undefined);
    // Where the last fit of the whole flow left the view, until something else moved it.
    const fittedRef = useRef<Viewport | undefined>(undefined);
    const fitWhole = useCallback(async () => {
        fittedRef.current = undefined;
        if (await fitView()) {
            fittedRef.current = getViewport();
        }
    }, [fitView, getViewport]);
    useEffect(() => {
        const before = sizeRef.current;
        sizeRef.current = { width, height };
        if (shape !== shapeRef.current) {
            shapeRef.current = shape;
            const lines = shape.split("\n").map(line => {
                const tab = line.indexOf("\t");
                return [line.slice(0, tab), line.slice(tab + 1)] as const;
            });
            const added = addedFrames(shownRef.current, lines);
            shownRef.current = new Set(lines.map(([id]) => id));
            if (added.length === 0) {
                void fitWhole();
            } else {
                fittedRef.current = undefined;
                void fitView({ nodes: added.map(id => ({ id })), maxZoom: 1 });
            }
            return;
        }
        const now = getViewport();
        if (
            before === undefined ||
            before.width === 0 ||
            before.height === 0 ||
            asFitted(now, fittedRef.current)
        ) {
            void fitWhole();
        } else {
            void setViewport(keptCentred(now, before, { width, height }));
        }
    }, [fitView, fitWhole, getViewport, setViewport, width, height, shape]);
    const onFitView = useCallback(() => {
        void fitWhole();
    }, [fitWhole]);
    return <Controls showInteractive={false} onFitView={onFitView} />;
}

interface Size {
    readonly width: number;
    readonly height: number;
}

/** Whether the view is still where a fit left it (``fitted``, if there was one since it last moved). */
export function asFitted(now: Viewport, fitted: Viewport | undefined): boolean {
    return (
        fitted !== undefined &&
        Math.abs(now.x - fitted.x) < 0.5 &&
        Math.abs(now.y - fitted.y) < 0.5 &&
        Math.abs(now.zoom - fitted.zoom) < 1e-3
    );
}

/** The view, on a canvas resized from ``before`` to ``after``: at its zoom, what was in its middle still there. */
export function keptCentred(view: Viewport, before: Size, after: Size): Viewport {
    return {
        x: view.x + (after.width - before.width) / 2,
        y: view.y + (after.height - before.height) / 2,
        zoom: view.zoom,
    };
}

/**
 * The frames of what is in ``nodes`` (each an id and its frame's) and was not
 * ``before``: none when there
 * was nothing before (a flow just opened), or when everything is new (another
 * flow), or when nothing is (a deletion): then the whole flow is fitted.
 */
export function addedFrames(
    before: ReadonlySet<string> | undefined,
    nodes: readonly (readonly [string, string])[],
): string[] {
    if (before === undefined) {
        return [];
    }
    const added = nodes.filter(([id]) => !before.has(id));
    return added.length === nodes.length ? [] : [...new Set(added.map(([, frame]) => frame))];
}

/** A participant's card: its mood, and what it said while it is the one speaking. */
function cardData(node: ParticipantNode, live: Live): CardData {
    const mood = live.moods.get(node.id) ?? "idle";
    const said = mood === "speaking" ? live.last?.text : undefined;
    return { node, mood, ...(said === undefined ? {} : { said }) };
}

/** The graph's nodes, placed, with the run's state in each. */
export function canvasNodes(graph: Graph, live: Live, placements?: Placements): CanvasNode[] {
    return layout(graph, placements).map((placed): CanvasNode => {
        const { node, x, y, width, height, parent } = placed;
        const common = {
            id: node.id,
            position: { x, y },
            width,
            height,
            // A node is drawn at the size the layout gives it. Saying so keeps where its handles
            // are when a new node object comes for it (each edit makes one): without it the
            // library measures it again and draws its edges a frame later, so they blink.
            measured: { width, height },
            ariaLabel: spoken(node, live),
            ...inFrame(parent),
        };
        switch (node.type) {
            case "participant":
                return { ...common, type: "participant", data: cardData(node, live) };
            case "frame": {
                const state = live.frames.get(node.id);
                return {
                    ...common,
                    type: "frame",
                    zIndex: -1,
                    data: { node, ...(state === undefined ? {} : { live: state }) },
                };
            }
            case "choose":
                return { ...common, type: "choose", data: { node } };
            case "start":
            case "end":
            case "router":
                return { ...common, type: node.type, data: { node } };
            case "trigger":
            case "publish":
                // Where the layout puts it: it has no place of its own to keep.
                return { ...common, type: node.type, data: { node }, draggable: false };
        }
    });
}

/** What a node drawn inside a frame (``parent``) says of it to the canvas: kept inside it. */
function inFrame(parent: string | undefined): { parentId?: string; extent?: "parent" } {
    return parent === undefined ? {} : { parentId: parent, extent: "parent" };
}

/** The graph's edges, as the canvas draws them. */
export function canvasEdges(graph: Graph, isPicked: (edge: GraphEdge) => boolean = NOTHING_PICKED): Edge[] {
    const names = new Map(graph.nodes.map(node => [node.id, nameOf(node)]));
    const frames = new Set(graph.nodes.filter(node => node.type === "frame").map(node => node.id));
    const row = new Map(
        graph.nodes.flatMap(node => {
            const at = rowPlace(node, graph);
            return at === undefined ? [] : [[node.id, at] as const];
        }),
    );
    return graph.edges.map(edge => {
        const label = labelOf(edge);
        const from = names.get(edge.source) ?? edge.source;
        const to = names.get(edge.target) ?? edge.target;
        return {
            id: edge.id,
            source: edge.source,
            target: edge.target,
            type: edge.kind === "handoff" || edge.kind === "candidate" ? "default" : "smoothstep",
            className: [
                "wz-edge",
                `wz-edge-${edge.kind}`,
                ...(edge.failure === true ? ["wz-edge-failure"] : []),
                ...(isPicked(edge) ? ["wz-picked"] : []),
            ].join(" "),
            markerEnd: { type: MarkerType.ArrowClosed },
            ariaLabel: `${KIND_WORDS[edge.kind]} from ${from} to ${to}${label === undefined ? "" : `: ${label}`}`,
            ...(label === undefined ? {} : { label }),
            ...frameHandles(edge, frames),
            ...rowHandles(edge, row),
        };
    });
}

/**
 * Which of a frame's handles an edge uses: the sequence joins frames side to
 * side; a call into a sub-conversation, and its return, use the frame's top.
 */
function frameHandles(
    edge: GraphEdge,
    frames: ReadonlySet<string>,
): { sourceHandle?: string; targetHandle?: string } {
    const sideways = edge.kind === "sequence" || edge.kind === "binding";
    return {
        ...(frames.has(edge.source)
            ? { sourceHandle: sideways ? FRAME_HANDLES.right : FRAME_HANDLES.topOut }
            : {}),
        ...(frames.has(edge.target)
            ? { targetHandle: sideways ? FRAME_HANDLES.left : FRAME_HANDLES.topIn }
            : {}),
    };
}

/** Where a node stands in its frame's row: its start stop, its cards, its end stop. */
interface RowPlace {
    readonly frame: string;
    /** The cards from 0, the start stop before them and the end stop after. */
    readonly index: number;
    /** Whether it is a card: a stop has no handle but its side's. */
    readonly card: boolean;
}

function rowPlace(node: GraphNode, graph: Graph): RowPlace | undefined {
    switch (node.type) {
        case "participant":
            return { frame: node.frame, index: node.index, card: true };
        case "start":
            return { frame: node.frame, index: -1, card: false };
        case "end": {
            const cards = graph.nodes.filter(n => n.type === "participant" && n.frame === node.frame);
            return { frame: node.frame, index: cards.length, card: false };
        }
        case "frame":
        case "router":
        case "choose":
        case "trigger":
        case "publish":
            return undefined;
    }
}

/**
 * Which handles an edge between two nodes of one row uses. Side to side suits
 * only the next one along: an edge back (or to itself) would run back along
 * the row, and one that skips a card would run behind it. An edge back goes
 * over the row, top to top; one that skips goes under it, bottom to bottom (a
 * stop's end of it stays at the stop's side).
 */
function rowHandles(
    edge: GraphEdge,
    row: ReadonlyMap<string, RowPlace>,
): { sourceHandle?: string; targetHandle?: string } {
    const from = row.get(edge.source);
    const to = row.get(edge.target);
    if (to === undefined || from?.frame !== to.frame) {
        return {};
    }
    if (to.index <= from.index) {
        return { sourceHandle: CARD_HANDLES.topOut, targetHandle: CARD_HANDLES.topIn };
    }
    if (to.index > from.index + 1) {
        return {
            ...(from.card ? { sourceHandle: CARD_HANDLES.bottomOut } : {}),
            ...(to.card ? { targetHandle: CARD_HANDLES.bottomIn } : {}),
        };
    }
    return {};
}

const KIND_WORDS: Readonly<Record<GraphEdge["kind"], string>> = {
    start: "Start",
    transition: "Transition",
    default: "Default",
    turn: "Next turn",
    candidate: "Candidate",
    return: "Return",
    handoff: "Handoff",
    sequence: "Then",
    binding: "wactorz",
};

function labelOf(edge: GraphEdge): string | undefined {
    const priority = edge.priority === undefined ? "" : ` · priority ${String(edge.priority)}`;
    if (edge.label === undefined) {
        return priority === "" ? undefined : priority.slice(3);
    }
    return `${edge.label}${priority}`;
}

/** A node as a screen reader names it. */
function spoken(node: GraphNode, live: Live): string {
    switch (node.type) {
        case "participant":
            return spokenCard(node, live);
        case "frame": {
            const state = live.frames.get(node.id);
            const turns =
                state === undefined ? "" : `, turn ${String(state.turns)} of ${String(node.maxTurns)}`;
            return `Conversation ${node.title}${turns}`;
        }
        case "choose":
            return `Choose the next speaker, by ${node.by}`;
        case "start":
            return "Start";
        case "end":
            return "End";
        case "router":
            return "Router";
        case "trigger":
            return `Runs on ${triggerLines(node).join(", ")}`;
        case "publish":
            return `Publishes to ${node.topic}`;
    }
}

/** A card as a screen reader names it: name, kind, and how it is doing in a run. */
function spokenCard(node: ParticipantNode, live: Live): string {
    const mood = MOOD_WORDS[live.moods.get(node.id) ?? "idle"];
    return `${node.data.name}, ${node.data.kind}${mood === "" ? "" : `, ${mood}`}`;
}

/** How an edge's ends are named. */
function nameOf(node: GraphNode): string {
    switch (node.type) {
        case "participant":
            return node.data.name;
        case "frame":
            return node.title;
        case "choose":
            return "the choice";
        case "start":
        case "end":
        case "router":
            return `the ${node.type}`;
        case "trigger":
            return "what starts a run";
        case "publish":
            return "what a run publishes";
    }
}
