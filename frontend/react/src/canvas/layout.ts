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
import { isFramed, type FramedNode, type FrameNode, type Graph, type GraphNode } from "./graph";

export const CARD = { width: 184, height: 112 } as const;
export const STOP = { width: 56, height: 28 } as const;
export const CHOICE = { width: 152, height: 56 } as const;
export const ROUTER = { width: 20, height: 20 } as const;
/** The flow agent's trigger and publish nodes. */
export const BINDING = { width: 184, height: 92 } as const;
const GAP = 56;
const PAD = 28;
const HEADER = 60;
const FOOTER = 40;
const FRAME_GAP = 140;
const END_GAP = 200;
const BINDING_GAP = 120;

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

/** How many frames of the agent's sequence a row holds at most. */
export const ROW_FRAMES = 4;

/**
 * How wide a row of the agent's sequence grows at most (on the canvas, not
 * the window): a frame that would take it past this starts the next row, and
 * a row holds one frame at least. Frames of many participants go fewer to a
 * row (three group chats), and the incident example's three frames fit in one.
 */
export const ROW_WIDTH = 3600;

/**
 * Every node of ``graph``, placed. Frames come before what they hold, as the
 * canvas needs. The agent's sequence goes left to right, ``ROW_FRAMES`` to
 * a row and no wider than ``ROW_WIDTH``, and on in the row after, as text does. A conversation run only from
 * others goes beneath the row that calls it, under the first frame there that
 * does (or, when none of the sequence does, past the end of its last row).
 * The flow agent's trigger is before the sequence's first frame and its
 * publish node after the last, each level with its frame's cards.
 */
export function layout(graph: Graph, placements: Placements = NO_PLACEMENTS): Placed[] {
    const frames = graph.nodes
        .filter((n): n is FrameNode => n.type === "frame")
        .map(frame => measure(graph, frame, own(placements, frame.conversation)));
    const top = frames.filter(f => f.frame.step !== undefined);
    const called = frames.filter(f => f.frame.step === undefined);
    const rows = rowsOf(top);
    const lefts = leftsIn(rows);
    const rowOf = (measured: Measured): number => {
        const index = rows.findIndex(row => callerLeft(graph, measured.frame.id, row, lefts) !== undefined);
        return index === -1 ? rows.length - 1 : index;
    };
    const placed: Placed[] = [];
    let y = 0;
    rows.forEach((row, index) => {
        // Beneath this row: what it calls; beneath the last, too, what the sequence does not.
        const beneath = called.filter(measured => rowOf(measured) === index);
        y = placeRow(graph, { row, beneath, lefts, y }, placed);
    });
    return [...placed, ...placeBinding(graph, placed)];
}

/**
 * The flow agent's binding, beside the frames its edges join: the trigger left
 * of the first, the publish node right of the last. With no frame to join (the
 * sequence's are not drawn), left of where the sequence starts, one below the other.
 */
function placeBinding(graph: Graph, placed: readonly Placed[]): Placed[] {
    const frames = new Map(placed.flatMap(p => (p.node.type === "frame" ? [[p.node.id, p] as const] : [])));
    const middle = HEADER + CARD.height / 2 - BINDING.height / 2;
    return graph.nodes.flatMap((node): Placed[] => {
        if (node.type !== "trigger" && node.type !== "publish") {
            return [];
        }
        const edge = graph.edges.find(e => e.source === node.id || e.target === node.id);
        const end = node.type === "trigger" ? edge?.target : edge?.source;
        const joined = end === undefined ? undefined : frames.get(end);
        if (joined === undefined) {
            const y = node.type === "trigger" ? 0 : BINDING.height + PAD;
            return [{ node, x: -(BINDING.width + BINDING_GAP), y, ...BINDING }];
        }
        const x =
            node.type === "trigger"
                ? joined.x - BINDING.width - BINDING_GAP
                : joined.x + joined.width + BINDING_GAP;
        return [{ node, x, y: joined.y + middle, ...BINDING }];
    });
}

/** ``frames`` in rows of at most ``ROW_FRAMES`` and ``ROW_WIDTH``, one frame at least each; one row at least (empty with no frames). */
function rowsOf(frames: readonly Measured[]): Measured[][] {
    let row: Measured[] = [];
    const rows = [row];
    let width = 0;
    for (const measured of frames) {
        const wider = width + (row.length === 0 ? 0 : FRAME_GAP) + measured.width;
        if (row.length === ROW_FRAMES || (row.length > 0 && wider > ROW_WIDTH)) {
            row = [];
            rows.push(row);
            width = measured.width;
        } else {
            width = wider;
        }
        row.push(measured);
    }
    return rows;
}

/** Where each frame of the sequence starts in its row. */
function leftsIn(rows: readonly (readonly Measured[])[]): ReadonlyMap<string, number> {
    const lefts = new Map<string, number>();
    for (const row of rows) {
        let left = 0;
        for (const measured of row) {
            lefts.set(measured.frame.id, left);
            left += measured.width + FRAME_GAP;
        }
    }
    return lefts;
}

/** One row of the sequence at ``y``, and beneath it what it calls. */
interface SequenceRow {
    readonly row: readonly Measured[];
    readonly beneath: readonly Measured[];
    readonly lefts: ReadonlyMap<string, number>;
    readonly y: number;
}

/** Places ``at``'s row and what goes beneath it into ``placed``; where the next row starts. */
function placeRow(graph: Graph, at: SequenceRow, placed: Placed[]): number {
    const { row, beneath, lefts, y } = at;
    let left = 0;
    for (const measured of row) {
        placed.push(...placeFrame(measured, left, y));
        left += measured.width + FRAME_GAP;
    }
    const below = row.length === 0 ? y : y + Math.max(...row.map(f => f.height)) + FRAME_GAP;
    let next = 0;
    for (const measured of beneath) {
        const x = Math.max(next, callerLeft(graph, measured.frame.id, row, lefts) ?? left);
        placed.push(...placeFrame(measured, x, below));
        next = x + measured.width + FRAME_GAP;
    }
    return beneath.length === 0 ? below : below + Math.max(...beneath.map(f => f.height)) + FRAME_GAP;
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
    const held = graph.nodes.filter(isFramed).filter(n => n.frame === frame.id);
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

/** Where the first frame of ``row`` with an edge into ``frame`` starts (by ``lefts``), if one has. */
function callerLeft(
    graph: Graph,
    frame: string,
    row: readonly Measured[],
    lefts: ReadonlyMap<string, number>,
): number | undefined {
    const into = new Set(graph.edges.filter(e => e.target === frame).map(e => e.source));
    const caller = row.find(m => into.has(m.frame.id) || m.inside.some(p => into.has(p.node.id)));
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
