/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined, example } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { canvasEdges, canvasNodes, edgePicker, labelsLast } from "./FlowCanvas";
import { flowGraph, type Graph } from "./graph";
import { liveOf } from "./live";

function parsed(doc: unknown): Flow | undefined {
    const result = parseFlow(doc);
    return result.ok ? result.flow : undefined;
}

const graph: Graph = {
    nodes: [{ type: "start", id: "start:c", frame: "frame:c" }],
    edges: [
        { id: "a", kind: "transition", source: "start:c", target: "elsewhere", priority: 5 },
        { id: "b", kind: "handoff", source: "x", target: "y" },
        { id: "c", kind: "default", source: "start:c", target: "start:c", label: "then", failure: true },
        { id: "d", kind: "turn", source: "x", target: "y", conversation: "c" },
    ],
};

test("an edge is labelled and named for a screen reader", () => {
    const [priority, handoff, failure, turn] = canvasEdges(graph);
    expect(priority).toMatchObject({
        label: "priority 5",
        type: "smoothstep",
        className: "wz-edge wz-edge-transition",
        ariaLabel: "Transition from the start to elsewhere: priority 5",
    });
    expect(handoff).toMatchObject({ type: "default", ariaLabel: "Handoff from x to y" });
    expect(handoff).not.toHaveProperty("label");
    expect(failure).toMatchObject({ label: "then", className: "wz-edge wz-edge-default wz-edge-failure" });
    expect(turn).toMatchObject({ className: "wz-edge wz-edge-turn", ariaLabel: "Next turn from x to y" });
});

test("frames are joined side to side in the sequence, and from the top by a call", () => {
    const frames: Graph = {
        nodes: [
            { type: "start", id: "start:a", frame: "frame:a" },
            { type: "start", id: "start:b", frame: "frame:b" },
        ],
        edges: [],
    };
    const withFrames: Graph = {
        nodes: [
            ...frames.nodes,
            ...(["a", "b"] as const).map(c => ({
                type: "frame" as const,
                id: `frame:${c}`,
                conversation: c,
                data: { participants: [], start: { speaker: "x", message: "" } },
                title: c,
                maxTurns: 10,
                chips: [],
                width: 0,
                facts: [],
            })),
        ],
        edges: [
            { id: "seq", kind: "sequence", source: "frame:a", target: "frame:b", label: "then" },
            { id: "call", kind: "transition", source: "start:a", target: "frame:b" },
            { id: "back", kind: "return", source: "frame:b", target: "start:a", label: "back" },
        ],
    };
    const [seq, call, back] = canvasEdges(withFrames);
    expect(seq).toMatchObject({
        sourceHandle: "out-right",
        targetHandle: "in-left",
        ariaLabel: "Then from a to b: then",
    });
    expect(call).toMatchObject({ targetHandle: "in-top" });
    expect(call).not.toHaveProperty("sourceHandle");
    expect(back).toMatchObject({ sourceHandle: "out-top" });
    expect(back).not.toHaveProperty("targetHandle");
});

test("an edge back along a row goes over it, and one that skips a card goes under it", () => {
    const card = (name: string, index: number, frame = "frame:c") => ({
        type: "participant" as const,
        id: `participant:${name}`,
        frame,
        conversation: "c",
        participant: name,
        data: { type: "llm" as const, name, kind: "llm" as const },
        canFinish: false,
        index,
    });
    const rows = {
        nodes: [card("a", 0), card("b", 1), card("c", 0, "frame:d"), card("e", 2)],
        edges: [
            { id: "on", kind: "transition", source: "participant:a", target: "participant:b" },
            { id: "back", kind: "transition", source: "participant:b", target: "participant:a" },
            { id: "self", kind: "handoff", source: "participant:b", target: "participant:b" },
            { id: "away", kind: "transition", source: "participant:b", target: "participant:c" },
            { id: "skip", kind: "handoff", source: "participant:a", target: "participant:e" },
        ],
    } as unknown as Graph;
    const [on, back, self, away, skip] = canvasEdges(rows);
    expect(on).not.toHaveProperty("sourceHandle");
    expect(back).toMatchObject({ sourceHandle: "out-top", targetHandle: "in-top" });
    expect(self).toMatchObject({ sourceHandle: "out-top", targetHandle: "in-top" });
    expect(away).not.toHaveProperty("targetHandle");
    expect(skip).toMatchObject({ sourceHandle: "out-bottom", targetHandle: "in-bottom" });
});

test("an edge from the start or to the end goes under the cards it skips", () => {
    const review = flowGraph(defined(parsed(example("review.waldiez")), "a flow"));
    const joined = (source: string, target: string) => {
        const edge = { id: "edge", kind: "transition" as const, source, target };
        const [drawn] = canvasEdges({ nodes: review.nodes, edges: [edge] });
        return [drawn?.sourceHandle, drawn?.targetHandle];
    };
    expect(joined("start:review", "participant:review:writer")).toEqual([undefined, undefined]);
    expect(joined("start:review", "participant:review:critic")).toEqual([undefined, "in-bottom"]);
    expect(joined("participant:review:writer", "end:review")).toEqual(["out-bottom", undefined]);
    expect(joined("participant:review:critic", "end:review")).toEqual([undefined, undefined]);
});

test("the longer an edge's label, the later it is drawn, so no other runs through it", () => {
    expect(labelsLast(canvasEdges(graph)).map(edge => edge.id)).toEqual(["b", "d", "c", "a"]);
});

test("each node says the size it is drawn at, so an edit does not make its edges blink", () => {
    const review = flowGraph(defined(parsed(example("review.waldiez")), "a flow"));
    for (const node of canvasNodes(review, liveOf(review, undefined))) {
        expect(node.measured).toEqual({ width: node.width, height: node.height });
    }
});

test("a picked edge is drawn as picked", () => {
    const [picked, other] = canvasEdges(graph, edge => edge.id === "a");
    expect(picked?.className).toBe("wz-edge wz-edge-transition wz-picked");
    expect(other?.className).toBe("wz-edge wz-edge-handoff");
});

test("a clicked edge is told of as the graph's edge it draws", () => {
    const told: string[] = [];
    edgePicker(graph, edge => told.push(edge.id))(undefined, { id: "b", source: "x", target: "y" });
    edgePicker(graph, undefined)(undefined, { id: "b", source: "x", target: "y" });
    expect(told).toEqual(["b"]);
});
