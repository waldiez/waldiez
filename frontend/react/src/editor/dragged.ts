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
 *   (`reroute`, placeholders filling the roles it has nobody for), else the
 *   pattern is inserted, as from its button. A routing made over says so in
 *   words (`Dropped.notice`), as a routing of its own is lost by it.
 *
 * Each is one step to undo. The canvas tells only the item's text and the
 * conversation (`OnDrop`); the text is this module's.
 */
import type { DragEvent } from "react";

import { DROP_TYPE } from "../canvas";
import type { Id, JsonObject } from "../flow";
import { addParticipant, cannotAddKind, join, NEW_KINDS, type Changed, type NewKind } from "./changes";
import { getIn } from "./doc";
import { wordsFor } from "./names";
import { insertPattern, PATTERNS, reroute, type PatternName, type Rerouted } from "./patterns";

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
    if (what === "kind" && typeof kind === "string" && (NEW_KINDS as readonly string[]).includes(kind)) {
        return { what, kind: kind as NewKind };
    }
    if (what === "participant" && typeof id === "string") {
        return { what, id };
    }
    return what === "pattern" && typeof pattern === "string" && PATTERN_NAMES.has(pattern)
        ? { what, pattern: pattern as PatternName }
        : undefined;
}

/** What a drop did, and, for a conversation's routing made over, the words that say so. */
export interface Dropped extends Changed {
    readonly notice?: string;
}

const TITLES = Object.fromEntries(PATTERNS.map(([name, title]) => [name, title])) as Record<
    PatternName,
    string
>;

/** ``doc`` with ``cid``'s routing made over as ``pattern`` makes one, and words saying so; undefined when it cannot be. */
function rerouted(doc: JsonObject, cid: Id, pattern: PatternName): Dropped | undefined {
    const made = reroute(doc, cid, pattern);
    return made === undefined
        ? undefined
        : { doc: made.doc, selection: made.selection, notice: rerouteNotice(made.doc, cid, pattern, made) };
}

/** The words for ``pattern`` made over ``cid``'s routing in ``doc`` (the document after it). */
function rerouteNotice(doc: JsonObject, cid: Id, pattern: PatternName, made: Rerouted): string {
    const title = TITLES[pattern];
    const people = wordsFor(doc, "participants");
    const what = [
        ...(made.replaced ? ["its routing replaced"] : []),
        ...(made.added.length === 0 ? [] : [`${made.added.map(people).join(", ")} added`]),
        ...(made.raised === undefined ? [] : [`max turns raised to ${String(made.raised)}`]),
    ];
    const heading = `${wordsFor(doc, "conversations")(cid)} now takes turns as a ${title.toLowerCase()}`;
    return what.length === 0 ? `${heading}.` : `${heading}: ${what.join("; ")}.`;
}

/** ``doc`` with ``item`` dropped on ``conversation`` (or on no frame); undefined when it changes nothing. */
export function dropped(doc: JsonObject, item: Dragged, conversation: Id | undefined): Dropped | undefined {
    switch (item.what) {
        case "kind":
            return cannotAddKind(doc, item.kind) === undefined
                ? addParticipant(doc, item.kind, conversation)
                : undefined;
        case "participant":
            return conversation === undefined || getIn(doc, ["participants", item.id]) === undefined
                ? undefined
                : {
                      doc: join(doc, item.id, conversation),
                      selection: { kind: "participant", id: item.id, conversation },
                  };
        case "pattern":
            return (
                (conversation === undefined ? undefined : rerouted(doc, conversation, item.pattern)) ??
                insertPattern(doc, item.pattern)
            );
    }
}
