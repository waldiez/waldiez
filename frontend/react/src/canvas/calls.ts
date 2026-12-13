/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * How the edges between frames run: into a sub-conversation, back out of it,
 * and from one to the next.
 *
 * The sequence joins frames side to side. A call leaves a card from under it
 * and enters the frame from above; its way back does the reverse. Between the
 * two they run along the gap over the called frame, where the calls of one
 * conversation each take a lane, so that none hides another's label.
 */
import type { Graph, GraphEdge, GraphNode } from "./graph";
import { CARD_HANDLES, FRAME_HANDLES } from "./nodes";
import { labelOf, LANE } from "./rows";

/** Where an edge's ends are on its nodes, and how it runs between them. */
export interface Ends {
    readonly sourceHandle?: string;
    readonly targetHandle?: string;
    readonly pathOptions?: { readonly offset: number } | { readonly stepPosition: number };
}

/** How much of the way from a card to the frame it calls the lanes take, and how far apart two are at most. */
const LANES = { share: 0.7, step: 0.14 } as const;

/** The ends of each edge that joins a frame, by the edge's id. */
export function callEnds(graph: Graph): ReadonlyMap<string, Ends> {
    const types = new Map(graph.nodes.map(node => [node.id, node.type]));
    const isFrame: IsFrame = id => types.get(id) === "frame";
    const joining = graph.edges.filter(edge => isFrame(edge.source) || isFrame(edge.target));
    const [sideways, calls] = [joining.filter(isSideways), joining.filter(edge => !isSideways(edge))];
    const ends = new Map(sideways.map(edge => [edge.id, sideEnds(edge, isFrame)]));
    for (const caller of new Set(calls.map(edge => edge.conversation))) {
        const made = calls.filter(edge => edge.conversation === caller);
        // Edges that say the same from one node to another are drawn as one.
        const lanes = [...new Set(made.map(sameAs))];
        const step = Math.min(LANES.step, LANES.share / lanes.length);
        for (const edge of made) {
            ends.set(edge.id, {
                ...handle(
                    "sourceHandle",
                    types.get(edge.source),
                    FRAME_HANDLES.topOut,
                    CARD_HANDLES.bottomOut,
                ),
                ...handle("targetHandle", types.get(edge.target), FRAME_HANDLES.topIn, CARD_HANDLES.bottomIn),
                pathOptions: lanePath(edge, isFrame, lanes.indexOf(sameAs(edge)), step),
            });
        }
    }
    return ends;
}

type IsFrame = (id: string) => boolean;

function isSideways(edge: GraphEdge): boolean {
    return edge.kind === "sequence" || edge.kind === "binding";
}

function sideEnds(edge: GraphEdge, isFrame: IsFrame): Ends {
    return {
        ...(isFrame(edge.source) ? { sourceHandle: FRAME_HANDLES.right } : {}),
        ...(isFrame(edge.target) ? { targetHandle: FRAME_HANDLES.left } : {}),
    };
}

/** The handle an edge uses on a node of ``type``; a stop, router or choice has only its side's. */
function handle(
    end: "sourceHandle" | "targetHandle",
    type: GraphNode["type"] | undefined,
    frame: string,
    card: string,
): Ends {
    if (type === "frame") {
        return { [end]: frame };
    }
    return type === "participant" ? { [end]: card } : {};
}

/** Lane 0 is the nearest to the called frame, which is an edge's end, its start, or both. */
function lanePath(
    edge: GraphEdge,
    isFrame: IsFrame,
    lane: number,
    step: number,
): { offset: number } | { stepPosition: number } {
    if (isFrame(edge.source) && isFrame(edge.target)) {
        return { offset: LANE.first + lane * LANE.step };
    }
    return { stepPosition: isFrame(edge.source) ? lane * step : 1 - lane * step };
}

function sameAs(edge: GraphEdge): string {
    return [edge.source, edge.target, labelOf(edge) ?? ""].join("\n");
}
