/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * How the edges of one frame's row of cards run, so that none hides another.
 *
 * Side to side suits only the next node along: an edge back (or to itself)
 * would run back along the row, and one that skips a card would run behind it.
 * An edge back goes over the row, and one that skips goes under it. Those that
 * would run along one another, or over one another's label, each take a lane:
 * the shortest the nearest to the cards. An edge to the next card carries its
 * label between the two, so the gap there is as wide as the label needs. An edge
 * from beneath the row (its frame's router, or a choice) comes up into a card
 * from under it, and to the end stop past the cards.
 */
import { known } from "../flow";
import type { Graph, GraphEdge, GraphNode } from "./graph";

/** How far from the cards the first lane runs, and the next ones from it. */
export const LANE = { first: 20, step: 22 } as const;

/** Which way an edge runs along its row or up into it, and in which lane from 0 (over and under it). */
export interface RowPath {
    readonly way: "next" | "over" | "under" | "up";
    readonly lane: number;
    /** Whether each end is a card: a stop has no handle but its side's. */
    readonly fromCard: boolean;
    readonly toCard: boolean;
}

/** Where a node stands in its frame's row: the cards from 0, the start stop before them, the end stop after. */
interface RowPlace {
    readonly frame: string;
    readonly index: number;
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

/** An edge between two nodes of one row. */
interface InRow {
    readonly edge: GraphEdge;
    readonly frame: string;
    readonly from: RowPlace;
    readonly to: RowPlace;
    readonly way: Exclude<RowPath["way"], "up">;
}

function inRows(graph: Graph): InRow[] {
    const places = new Map(graph.nodes.map(node => [node.id, rowPlace(node, graph)]));
    return graph.edges.flatMap(edge => {
        const from = places.get(edge.source);
        const to = places.get(edge.target);
        if (to === undefined || from?.frame !== to.frame) {
            return [];
        }
        const way = to.index <= from.index ? "over" : to.index > from.index + 1 ? "under" : "next";
        return [{ edge, frame: from.frame, from, to, way }];
    });
}

/** Whether an edge is drawn as a curve, which takes no lane: a handoff, or a choice's candidate. */
export function isCurved(edge: GraphEdge): boolean {
    return edge.kind === "handoff" || edge.kind === "candidate";
}

/** What a run covers of its row, in cards: an edge leaves a card left of its middle, and enters right of it. */
function span({ from, to }: InRow): readonly [number, number] {
    const ends = [from.index + (from.card ? 0.35 : 0), to.index + (to.card ? 0.65 : 0)] as const;
    return [Math.min(...ends), Math.max(...ends)];
}

/** Whether two runs in one lane would hide something: edges to one node may join, when neither has a label. */
function collide(a: InRow, b: InRow): boolean {
    const [aLeft, aRight] = span(a);
    const [bLeft, bRight] = span(b);
    const joins =
        a.edge.target === b.edge.target && labelOf(a.edge) === undefined && labelOf(b.edge) === undefined;
    return !joins && aLeft < bRight && bLeft < aRight;
}

/** How each edge within a row runs, by its id; an edge that leaves its row is not here. */
export function rowPaths(graph: Graph): ReadonlyMap<string, RowPath> {
    const length = (run: InRow): number => span(run)[1] - span(run)[0];
    const found = new Map<string, RowPath>();
    const taken: { readonly run: InRow; readonly lane: number }[] = [];
    for (const run of inRows(graph).toSorted((a, b) => length(a) - length(b))) {
        let lane = 0;
        if (run.way !== "next" && !isCurved(run.edge)) {
            const beside = taken.filter(
                other =>
                    other.run.frame === run.frame && other.run.way === run.way && collide(other.run, run),
            );
            lane = Math.max(-1, ...beside.map(other => other.lane)) + 1;
            taken.push({ run, lane });
        }
        found.set(run.edge.id, { way: run.way, lane, fromCard: run.from.card, toCard: run.to.card });
    }
    for (const [id, toCard] of fromBeneath(graph)) {
        found.set(id, { way: "up", lane: 0, fromCard: false, toCard });
    }
    return found;
}

/** The edges into a row from beneath it, in its frame: each one's id, and whether it goes to a card. */
function fromBeneath(graph: Graph): (readonly [string, boolean])[] {
    const beneath = new Map(
        graph.nodes.flatMap(node =>
            node.type === "router" || node.type === "choose" ? [[node.id, node.frame] as const] : [],
        ),
    );
    const places = new Map(graph.nodes.map(node => [node.id, rowPlace(node, graph)]));
    return graph.edges.flatMap(edge => {
        const to = places.get(edge.target);
        return to !== undefined && beneath.get(edge.source) === to.frame ? [[edge.id, to.card] as const] : [];
    });
}

/** What the runs of one frame's row need around its cards. */
export interface Room {
    /** How much more than one lane takes, over the row and under it. */
    readonly over: number;
    readonly under: number;
    /** How wide the label is, of the edge into the node at an index of the row (its cards, then its end stop). */
    readonly labels: ReadonlyMap<number, number>;
}

/** The room ``frame``'s row needs, for the ``paths`` of its edges. */
export function roomOf(graph: Graph, frame: string, paths: ReadonlyMap<string, RowPath>): Room {
    const extra = { over: 0, under: 0, next: 0 };
    const labels = new Map<number, number>();
    for (const { edge, to, way } of inRows(graph).filter(run => run.frame === frame)) {
        extra[way] = Math.max(extra[way], known(paths, edge.id).lane * LANE.step);
        const label = labelOf(edge);
        if (way === "next" && label !== undefined) {
            labels.set(to.index, Math.max(labels.get(to.index) ?? 0, labelWidth(label)));
        }
    }
    return { over: extra.over, under: extra.under, labels };
}

/** About how wide the canvas draws ``label``, its box included. */
export function labelWidth(label: string): number {
    return label.length * 6 + 8;
}

/** What an edge says on the canvas: its label, and its priority when it has one. */
export function labelOf(edge: GraphEdge): string | undefined {
    const priority = edge.priority === undefined ? "" : ` · priority ${String(edge.priority)}`;
    if (edge.label === undefined) {
        return priority === "" ? undefined : priority.slice(3);
    }
    return `${edge.label}${priority}`;
}
