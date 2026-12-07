/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a participant or conversation is shown as: its name, with its id
 * kept out of the way. A thing with no name, or one whose name is not a
 * string while it is edited, is shown as its id. When two in a section share
 * a name, each is shown with its id after it, so a choice between them is
 * still a choice.
 */
import type { Id, JsonObject } from "../flow";
import { getIn, isObject } from "./doc";

/** The sections whose entries have names. */
export type Named = "participants" | "conversations";

/** The words for an id of one section. */
export type Words = (id: Id) => string;

/** How the ids of ``section`` are shown in ``doc``. */
export function wordsFor(doc: JsonObject, section: Named): Words {
    const entries = getIn(doc, [section]);
    const names = new Map<Id, string>();
    if (isObject(entries)) {
        for (const [id, entry] of Object.entries(entries)) {
            const name = isObject(entry) ? entry["name"] : undefined;
            names.set(id, typeof name === "string" && name.trim() !== "" ? name : id);
        }
    }
    const seen = new Set<string>();
    const shared = new Set<string>();
    for (const name of names.values()) {
        (seen.has(name) ? shared : seen).add(name);
    }
    return id => {
        const name = names.get(id);
        if (name === undefined) {
            return id;
        }
        return name !== id && shared.has(name) ? `${name} (${id})` : name;
    };
}

/** Ids shown as they are: those with no names (models, tools). */
export const asIs: Words = id => id;

/** ``ids`` as a select's options: each with the words it is shown as. */
export function choicesOf(ids: readonly Id[], words: Words): (readonly [Id, string])[] {
    return ids.map(id => [id, words(id)] as const);
}
