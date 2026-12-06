/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Where each node of a flow's graph is drawn.
 *
 * A layout of its own, the same for the same flow every time: frames left to
 * right in the order a run goes through them, each holding its participants in
 * a row, its start stop before them, its end stop after them, and its router
 * and choices in a row beneath. A node inside a frame is placed relative to
 * the frame, as the canvas library draws a frame's children.
 *
 * What a file keeps under `ui.conversations` (where an editor's reader moved
 * things) wins: a frame at its own place, a node inside one at its place in it.
 * A frame grows to hold what was moved inside it. What has no place of its own,
 * or a place that is not one, is laid out as above; a frame moved elsewhere
 * leaves the others where they were.
 */
import type { FramePlacement, Id, Point } from "../flow";
import { own } from "../flow";
import type { FramedNode, FrameNode, Graph, GraphNode } from "./graph";

export const CARD = { width: 184, height: 112 } as const;
export const STOP = { width: 56, height: 28 } as const;
export const CHOICE = { width: 152, height: 56 } as const;
export const ROUTER = { width: 20, height: 20 } as const;
const GAP = 56;
const PAD = 28;
const HEADER = 60;
const FOOTER = 40;
const FRAME_GAP = 140;
const END_GAP = 200;

/** A node's place: relative to its frame for what is inside one. */
export interface Placed {
    readonly node: GraphNode;
    readonly x: number;
    readonly y: number;
    readonly width: number;
    readonly height: number;
    /** The frame it is drawn inside, if any. */
    readonly parent?: string;
}

/** Where an editor put each conversation's frame, and what is in it: `ui.conversations`. */
export type Placements = Readonly<Record<Id, FramePlacement>>;

const NO_PLACEMENTS: Placements = {};

/**
 * Every node of ``graph``, placed. Frames come before what they hold, as the
 * canvas needs. The agent's sequence is the top row, left to right; a
 * conversation run only from others goes in the row beneath, under the first
 * frame of the sequence that calls it (or past the end, when none does).
 */
export function layout(graph: Graph, placements: Placements = NO_PLACEMENTS): Placed[] {
    const frames = graph.nodes
        .filter((n): n is FrameNode => n.type === "frame")
        .map(frame => measure(graph, frame, own(placements, frame.conversation)));
    const top = frames.filter(f => f.frame.step !== undefined);
    const placed: Placed[] = [];
    const lefts = new Map<string, number>();
    let left = 0;
    for (const measured of top) {
        lefts.set(measured.frame.id, left);
        placed.push(...placeFrame(measured, left, 0));
        left += measured.width + FRAME_GAP;
    }
    const below = top.length === 0 ? 0 : Math.max(...top.map(f => f.height)) + FRAME_GAP;
    let next = 0;
    for (const measured of frames.filter(f => f.frame.step === undefined)) {
        const x = Math.max(next, callerLeft(graph, measured.frame.id, top, lefts) ?? left);
        placed.push(...placeFrame(measured, x, below));
        next = x + measured.width + FRAME_GAP;
    }
    return placed;
}

/**
 * The name a node inside a frame has in `ui.conversations.<id>.nodes`: a
 * participant's id, else `@` and its kind (no id holds an `@`). A choice is
 * named for the transition it is the target of, as its node is.
 */
export function placeName(node: FramedNode): string {
    switch (node.type) {
        case "participant":
            return node.participant;
        case "choose": {
            // `choose:<leg kind>:<conversation>:<rest>`: the conversation is the frame's already.
            const [, kind = "", , ...rest] = node.id.split(":");
            return ["@choose", kind, ...rest].join(":");
        }
        case "start":
        case "end":
        case "router":
            return `@${node.type}`;
    }
}

/** A frame with its size, what it holds placed inside it, and its own place, if it has one. */
interface Measured {
    readonly frame: FrameNode;
    readonly inside: readonly Placed[];
    readonly width: number;
    readonly height: number;
    readonly at: Point | undefined;
}

