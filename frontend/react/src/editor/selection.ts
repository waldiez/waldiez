/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What the editor has selected: the part of the flow the inspector shows. */
import { isFramed, type GraphEdge, type GraphNode } from "../canvas";
import type { Id, JsonObject, JsonValue } from "../flow";
import { getIn, isObject, pathOf } from "./doc";

/**
 * A participant (in the frame it was picked in, when it was picked on the
 * canvas), a conversation, one of its transitions (by its place in the list:
 * its id may be mid-edit), the flow itself (its name and its agent), or a
 * model or tool of its library.
 */
export type Selection =
    | { readonly kind: "participant"; readonly id: Id; readonly conversation?: Id }
    | { readonly kind: "conversation"; readonly id: Id }
    | { readonly kind: "transition"; readonly conversation: Id; readonly index: number }
    | { readonly kind: "model"; readonly id: Id }
    | { readonly kind: "tool"; readonly id: Id }
    | { readonly kind: "flow" };

/** The flow itself: what is shown when nothing else is selected. */
export const FLOW: Selection = { kind: "flow" };

/** What picking ``node`` on the canvas selects: the flow, for the agent's binding (its fields are the flow's). */
export function selectionOfNode(node: GraphNode): Selection {
    if (node.type === "participant") {
        return { kind: "participant", id: node.participant, conversation: node.conversation };
    }
    if (node.type === "frame") {
        return { kind: "conversation", id: node.conversation };
    }
    return isFramed(node) ? { kind: "conversation", id: conversationOfFrame(node.frame) } : FLOW;
}

/** A frame's conversation, from the frame's id (`frame:<conversation>`). */
function conversationOfFrame(frame: string): Id {
    return frame.slice(frame.indexOf(":") + 1);
}

/** The kind of part each top-level section of a flow holds. */
const SECTIONS: Readonly<Record<string, "participant" | "conversation" | "model" | "tool">> = {
    participants: "participant",
    conversations: "conversation",
    models: "model",
    tools: "tool",
};

/** What a problem at ``pointer`` points at: the part it is in, else the flow. */
export function selectionOfPointer(pointer: string): Selection {
    const [section, id, routing, transitions, index] = pathOf(pointer);
    if (
        section === "conversations" &&
        typeof id === "string" &&
        routing === "routing" &&
        transitions === "transitions" &&
        typeof index === "number"
    ) {
        return { kind: "transition", conversation: id, index };
    }
    const kind =
        typeof section === "string" && Object.hasOwn(SECTIONS, section) ? SECTIONS[section] : undefined;
    return kind === undefined || typeof id !== "string" ? FLOW : { kind, id };
}

/** Whether ``node`` on the canvas is (part of) what ``selection`` selects. */
export function isSelected(node: GraphNode, selection: Selection): boolean {
    if (selection.kind === "participant") {
        return (
            node.type === "participant" &&
            node.participant === selection.id &&
            (selection.conversation === undefined || node.conversation === selection.conversation)
        );
    }
    return selection.kind === "conversation" && node.type === "frame" && node.conversation === selection.id;
}

function transitionsOf(doc: JsonObject, conversation: Id): readonly JsonValue[] {
    const list = getIn(doc, ["conversations", conversation, "routing", "transitions"]);
    return Array.isArray(list) ? (list as readonly JsonValue[]) : [];
}

function idOf(transition: JsonValue | undefined): JsonValue | undefined {
    return isObject(transition) ? transition["id"] : undefined;
}

/**
 * What picking ``edge`` selects: the transition it draws; the participant
 * whose handoff it is; else the conversation it is in (its start, its
 * default), or the flow (the sequence).
 */
export function selectionOfEdge(edge: GraphEdge, doc: JsonObject): Selection {
    const { conversation, transition, participant } = edge;
    if (conversation === undefined) {
        return FLOW;
    }
    if (participant !== undefined) {
        return { kind: "participant", id: participant, conversation };
    }
    const index = transitionsOf(doc, conversation).findIndex(
        t => transition !== undefined && idOf(t) === transition,
    );
    return index === -1
        ? { kind: "conversation", id: conversation }
        : { kind: "transition", conversation, index };
}

/** The transition ``selection`` selects, by its conversation and id, if it selects one that has an id. */
export function pickedTransition(
    selection: Selection,
    doc: JsonObject,
): { readonly conversation: Id; readonly id: Id } | undefined {
    if (selection.kind !== "transition") {
        return undefined;
    }
    const id = idOf(transitionsOf(doc, selection.conversation)[selection.index]);
    return typeof id === "string" ? { conversation: selection.conversation, id } : undefined;
}

/** Whether ``edge`` draws the transition ``picked``. */
export function isEdgeSelected(
    edge: GraphEdge,
    picked: { readonly conversation: Id; readonly id: Id } | undefined,
): boolean {
    return picked !== undefined && edge.conversation === picked.conversation && edge.transition === picked.id;
}
