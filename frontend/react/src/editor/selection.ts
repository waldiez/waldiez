/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What the editor has selected: the part of the flow the inspector shows. */
import type { GraphNode } from "../canvas";
import type { Id } from "../flow";
import { pathOf } from "./doc";

/**
 * A participant (in the frame it was picked in, when it was picked on the
 * canvas), a conversation, the flow itself (its name and its agent), or a
 * model or tool of its library.
 */
export type Selection =
    | { readonly kind: "participant"; readonly id: Id; readonly conversation?: Id }
    | { readonly kind: "conversation"; readonly id: Id }
    | { readonly kind: "model"; readonly id: Id }
    | { readonly kind: "tool"; readonly id: Id }
    | { readonly kind: "flow" };

/** The flow itself: what is shown when nothing else is selected. */
export const FLOW: Selection = { kind: "flow" };

/** What picking ``node`` on the canvas selects. */
export function selectionOfNode(node: GraphNode): Selection {
    if (node.type === "participant") {
        return { kind: "participant", id: node.participant, conversation: node.conversation };
    }
    return { kind: "conversation", id: conversationOfFrame(node.type === "frame" ? node.id : node.frame) };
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
    const [section, id] = pathOf(pointer);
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
