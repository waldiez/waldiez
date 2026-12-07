/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A new thing's id follows its name (decisions.md, after the reviews of
 * 2026-12-07): when the Name field is left, a participant, conversation or
 * registered tool whose id the editor made, and whose name was still the one
 * the editor gave it, takes an id made from the name it was given. Every
 * reference follows, as an explicit rename (`rename.ts`) moves them. After
 * that the id stays: it is renamed only under "Advanced". An id a file came
 * with is never moved by a name.
 *
 * What the editor made: an id ending `-<n>` (`llm-1`, `conversation-2`, a
 * copy's `writer-2`, `registered-1`), named as the editor named it: not yet
 * (a conversation, a registered tool), its id, or a copy's "… (copy)".
 */
import type { Id, JsonObject } from "../flow";
import type { Changed } from "./changes";
import { getIn } from "./doc";
import { renameEntry, renameProblem } from "./rename";

/** The sections whose new entries are named in the editor. */
export type Following = "participants" | "conversations" | "tools";

/** The longest id the format takes (`$defs.id`). */
const LONGEST = 64;

/** An id the editor made: a base and a number. */
const MADE = /-\d+$/u;

/** The id a name makes: lowercased, accents dropped, other characters as `-`, from its first letter; "" if none. */
export function idOfName(name: string): string {
    const plain = name
        .normalize("NFKD")
        .replaceAll(/\p{M}/gu, "")
        .toLowerCase()
        .replaceAll(/[^a-z0-9_]+/gu, "-")
        .replace(/^[^a-z]+/u, "");
    return plain.slice(0, LONGEST).replace(/[-_]+$/u, "");
}

/** ``base``, or ``base``-2, -3… : the first that is not another entry's id in ``section``. */
function unique(doc: JsonObject, section: Following, id: Id, base: string): Id {
    const taken = (candidate: string): boolean =>
        candidate !== id && getIn(doc, [section, candidate]) !== undefined;
    let next = base;
    for (let n = 2; taken(next); n += 1) {
        const suffix = `-${String(n)}`;
        next = base.slice(0, LONGEST - suffix.length).replace(/[-_]+$/u, "") + suffix;
    }
    return next;
}

/** Whether ``name`` is what the editor named entry ``id``: nothing yet, its id, or a copy's. */
function editorsName(id: Id, name: unknown): boolean {
    return (
        name === undefined ||
        name === "" ||
        name === id ||
        (typeof name === "string" && name.endsWith(" (copy)"))
    );
}

/**
 * ``id`` renamed for its name in ``doc``, when it should follow: its id is the
 * editor's, its name in ``before`` (the document before the name was typed)
 * was the editor's, and the new name makes another id that can be taken.
 * Undefined when the id stays.
 */
export function followName(
    before: JsonObject,
    doc: JsonObject,
    section: Following,
    id: Id,
): Changed | undefined {
    const was = getIn(before, [section, id, "name"]);
    const now = getIn(doc, [section, id, "name"]);
    if (!MADE.test(id) || typeof now !== "string" || now === was || !editorsName(id, was)) {
        return undefined;
    }
    const base = idOfName(now);
    if (base === "") {
        return undefined;
    }
    const next = unique(doc, section, id, base);
    if (next === id || renameProblem(doc, section, id, next) !== undefined) {
        return undefined;
    }
    return renameEntry(doc, section, id, next);
}
