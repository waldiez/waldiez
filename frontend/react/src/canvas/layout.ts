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
 * The positions a file keeps under `ui.conversations` are the editor's to define and
 * are not read yet.
 */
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

/**
 * Every node of ``graph``, placed. Frames come before what they hold, as the
 * canvas needs. The agent's sequence is the top row, left to right; a
 * conversation run only from others goes in the row beneath, under the first
 * frame of the sequence that calls it (or past the end, when none does).
 */
export function layout(graph: Graph): Placed[] {
    const frames = graph.nodes
        .filter((n): n is FrameNode => n.type === "frame")
        .map(frame => measure(graph, frame));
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

/** A frame with its size, what it holds, and where things go inside it. */
interface Measured {
    readonly frame: FrameNode;
    readonly held: readonly FramedNode[];
    readonly width: number;
    readonly height: number;
    readonly row: Row;
}

function measure(graph: Graph, frame: FrameNode): Measured {
    const held = graph.nodes.filter((n): n is FramedNode => n.type !== "frame" && n.frame === frame.id);
    const choices = held.filter(n => n.type === "choose").length;
    const routed = choices > 0 || held.some(n => n.type === "router");
    const cards = Math.max(frame.width, 1);
    // The end stop sits further out than the gap between cards: an edge into it carries a label.
    const end = held.some(n => n.type === "end") ? END_GAP + STOP.width : 0;
    const rowWidth = STOP.width + GAP + cards * CARD.width + (cards - 1) * GAP + end;
    const lowerWidth = ROUTER.width + GAP + choices * (CHOICE.width + GAP);
    const lower = HEADER + CARD.height + GAP;
    return {
        frame,
        held,
        width: PAD * 2 + Math.max(rowWidth, lowerWidth),
        height: (routed ? lower + CHOICE.height : HEADER + CARD.height) + FOOTER + PAD,
        row: { middle: HEADER + CARD.height / 2, lower, first: PAD + STOP.width + GAP, cards },
    };
}

/** A frame at (x, y), and what it holds placed inside it. */
function placeFrame(measured: Measured, x: number, y: number): Placed[] {
    const { frame, held, width, height, row } = measured;
    return [
        { node: frame, x, y, width, height },
        ...held.map(node => ({ ...place(node, row), parent: frame.id })),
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
    const caller = top.find(m => into.has(m.frame.id) || m.held.some(n => into.has(n.id)));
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
