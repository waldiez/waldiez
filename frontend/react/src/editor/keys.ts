/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The editor's keys besides undo and redo (`historyKey`), for who types.
 * Escape goes back to the flow's own settings. Delete (or Backspace) deletes
 * what is selected, as its Delete button does, and Undo brings it back. Not
 * while a field has the keys: there they are the field's.
 */
import type { JsonObject } from "../flow";
import { deleteConversation, deleteEntry, deleteParticipant, type Changed } from "./changes";
import type { Selection } from "./selection";

/** What a key asks of the selection: to leave it for the flow, or to delete it. */
export type SelectionKey = "flow" | "delete";

/** What a key press asks of the selection, unless a field has it or a modifier is held. */
export function selectionKey(
    event: Pick<KeyboardEvent, "key" | "ctrlKey" | "metaKey" | "altKey" | "target">,
): SelectionKey | undefined {
    if (typing(event.target) || event.ctrlKey || event.metaKey || event.altKey) {
        return undefined;
    }
    if (event.key === "Escape") {
        return "flow";
    }
    return event.key === "Delete" || event.key === "Backspace" ? "delete" : undefined;
}

/**
 * The letter a key press is, as on a Latin layout: Ctrl+Z is the same key in Greek, which says
 * `ζ`. What is typed in a Latin letter is that letter, wherever its key is.
 */
export function letterOf(event: Pick<KeyboardEvent, "key" | "code">): string {
    const key = event.key.toLowerCase();
    const place = /^Key([A-Z])$/.exec(event.code)?.[1];
    return /^\p{Script=Latin}$/u.test(key) || place === undefined ? key : place.toLowerCase();
}

/** Whether ``target`` takes typing: a field, or text that can be edited. */
export function typing(target: EventTarget | null): boolean {
    const element = target as Partial<HTMLElement> | null;
    return (
        element?.tagName === "INPUT" ||
        element?.tagName === "TEXTAREA" ||
        element?.tagName === "SELECT" ||
        element?.isContentEditable === true
    );
}

/** The change deleting ``selection`` makes; undefined for what Delete does not delete (the flow, a transition). */
export function deletion(selection: Selection): ((doc: JsonObject) => Changed) | undefined {
    switch (selection.kind) {
        case "participant":
            return doc => deleteParticipant(doc, selection.id);
        case "conversation":
            return doc => deleteConversation(doc, selection.id);
        case "model":
            return doc => deleteEntry(doc, "models", selection.id);
        case "tool":
            return doc => deleteEntry(doc, "tools", selection.id);
        case "flow":
        case "transition":
            return undefined;
    }
}
