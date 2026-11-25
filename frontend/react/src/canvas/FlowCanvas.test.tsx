/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { canvasEdges } from "./FlowCanvas";
import type { Graph } from "./graph";

const graph: Graph = {
    nodes: [{ type: "start", id: "start:c", frame: "frame:c" }],
    edges: [
        { id: "a", kind: "transition", source: "start:c", target: "elsewhere", priority: 5 },
        { id: "b", kind: "handoff", source: "x", target: "y" },
        { id: "c", kind: "default", source: "start:c", target: "start:c", label: "then", failure: true },
    ],
};

test("an edge is labelled and named for a screen reader", () => {
    const [priority, handoff, failure] = canvasEdges(graph);
    expect(priority).toMatchObject({
        label: "priority 5",
        type: "smoothstep",
        className: "wz-edge wz-edge-transition",
        ariaLabel: "Transition from the start to elsewhere: priority 5",
    });
    expect(handoff).toMatchObject({ type: "default", ariaLabel: "Handoff from x to y" });
    expect(handoff).not.toHaveProperty("label");
    expect(failure).toMatchObject({ label: "then", className: "wz-edge wz-edge-default wz-edge-failure" });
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
