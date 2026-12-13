/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined, example, put, type Json } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { flowGraph, type FramedNode } from "./graph";
import { CARD, layout, placeName, ROW_FRAMES, ROW_WIDTH, type Placed } from "./layout";

function load(name: string, ...edits: [string, Json][]): Flow {
    const data = example(name);
    for (const [path, value] of edits) {
        put(data, path, value);
    }
    const parsed = parseFlow(data);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

function placedOf(flow: Flow): Map<string, Placed> {
    return new Map(layout(flowGraph(flow)).map(p => [p.node.id, p]));
}

function at(placed: Map<string, Placed>, id: string): Placed {
    return defined(placed.get(id), id);
}

test("a frame holds its row: start, cards in turn order, then the end", () => {
    const placed = placedOf(load("review.waldiez"));
    const frame = at(placed, "frame:review");
    const [start, writer, critic, end] = [
        "start:review",
        "participant:review:writer",
        "participant:review:critic",
        "end:review",
    ].map(id => at(placed, id));
    expect(frame).toMatchObject({ x: 0, y: 0 });
    expect(frame.parent).toBeUndefined();
    for (const inside of [start, writer, critic, end]) {
        expect(inside?.parent).toBe("frame:review");
    }
    expect(defined(start).x).toBeLessThan(defined(writer).x);
    expect(defined(writer).x + CARD.width).toBeLessThan(defined(critic).x);
    expect(defined(critic).x + CARD.width).toBeLessThan(defined(end).x);
    expect(defined(end).x + defined(end).width).toBeLessThan(frame.width);
});

test("frames come before what they hold", () => {
    const placed = layout(flowGraph(load("support.waldiez")));
    const order = placed.map(p => p.node.id);
    for (const [i, p] of placed.entries()) {
        if (p.parent !== undefined) {
            expect(order.indexOf(p.parent), p.node.id).toBeLessThan(i);
        }
    }
});

test("the sequence runs left to right; a sub-conversation sits under the frame that calls it", () => {
    const placed = placedOf(load("incident.waldiez"));
    const [investigate, rootcause, postmortem, status] = [
        "investigate",
        "rootcause",
        "postmortem",
        "status-check",
    ].map(c => at(placed, `frame:${c}`));
    expect([investigate, rootcause, postmortem].map(f => f?.y)).toEqual([0, 0, 0]);
    expect(defined(investigate).x).toBeLessThan(defined(rootcause).x);
    expect(defined(rootcause).x).toBeLessThan(defined(postmortem).x);
    expect(status?.x).toBe(investigate?.x);
    expect(defined(status).y).toBeGreaterThan(
        Math.max(...[investigate, rootcause, postmortem].map(f => defined(f).height)),
    );
});

test("a conversation nobody in the sequence calls goes past its end, and two beneath never overlap", () => {
    const placed = placedOf(
        load("support.waldiez", [
            "conversations.aside",
            { participants: ["checker"], start: { speaker: "checker", message: "hi" } },
        ]),
    );
    const desk = at(placed, "frame:desk");
    const status = at(placed, "frame:status-check");
    const aside = at(placed, "frame:aside");
    expect(status.x).toBe(desk.x);
    expect(aside.y).toBe(status.y);
    expect(aside.x).toBeGreaterThanOrEqual(desk.x + desk.width);
    expect(aside.x).toBeGreaterThan(status.x + status.width);
});

test("with no sequence to draw, every frame is in the first row", () => {
    const placed = placedOf(load("review.waldiez", ["agent.entry", "nowhere"]));
    expect(at(placed, "frame:review")).toMatchObject({ x: 0, y: 0 });
});

test("a frame is only as tall and wide as what it holds", () => {
    const plain = at(placedOf(load("review.waldiez", ["conversations.review.routing", {}])), "frame:review");
    const routed = at(placedOf(load("review.waldiez")), "frame:review");
    const choosing = at(
        placedOf(
            load("review.waldiez", [
                "conversations.review.routing",
                { default: { kind: "choose", among: ["writer", "critic"], by: { random: true } } },
            ]),
        ),
        "frame:review",
    );
    expect(plain.width).toBeLessThan(routed.width);
    expect(plain.height).toBe(routed.height);
    expect(choosing.height).toBeGreaterThan(plain.height);
});

test("an empty conversation still has room for one card", () => {
    const graph = flowGraph(load("review.waldiez", ["conversations.review.participants", ["ghost"]]));
    const frame = defined(layout(graph).find(p => p.node.id === "frame:review"));
    expect(frame.width).toBeGreaterThan(CARD.width);
});

// ── what an editor moved ──────────────────────────────────────────────────────

function placedWith(flow: Flow): Map<string, Placed> {
    return new Map(layout(flowGraph(flow), flow.ui?.conversations).map(p => [p.node.id, p]));
}

test("each node inside a frame has a name of its own there", () => {
    const names = layout(flowGraph(load("support.waldiez")))
        .filter(p => p.parent === "frame:desk")
        .map(p => placeName(p.node as FramedNode));
    expect(names).toEqual(
        expect.arrayContaining(["triage", "billing", "@start", "@router", "@choose:default"]),
    );
    const incident = layout(flowGraph(load("incident.waldiez"))).map(p => p.node);
    const choice = defined(
        incident.find(n => n.type === "choose"),
        "a choice",
    );
    expect(placeName(choice as FramedNode)).toMatch(/^@choose:transition:[^:]+$/);
});

test("a frame and a node it holds go where an editor put them; the rest stay laid out", () => {
    const auto = placedOf(load("review.waldiez"));
    const placed = placedWith(
        load("review.waldiez", [
            "ui.conversations",
            { review: { x: 300, y: -40, nodes: { critic: { x: 500, y: 260 } } } },
        ]),
    );
    expect(at(placed, "frame:review")).toMatchObject({ x: 300, y: -40 });
    expect(at(placed, "participant:review:critic")).toMatchObject({ x: 500, y: 260 });
    expect(at(placed, "participant:review:writer")).toEqual(at(auto, "participant:review:writer"));
    // Grown to hold the card where it was put.
    expect(at(placed, "frame:review").width).toBeGreaterThanOrEqual(500 + CARD.width);
    expect(at(placed, "frame:review").height).toBeGreaterThan(260 + CARD.height);
});

test("a node is never put above the frame's header or left of it", () => {
    const placed = placedWith(
        load("review.waldiez", ["ui.conversations", { review: { nodes: { writer: { x: -50, y: 0 } } } }]),
    );
    expect(at(placed, "participant:review:writer")).toMatchObject({ x: 0, y: 60 });
});

test("a place that is not one, or of what is not there, is passed over", () => {
    const auto = placedOf(load("review.waldiez"));
    const placed = placedWith(
        load("review.waldiez", [
            "ui.conversations",
            {
                review: {
                    x: 5,
                    nodes: { writer: { x: Number.POSITIVE_INFINITY, y: 3 }, nobody: { x: 1, y: 1 } },
                },
                elsewhere: { x: 1, y: 1 },
            },
        ]),
    );
    expect([...placed.values()]).toEqual([...auto.values()]);
});

test("a long sequence goes on in the next row, as wide rows go, what a row calls beneath it", () => {
    const step = (then?: Json): Json => ({
        participants: ["writer"],
        start: { speaker: "writer", message: "{previous.result}" },
        ...(then === undefined
            ? {}
            : { routing: { transitions: [{ id: "call", when: { kind: "always" }, then }] } }),
    });
    const placed = placedOf(
        load(
            "incident.waldiez",
            ["conversations.fourth", step()],
            ["conversations.fifth", step({ kind: "conversation", conversation: "late" })],
            ["conversations.late", step()],
            ["agent.then", ["rootcause", "postmortem", "fourth", "fifth"]],
        ),
    );
    const [investigate, fourth, fifth, status, late] = [
        "investigate",
        "fourth",
        "fifth",
        "status-check",
        "late",
    ].map(c => at(placed, `frame:${c}`));
    // The incident's three frames fill a row: the fourth starts the next, the fifth beside it.
    expect(defined(fourth).x).toBe(0);
    expect(defined(fifth).y).toBe(defined(fourth).y);
    expect(defined(fifth).x).toBeGreaterThan(defined(fourth).x + defined(fourth).width);
    // The first row's call sits beneath it, and the second row beneath that.
    expect(defined(status).x).toBe(defined(investigate).x);
    expect(defined(fourth).y).toBeGreaterThan(defined(status).y + defined(status).height);
    expect(defined(late).x).toBe(defined(fifth).x);
    expect(defined(late).y).toBeGreaterThan(defined(fifth).y + defined(fifth).height);
});

test("a row holds four frames, fewer when they are wide, and one to itself wider than a row", () => {
    // ``count`` conversations of ``people`` assistants each, run one after the other.
    const steps = (count: number, people: number): Flow => {
        const participants = Array.from({ length: people }, (_, i) => `p${String(i)}`);
        const ids = Array.from({ length: count }, (_, i) => `s${String(i)}`);
        const step = { participants, start: { speaker: "p0", message: "go" }, max_turns: 1 };
        return load(
            "chat.waldiez",
            [
                "participants",
                Object.fromEntries(participants.map(p => [p, { kind: "llm", name: p, prompt: "go" }])),
            ],
            ["conversations", Object.fromEntries(ids.map(id => [id, step]))],
            ["agent.entry", "s0"],
            ["agent.then", ids.slice(1)],
        );
    };
    const rowsOf = (count: number, people: number): number[] => {
        const placed = placedOf(steps(count, people));
        const ys = Array.from({ length: count }, (_, i) => defined(at(placed, `frame:s${String(i)}`)).y);
        return [...new Set(ys)].map(y => ys.filter(other => other === y).length);
    };
    expect(rowsOf(6, 1)).toEqual([4, 2]); // one participant each: four to a row
    expect(rowsOf(4, 3)).toEqual([3, 1]); // three each: too wide for four
    expect(rowsOf(3, 12)).toEqual([1, 1, 1]); // wider than a row: one each
    expect([ROW_FRAMES, ROW_WIDTH]).toEqual([4, 3700]);
});