function measure(graph: Graph, frame: FrameNode, placement: FramePlacement | undefined): Measured {
    const held = graph.nodes.filter((n): n is FramedNode => n.type !== "frame" && n.frame === frame.id);
    const choices = held.filter(n => n.type === "choose").length;
    const routed = choices > 0 || held.some(n => n.type === "router");
    const cards = Math.max(frame.width, 1);
    // The end stop sits further out than the gap between cards: an edge into it carries a label.
    const end = held.some(n => n.type === "end") ? END_GAP + STOP.width : 0;
    const rowWidth = STOP.width + GAP + cards * CARD.width + (cards - 1) * GAP + end;
    const lowerWidth = ROUTER.width + GAP + choices * (CHOICE.width + GAP);
    const lower = HEADER + CARD.height + GAP;
    const row = { middle: HEADER + CARD.height / 2, lower, first: PAD + STOP.width + GAP, cards };
    const inside = held.map(node => moved(place(node, row), placement?.nodes));
    return {
        frame,
        inside,
        // Big enough for what it holds where it was put, and never smaller than its own layout.
        width: Math.max(PAD * 2 + Math.max(rowWidth, lowerWidth), ...inside.map(p => p.x + p.width + PAD)),
        height: Math.max(
            (routed ? lower + CHOICE.height : HEADER + CARD.height) + FOOTER + PAD,
            ...inside.map(p => p.y + p.height + FOOTER + PAD),
        ),
        at: pointOf(placement),
    };
}

/** ``placed`` where its frame's placement puts it, when it does; never above or left of the frame. */
function moved(placed: Placed, nodes: FramePlacement["nodes"]): Placed {
    const point = pointOf(own(nodes, placeName(placed.node as FramedNode)));
    return point === undefined
        ? placed
        : { ...placed, x: Math.max(0, point.x), y: Math.max(HEADER, point.y) };
}

/** A placement's point, when it has one: a file is the editor's, and may say anything. */
function pointOf(value: Partial<Point> | undefined): Point | undefined {
    const { x, y } = value ?? {};
    return typeof x === "number" && typeof y === "number" && Number.isFinite(x) && Number.isFinite(y)
        ? { x, y }
        : undefined;
}

/** A frame at its own place, else at (x, y), and what it holds inside it. */
function placeFrame(measured: Measured, x: number, y: number): Placed[] {
    const { frame, inside, width, height, at } = measured;
    return [
        { node: frame, x: at?.x ?? x, y: at?.y ?? y, width, height },
        ...inside.map(placed => ({ ...placed, parent: frame.id })),
    ];
}

/** Where the first frame of the top row with an edge into ``frame`` starts, if one has. */
function callerLeft(
    graph: Graph,
    frame: string,
    top: readonly Measured[],
    lefts: ReadonlyMap<string, number>,
): number | undefined {
    const into = new Set(graph.edges.filter(e => e.target === frame).map(e => e.source));
    const caller = top.find(m => into.has(m.frame.id) || m.inside.some(p => into.has(p.node.id)));
    return caller === undefined ? undefined : lefts.get(caller.frame.id);
}

/** Where things go inside one frame. */
interface Row {
    /** The middle of the participants' row, which the stops sit on. */
    readonly middle: number;
    /** The top of the row beneath, of the router and choices. */
    readonly lower: number;
    /** Where the first card starts. */
    readonly first: number;
    /** How many cards the row holds. */
    readonly cards: number;
}

/** A node inside a frame, where its kind goes. */
function place(node: FramedNode, row: Row): Placed {
    const step = CARD.width + GAP;
    switch (node.type) {
        case "start":
            return { node, x: PAD, y: row.middle - STOP.height / 2, ...STOP };
        case "participant":
            return { node, x: row.first + node.index * step, y: HEADER, ...CARD };
        case "end":
            return {
                node,
                x: row.first + row.cards * step - GAP + END_GAP,
                y: row.middle - STOP.height / 2,
                ...STOP,
            };
        case "router": {
            const x = PAD + (STOP.width - ROUTER.width) / 2;
            return { node, x, y: row.lower + (CHOICE.height - ROUTER.height) / 2, ...ROUTER };
        }
        case "choose":
            return { node, x: row.first + node.index * (CHOICE.width + GAP), y: row.lower, ...CHOICE };
    }
}
