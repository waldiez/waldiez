/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow document as the editor holds it: plain JSON, which may be wrong for a
 * while as it is edited, changed one path at a time without changing the
 * document it came from (each step of undo keeps its own).
 */
import type { JsonObject, JsonValue } from "../flow";

/** Where a value is in a document: object keys and list indexes, outermost first. */
export type Path = readonly (string | number)[];

/** The value at ``path`` in ``doc``, or undefined when a step is not there. */
export function getIn(doc: JsonValue | undefined, path: Path): JsonValue | undefined {
    let current = doc;
    for (const step of path) {
        if (Array.isArray(current) && typeof step === "number") {
            current = (current as readonly JsonValue[])[step];
        } else if (isObject(current) && typeof step === "string" && Object.hasOwn(current, step)) {
            current = current[step];
        } else {
            return undefined;
        }
    }
    return current;
}

/**
 * ``doc`` with ``value`` at ``path``, the objects on the way made when they are
 * not there. An undefined ``value`` removes the key (or list item) instead.
 */
export function setIn(doc: JsonObject, path: Path, value: JsonValue | undefined): JsonObject {
    return setStep(doc, path, value) as JsonObject;
}

function setStep(
    node: JsonValue | undefined,
    path: Path,
    value: JsonValue | undefined,
): JsonValue | undefined {
    const [step, ...rest] = path;
    if (step === undefined) {
        return value;
    }
    if (Array.isArray(node) && typeof step === "number") {
        const items = [...(node as readonly JsonValue[])];
        const next = setStep(items[step], rest, value);
        if (next === undefined) {
            items.splice(step, 1);
        } else {
            items[step] = next;
        }
        return items;
    }
    const object: Record<string, JsonValue> = isObject(node) ? { ...node } : {};
    const key = String(step);
    const next = setStep(object[key], rest, value);
    if (next === undefined) {
        // eslint-disable-next-line @typescript-eslint/no-dynamic-delete -- removing a key of plain JSON
        delete object[key];
    } else {
        object[key] = next;
    }
    return object;
}

/** A JSON pointer (`/participants/writer/model`) as a path; list indexes as numbers. */
export function pathOf(pointer: string): Path {
    if (pointer === "") {
        return [];
    }
    return pointer
        .slice(1)
        .split("/")
        .map(step => step.replaceAll("~1", "/").replaceAll("~0", "~"))
        .map(step => (/^(0|[1-9]\d*)$/.test(step) ? Number(step) : step));
}

/** A path as a JSON pointer: what `pathOf` reads back. */
export function pointerOf(path: Path): string {
    return path.map(step => `/${String(step).replaceAll("~", "~0").replaceAll("/", "~1")}`).join("");
}

export function isObject(value: JsonValue | undefined): value is JsonObject {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The strings of the list at ``path``: none when there is no list, its other items left out. */
export function stringsAt(doc: JsonObject, path: Path): readonly string[] {
    const value = getIn(doc, path);
    return Array.isArray(value)
        ? (value as readonly JsonValue[]).filter((v): v is string => typeof v === "string")
        : [];
}
