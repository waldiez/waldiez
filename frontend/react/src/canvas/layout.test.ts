/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined, example, put, type Json } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { flowGraph } from "./graph";
import { CARD, layout, type Placed } from "./layout";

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
