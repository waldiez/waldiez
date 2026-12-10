/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { FrameNode, GraphEdge, GraphNode, ParticipantNode } from "../canvas";
import {
    FLOW,
    isEdgeSelected,
    isSelected,
    pickedTransition,
    selectionOfEdge,
    selectionOfNode,
    selectionOfPointer,
} from "./selection";

const card = {
    type: "participant",
    id: "participant:c:w",
    conversation: "c",
    participant: "w",
} as ParticipantNode;
const frame = { type: "frame", id: "frame:c", conversation: "c" } as FrameNode;
const start: GraphNode = { type: "start", id: "start:c:x", frame: "frame:c" };

test("picking a node selects what it stands for", () => {
    expect(selectionOfNode(card)).toEqual({ kind: "participant", id: "w", conversation: "c" });
    expect(selectionOfNode(frame)).toEqual({ kind: "conversation", id: "c" });
    expect(selectionOfNode(start)).toEqual({ kind: "conversation", id: "c" });
    // The agent's binding: its fields are the flow's.
    expect(selectionOfNode({ type: "publish", id: "agent:out", topic: "t", fields: [] })).toBe(FLOW);
});

test.each([
    ["/participants/w/model", { kind: "participant", id: "w" }],
    ["/conversations/c/start", { kind: "conversation", id: "c" }],
    ["/conversations/c/routing/transitions/2/when", { kind: "transition", conversation: "c", index: 2 }],
    ["/conversations/c/routing/transitions", { kind: "conversation", id: "c" }],
    ["/conversations/c/routing/default", { kind: "conversation", id: "c" }],
    ["/conversations/c/x/transitions/2", { kind: "conversation", id: "c" }],
    ["/conversations/c/routing/x/2", { kind: "conversation", id: "c" }],
    ["/models/m", { kind: "model", id: "m" }],
    ["/tools/t/args", { kind: "tool", id: "t" }],
    ["/agent/entry", FLOW],
    ["/participants", FLOW],
    ["/participants/0", FLOW],
    ["/toString/x", FLOW],
    ["", FLOW],
])("a problem at %j selects %j", (pointer, selection) => {
    expect(selectionOfPointer(pointer)).toEqual(selection);
});

test("a participant is picked in every frame, or in the one it was picked in", () => {
    const elsewhere = { ...card, conversation: "d" };
    expect(isSelected(card, { kind: "participant", id: "w" })).toBe(true);
    expect(isSelected(elsewhere, { kind: "participant", id: "w" })).toBe(true);
    expect(isSelected(elsewhere, { kind: "participant", id: "w", conversation: "c" })).toBe(false);
    expect(isSelected(card, { kind: "participant", id: "other" })).toBe(false);
    expect(isSelected(frame, { kind: "participant", id: "w" })).toBe(false);
});

test("a conversation is its frame", () => {
    expect(isSelected(frame, { kind: "conversation", id: "c" })).toBe(true);
    expect(isSelected(frame, { kind: "conversation", id: "d" })).toBe(false);
    expect(isSelected(start, { kind: "conversation", id: "c" })).toBe(false);
    expect(isSelected(frame, FLOW)).toBe(false);
});

const doc = {
    conversations: {
        c: { routing: { transitions: [{ id: "a" }, 3, { id: "b" }] } },
        d: { routing: { transitions: "x" } },
    },
};
const edge = (more: Partial<GraphEdge>): GraphEdge => ({
    id: "e",
    kind: "transition",
    source: "s",
    target: "t",
    ...more,
});

test.each([
    [
        { conversation: "c", transition: "b" },
        { kind: "transition", conversation: "c", index: 2 },
    ],
    [
        { conversation: "c", transition: "gone" },
        { kind: "conversation", id: "c" },
    ],
    [{ conversation: "c" }, { kind: "conversation", id: "c" }],
    [
        { conversation: "d", transition: "a" },
        { kind: "conversation", id: "d" },
    ],
    [
        { conversation: "c", participant: "p" },
        { kind: "participant", id: "p", conversation: "c" },
    ],
    [{}, FLOW],
] as const)("picking an edge of %j selects %j", (owner, selection) => {
    expect(selectionOfEdge(edge(owner), doc)).toEqual(selection);
});

test("the transition selected, by its id; one without an id, or not a transition, is none", () => {
    const picked = pickedTransition({ kind: "transition", conversation: "c", index: 2 }, doc);
    expect(picked).toEqual({ conversation: "c", id: "b" });
    expect(pickedTransition({ kind: "transition", conversation: "c", index: 1 }, doc)).toBeUndefined();
    expect(pickedTransition({ kind: "conversation", id: "c" }, doc)).toBeUndefined();
    expect(isEdgeSelected(edge({ conversation: "c", transition: "b" }), picked)).toBe(true);
    expect(isEdgeSelected(edge({ conversation: "d", transition: "b" }), picked)).toBe(false);
    expect(isEdgeSelected(edge({ conversation: "c", transition: "a" }), picked)).toBe(false);
    expect(isEdgeSelected(edge({ conversation: "c", transition: "b" }), undefined)).toBe(false);
});

test("a transition selected picks no node", () => {
    const node = { type: "frame", id: "frame:c", conversation: "c" } as unknown as GraphNode;
    expect(isSelected(node, { kind: "transition", conversation: "c", index: 0 })).toBe(false);
});
