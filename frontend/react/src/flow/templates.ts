/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Templates as the engine reads them (`waldiez/flow/templates.py`): a
 * placeholder is ``{name}`` or ``{name.part.part}``; anything else in braces is
 * literal text.
 */
import type { JsonValue } from "./types";

/** ``{root}`` or ``{root.part...}``: roots are lower-case words, parts hold what ids do. */
const PLACEHOLDER = /\{([a-z_]+(?:\.[A-Za-z0-9_-]+)*)\}/g;

/** Every placeholder in ``text``, as its dotted name split into parts. */
export function placeholders(text: string): string[][] {
    return [...text.matchAll(PLACEHOLDER)].map(match => String(match[1]).split("."));
}

/** Every string inside ``value``, with its JSON pointer below ``path``. */
export function leaves(value: JsonValue | undefined, path = ""): [string, string][] {
    if (typeof value === "string") {
        return [[path, value]];
    }
    if (Array.isArray(value)) {
        return value.flatMap((item: JsonValue, index) => leaves(item, `${path}/${String(index)}`));
    }
    if (typeof value === "object" && value !== null) {
        return Object.entries(value).flatMap(([key, item]) => leaves(item, `${path}/${escape(key)}`));
    }
    return [];
}

/** A key as a JSON pointer step. */
export function escape(key: string): string {
    return key.replaceAll("~", "~0").replaceAll("/", "~1");
}
