/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { FrameNode, GraphNode, ParticipantNode } from "../canvas";
import { FLOW, isSelected, selectionOfNode, selectionOfPointer } from "./selection";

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
});

test.each([
    ["/participants/w/model", { kind: "participant", id: "w" }],
    ["/conversations/c/start", { kind: "conversation", id: "c" }],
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
