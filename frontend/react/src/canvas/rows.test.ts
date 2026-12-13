/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined, example } from "../../../testing/flows";
import { parseFlow } from "../flow";
import { canvasEdges, canvasNodes } from "./FlowCanvas";
import { flowGraph, type Graph, type GraphEdge } from "./graph";
import { CARD, layout, type Placed } from "./layout";
import { liveOf } from "./live";
import { LANE, rowPaths } from "./rows";

/** A frame of ``count`` cards (c0, c1…) between its stops, with ``edges`` given as [source, target, label]. */
function row(count: number, ...edges: (readonly [string, string, string?])[]): Graph {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    const { nodes } = flowGraph(parsed.flow);
    const card = defined(nodes.find(node => node.type === "participant"));
    const frame = defined(nodes.find(node => node.type === "frame"));
    const ends = { start: "start:review", end: "end:review" } as const;
    const idOf = (name: string): string => (name === "start" || name === "end" ? ends[name] : name);
    return {
        nodes: [
            { ...frame, width: count },
            { type: "start", id: ends.start, frame: frame.id },
            ...Array.from({ length: count }, (_, index) => ({ ...card, id: `c${String(index)}`, index })),
            { type: "end", id: ends.end, frame: frame.id },
        ],
        edges: edges.map(([source, target, label], at): GraphEdge => {
            const edge = { kind: "transition" as const, source: idOf(source), target: idOf(target) };
            return { ...edge, id: `e${String(at)}`, ...(label === undefined ? {} : { label }) };
        }),
    };
}

function placed(graph: Graph): (id: string) => Placed {
    const all = layout(graph);
    return id =>
        defined(
            all.find(p => p.node.id === id),
            id,
        );
}

function lanes(graph: Graph): string[] {
    const paths = rowPaths(graph);
    return graph.edges.map(edge => {
        const { way, lane } = defined(paths.get(edge.id));
        return `${way} ${String(lane)}`;
    });
}

test("edges that would hide one another's labels take a lane each, the shortest nearest the cards", () => {
    const graph = row(4, ["c3", "c0"], ["c3", "c1", "one"], ["c3", "c2", "two"], ["c1", "c0", "back"]);
    expect(lanes(graph)).toEqual(["over 2", "over 1", "over 0", "over 0"]);
    const offsets = canvasEdges(graph).map(edge => ("pathOptions" in edge ? edge.pathOptions : undefined));
    expect(offsets).toEqual([
        { offset: LANE.first + 2 * LANE.step },
        { offset: LANE.first + LANE.step },
        undefined,
        undefined,
    ]);
});

test("edges into one card join in one lane, unless one of them has a label", () => {
    expect(lanes(row(4, ["c0", "c3"], ["c1", "c3"]))).toEqual(["under 0", "under 0"]);
    expect(lanes(row(4, ["c0", "c3"], ["c1", "c3", "why"]))).toEqual(["under 1", "under 0"]);
    expect(lanes(row(4, ["c0", "c3", "why"], ["c1", "c3"]))).toEqual(["under 1", "under 0"]);
});

test("a row leaves room for the lanes over and under it, and its frame's sides stay level with it", () => {
    const plain = row(4, ["c1", "c0"]);
    const over = row(4, ["c3", "c0", "a"], ["c3", "c1", "b"]);
    const under = row(4, ["c0", "c2", "a"], ["c0", "c3", "b"]);
    const frame = "frame:review";
    const top = placed(plain)("c0").y;
    expect(placed(over)("c0").y).toBe(top + LANE.step);
    expect(placed(under)("c0").y).toBe(top);
    for (const taller of [over, under]) {
        expect(placed(taller)(frame).height).toBe(placed(plain)(frame).height + LANE.step);
    }
    const drawn = defined(canvasNodes(over, liveOf(over, undefined)).find(node => node.id === frame));
    expect(drawn.style).toEqual({ "--wz-row": `${String(top + LANE.step + CARD.height / 2)}px` });
});

test("cards stand apart for the label between them, and the end stop for its own", () => {
    const gap = (graph: Graph): number => placed(graph)("c1").x - placed(graph)("c0").x - CARD.width;
    const last = (graph: Graph): number => placed(graph)("end:review").x - placed(graph)("c1").x;
    const plain = row(2, ["c0", "c1"], ["c1", "end"]);
    const label = "said a good deal more than that";
    expect(gap(row(2, ["c0", "c1", label], ["c0", "c1", "less"]))).toBeGreaterThan(gap(plain) + 100);
    expect(last(row(2, ["c1", "end", "short"]))).toBe(last(plain));
    expect(last(row(2, ["c1", "end", label]))).toBeGreaterThan(last(plain));
});

test("what comes from beneath the row goes up into a card from under it, and to the end past the cards", () => {
    const parsed = parseFlow(example("review.waldiez"));
    const { nodes } = flowGraph(defined(parsed.ok ? parsed.flow : undefined));
    const frame = "frame:review";
    const router = { type: "router" as const, id: "router", frame };
    const choose = { type: "choose" as const, id: "choose", frame, by: "random", index: 0 };
    const edge = (source: string, target: string): GraphEdge => ({
        id: `${source} ${target}`,
        kind: "default",
        source,
        target,
    });
    const card = "participant:review:writer";
    const [up, picked, out, across] = canvasEdges({
        nodes: [...nodes, router, choose],
        edges: [
            edge("router", card),
            edge("choose", card),
            edge("router", "end:review"),
            edge("router", "choose"),
        ],
    });
    expect(up).toMatchObject({ targetHandle: "in-bottom" });
    expect(picked).toMatchObject({ targetHandle: "in-bottom" });
    expect(out).toMatchObject({ pathOptions: { stepPosition: 1 } });
    expect(out).not.toHaveProperty("targetHandle");
    expect(across).not.toHaveProperty("targetHandle");
});
