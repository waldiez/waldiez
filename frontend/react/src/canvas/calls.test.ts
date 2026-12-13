/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined, example } from "../../../testing/flows";
import { parseFlow } from "../flow";
import { callEnds, type Ends } from "./calls";
import { flowGraph, type Graph, type GraphEdge } from "./graph";
import { LANE } from "./rows";

/** Two cards and a router in a frame that calls others, with ``edges`` given as [source, target, label]. */
function calling(...edges: (readonly [string, string, string?, GraphEdge["kind"]?])[]): Graph {
    const parsed = parseFlow(example("review.waldiez"));
    const { nodes } = flowGraph(defined(parsed.ok ? parsed.flow : undefined));
    const card = defined(nodes.find(node => node.type === "participant"));
    const frame = defined(nodes.find(node => node.type === "frame"));
    return {
        nodes: [
            ...["main", "a", "b"].map(id => ({ ...frame, id })),
            { ...card, id: "x", frame: "main" },
            { ...card, id: "y", frame: "main" },
            { type: "router", id: "router", frame: "main" },
        ],
        edges: edges.map(([source, target, label, kind = "transition"], at): GraphEdge => {
            const edge = { id: `e${String(at)}`, kind, source, target, conversation: "main" };
            return { ...edge, ...(label === undefined ? {} : { label }) };
        }),
    };
}

function endsOf(graph: Graph): (Ends | undefined)[] {
    const ends = callEnds(graph);
    return graph.edges.map(edge => ends.get(edge.id));
}

/** How far up from the called frame an edge runs, as a share of the way to the card. */
function heights(graph: Graph): number[] {
    return endsOf(graph).map((ends, at) => {
        const path = defined(defined(ends).pathOptions);
        if (!("stepPosition" in path)) {
            throw new Error("it joins two frames");
        }
        const from = defined(graph.edges[at]).source;
        return from === "a" || from === "b" ? path.stepPosition : 1 - path.stepPosition;
    });
}

test("a call leaves a card from under it, and its way back comes up into one", () => {
    const [out, back, routed, inside] = endsOf(calling(["x", "a"], ["a", "y"], ["router", "b"], ["x", "y"]));
    expect(out).toMatchObject({ sourceHandle: "out-bottom", targetHandle: "in-top" });
    expect(back).toMatchObject({ sourceHandle: "out-top", targetHandle: "in-bottom" });
    expect(routed).toMatchObject({ targetHandle: "in-top" });
    expect(routed).not.toHaveProperty("sourceHandle");
    expect(inside).toBeUndefined();
});

test("the calls of a conversation each run at a height of their own, but for those that say the same", () => {
    const some = heights(calling(["x", "a"], ["a", "y", "back"], ["x", "b", "why"], ["a", "y", "back"]));
    expect(some[0]).toBe(0);
    expect(defined(some[1])).toBeGreaterThan(0.1);
    expect(defined(some[2])).toBeGreaterThan(defined(some[1]) + 0.1);
    expect(some[3]).toBe(some[1]);
});

test("however many calls there are, they run in the gap between the frames", () => {
    const many = heights(calling(...Array.from({ length: 12 }, (_, at) => ["x", "a", String(at)] as const)));
    expect(new Set(many).size).toBe(12);
    expect(Math.max(...many)).toBeLessThan(0.7);
});

test("from one called frame to the next, the way is over both, in its lane", () => {
    const [, chained] = endsOf(calling(["x", "a"], ["a", "b", "back", "return"]));
    expect(chained).toEqual({
        sourceHandle: "out-top",
        targetHandle: "in-top",
        pathOptions: { offset: LANE.first + LANE.step },
    });
});

test("the calls of another conversation have lanes of their own", () => {
    const graph = calling(["x", "a"], ["y", "b"]);
    const [first, second] = graph.edges;
    const apart = { ...graph, edges: [defined(first), { ...defined(second), conversation: "other" }] };
    expect(heights(graph)[1]).toBeGreaterThan(0);
    expect(heights(apart)).toEqual([0, 0]);
});
