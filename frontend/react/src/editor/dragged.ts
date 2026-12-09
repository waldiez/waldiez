/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the Library's entries carry when dragged onto the canvas, and what
 * dropping them does (editor.md, Panels: participants by kind, dragged to a
 * frame; patterns dropped on a frame or on the empty canvas):
 *
 * - a kind of participant: a new one, in the conversation dropped on, or none;
 * - one of the flow's participants: it joins the conversation dropped on;
 * - a pattern: the conversation dropped on takes its routing when it can
 *   (`reroute`), else the pattern is inserted, as from its button.
 *
 * Each is one step to undo. The canvas tells only the item's text and the
 * conversation (`OnDrop`); the text is this module's.
 */
import type { DragEvent } from "react";

import { DROP_TYPE } from "../canvas";
import type { Id, JsonObject } from "../flow";
import { addParticipant, join, type Changed, type NewKind } from "./changes";
import { getIn } from "./doc";
import { insertPattern, PATTERNS, reroute, type PatternName } from "./patterns";

export type Dragged =
    | { readonly what: "kind"; readonly kind: NewKind }
    | { readonly what: "participant"; readonly id: Id }
    | { readonly what: "pattern"; readonly pattern: PatternName };

/** Makes an element carry ``item`` when dragged: its `draggable` and `onDragStart`. */
export function carrying(item: Dragged): {
    readonly draggable: true;
    readonly onDragStart: (event: DragEvent) => void;
} {
    return {
        draggable: true,
        onDragStart: event => {
            event.dataTransfer.setData(DROP_TYPE, JSON.stringify(item));
            event.dataTransfer.effectAllowed = "copy";
        },
    };
}

const PATTERN_NAMES: ReadonlySet<string> = new Set(PATTERNS.map(([name]) => name));

/** The JSON object ``text`` is; undefined when it is none. */
function objectIn(text: string): Record<string, unknown> | undefined {
    try {
        const value: unknown = JSON.parse(text);
        return typeof value === "object" && value !== null ? (value as Record<string, unknown>) : undefined;
    } catch {
        return undefined;
    }
}

/** The item ``text`` carries; undefined for text that is none of them. */
export function readDragged(text: string): Dragged | undefined {
    const { what, kind, id, pattern } = objectIn(text) ?? {};
    if (what === "kind" && (kind === "llm" || kind === "human")) {
        return { what, kind };
    }
    if (what === "participant" && typeof id === "string") {
        return { what, id };
    }
    return what === "pattern" && typeof pattern === "string" && PATTERN_NAMES.has(pattern)
        ? { what, pattern: pattern as PatternName }
        : undefined;
}

/** ``doc`` with ``item`` dropped on ``conversation`` (or on no frame); undefined when it changes nothing. */
export function dropped(doc: JsonObject, item: Dragged, conversation: Id | undefined): Changed | undefined {
    switch (item.what) {
        case "kind":
            return addParticipant(doc, item.kind, conversation);
        case "participant":
            return conversation === undefined || getIn(doc, ["participants", item.id]) === undefined
                ? undefined
                : {
                      doc: join(doc, item.id, conversation),
                      selection: { kind: "participant", id: item.id, conversation },
                  };
        case "pattern":
            return (
                (conversation === undefined ? undefined : reroute(doc, conversation, item.pattern)) ??
                insertPattern(doc, item.pattern)
            );
    }
}
