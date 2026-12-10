/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Things dragged onto the canvas from outside it (the editor's Library): the
 * canvas does not know what they are. It tells whoever listens what was
 * dropped (the text under `DROP_TYPE`) and on which conversation's frame, or
 * on none. Dropped on a card, a stop or a choice, it is dropped on their frame.
 */
import type { DragEvent } from "react";

import type { Id } from "../flow";
import { isFramed, type GraphNode } from "./graph";

/** The type the dragged item's text is given under: nothing else is taken. */
export const DROP_TYPE = "application/x-waldiez";

/** What hears of a drop: the dropped item's text, and the conversation of the frame it fell on. */
export type OnDrop = (item: string, conversation: Id | undefined) => void;

/** The conversation whose frame the node ``id`` is, or is in. */
export function conversationAt(byId: ReadonlyMap<string, GraphNode>, id: string | null): Id | undefined {
    const node = id === null ? undefined : byId.get(id);
    if (node === undefined) {
        return undefined;
    }
    if (node.type === "frame" || node.type === "participant") {
        return node.conversation;
    }
    // The flow agent's binding is in no conversation.
    if (!isFramed(node)) {
        return undefined;
    }
    const frame = byId.get(node.frame);
    return frame?.type === "frame" ? frame.conversation : undefined;
}

/** Whether the drag over the canvas carries something it takes. */
function carries(event: DragEvent): boolean {
    return event.dataTransfer.types.includes(DROP_TYPE);
}

/** The canvas's drag-over and drop, for ``onDrop``. */
export function dropping(
    byId: ReadonlyMap<string, GraphNode>,
    onDrop: OnDrop,
): { readonly onDragOver: (event: DragEvent) => void; readonly onDrop: (event: DragEvent) => void } {
    return {
        onDragOver: event => {
            if (carries(event)) {
                event.preventDefault();
                event.dataTransfer.dropEffect = "copy";
            }
        },
        onDrop: event => {
            if (!carries(event)) {
                return;
            }
            event.preventDefault();
            const target = event.target instanceof Element ? event.target.closest(".react-flow__node") : null;
            onDrop(
                event.dataTransfer.getData(DROP_TYPE),
                conversationAt(byId, target?.getAttribute("data-id") ?? null),
            );
        },
    };
}
