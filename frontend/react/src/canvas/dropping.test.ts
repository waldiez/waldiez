/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { DragEvent } from "react";

import { conversationAt, DROP_TYPE, dropping } from "./dropping";
import type { GraphNode } from "./graph";

const FRAME = { type: "frame", id: "frame:c", conversation: "c" } as GraphNode;
const CARD = { type: "participant", id: "participant:c:a", conversation: "c" } as GraphNode;
const START: GraphNode = { type: "start", id: "start:c", frame: "frame:c" };
const STRAY: GraphNode = { type: "end", id: "end:x", frame: "frame:x" };
const TRIGGER: GraphNode = { type: "trigger", id: "agent:in", topics: ["t"], fields: [] };
const byId = new Map([FRAME, CARD, START, STRAY, TRIGGER].map(node => [node.id, node]));

test("a drop on a frame, a card or a stop is on that conversation; on nothing known, on none", () => {
    expect(conversationAt(byId, "frame:c")).toBe("c");
    expect(conversationAt(byId, "participant:c:a")).toBe("c");
    expect(conversationAt(byId, "start:c")).toBe("c");
    expect(conversationAt(byId, "end:x")).toBeUndefined();
    expect(conversationAt(byId, "nothing")).toBeUndefined();
    expect(conversationAt(byId, "agent:in")).toBeUndefined(); // the agent's binding is in none
    expect(conversationAt(byId, null)).toBeUndefined();
});

function dragEvent(types: readonly string[], target: EventTarget | null): DragEvent & { prevented: boolean } {
    const event = {
        prevented: false,
        target,
        preventDefault() {
            event.prevented = true;
        },
        dataTransfer: {
            types,
            dropEffect: "none",
            getData: (type: string) => (type === DROP_TYPE ? "item" : ""),
        },
    };
    return event as unknown as DragEvent & { prevented: boolean };
}

test("only what carries the editor's type is taken, and told with the frame it fell on", () => {
    const heard: [string, string | undefined][] = [];
    const drops = dropping(byId, (item, conversation) => heard.push([item, conversation]));
    const other = dragEvent(["text/plain"], null);
    drops.onDragOver(other);
    drops.onDrop(other);
    expect(other.prevented).toBe(false);
    const over = dragEvent([DROP_TYPE], null);
    drops.onDragOver(over);
    expect(over.prevented).toBe(true);
    expect(over.dataTransfer.dropEffect).toBe("copy");
    const wrapper = document.createElement("div");
    wrapper.className = "react-flow__node";
    wrapper.dataset["id"] = "participant:c:a";
    const inside = document.createElement("span");
    wrapper.append(inside);
    drops.onDrop(dragEvent([DROP_TYPE], inside));
    drops.onDrop(dragEvent([DROP_TYPE], document.createElement("div")));
    drops.onDrop(dragEvent([DROP_TYPE], null));
    expect(heard).toEqual([
        ["item", "c"],
        ["item", undefined],
        ["item", undefined],
    ]);
});
