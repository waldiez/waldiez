/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a canvas draws of a document that is not a flow yet: the document with
 * no participant or no conversation allowed, and each part the schema refuses
 * as it was last drawn, or taken out when it was not drawn before. So an
 * editor's canvas shows what is there as it is edited (added, deleted, moved)
 * and keeps what is half typed (a name cleared to be typed again) as it was.
 */
import { parseFlow, parseFlowBeingMade } from "./parse";
import type { Flow } from "./types";

/** Enough for every error of a hand-made flow; past it, nothing is drawn. */
const MOST_MENDED = 64;

/** The keys a flow's top level cannot be without (the schema's `required`). */
const TOP_LEVEL_NEEDED: ReadonlySet<string> = new Set([
    "schema",
    "id",
    "name",
    "participants",
    "conversations",
    "agent",
]);

/** What can be drawn: a flow, and whether parts with errors were drawn as before or left out. */
export interface Drawable {
    readonly flow: Flow;
    readonly partial: boolean;
}

/** What can be drawn of ``data``, ``before`` the flow drawn last; none when nothing can be. */
export function drawableFlow(data: unknown, before?: Flow): Drawable | undefined {
    const strict = parseFlow(data);
    if (strict.ok) {
        return { flow: strict.flow, partial: false };
    }
    const doc: unknown = structuredClone(data);
    const restored = new Set<string>();
    for (let mended = 0; mended <= MOST_MENDED; mended += 1) {
        const parsed = parseFlowBeingMade(doc);
        if (parsed.ok) {
            return { flow: parsed.flow, partial: mended > 0 };
        }
        const [first] = parsed.problems;
        if (first === undefined || !mend(doc, first.pointer, before, restored)) {
            return undefined;
        }
    }
    return undefined;
}

/**
 * The part at ``pointer`` as it was drawn ``before``, or taken out when it was
 * not; false when neither can be done. A part put back that is still wrong
 * (what was drawn may not fit where it is now) is taken out the next time.
 */
function mend(doc: unknown, pointer: string, before: Flow | undefined, restored: Set<string>): boolean {
    const keys = keysOf(pointer);
    const last = keys.pop();
    const parent = valueAt(doc, keys);
    if (last === undefined || !isContainer(parent)) {
        return false; // the document itself
    }
    const earlier = restored.has(pointer) ? undefined : valueAt(before, [...keys, last]);
    restored.add(pointer);
    if (earlier !== undefined) {
        Reflect.set(parent, last, structuredClone(earlier));
        return true;
    }
    if (Array.isArray(parent)) {
        const index = Number(last);
        return Number.isInteger(index) && parent.splice(index, 1).length === 1;
    }
    const needed = keys.length === 0 && TOP_LEVEL_NEEDED.has(last);
    return !needed && last in parent && Reflect.deleteProperty(parent, last);
}

function valueAt(value: unknown, keys: readonly string[]): unknown {
    return keys.reduce<unknown>((at, key) => (isContainer(at) ? Reflect.get(at, key) : undefined), value);
}

/** A JSON pointer's keys. */
function keysOf(pointer: string): string[] {
    return pointer === ""
        ? []
        : pointer
              .split("/")
              .slice(1)
              .map(key => key.replaceAll("~1", "/").replaceAll("~0", "~"));
}

function isContainer(value: unknown): value is object {
    return typeof value === "object" && value !== null;
}
