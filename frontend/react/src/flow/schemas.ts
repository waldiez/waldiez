/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The JSON Schemas a flow carries, and what their `$ref`s may name: a port of
 * `waldiez/flow/schemas.py`, which says why, with its messages in its order.
 */
import { escape } from "./templates";
import type { JsonObject, JsonValue } from "./types";

const NAMED_SUBSCHEMAS: ReadonlySet<string> = new Set([
    "$defs",
    "definitions",
    "dependentSchemas",
    "patternProperties",
    "properties",
]);
const DATA: ReadonlySet<string> = new Set(["const", "default", "enum", "examples"]);
/** Where schemas are kept to be named by a `$ref`: nothing is matched against them there. */
const KEPT: ReadonlySet<string> = new Set(["$defs", "definitions"]);
/** Keywords whose subschemas are matched against a part of the value, not the value itself. */
const INTO_THE_VALUE: ReadonlySet<string> = new Set([
    "additionalItems",
    "additionalProperties",
    "contains",
    "items",
    "patternProperties",
    "prefixItems",
    "properties",
    "propertyNames",
    "unevaluatedItems",
    "unevaluatedProperties",
]);
const MAX_SIZE = 1000;
const MAX_DEPTH = 64;

/** A keyword in a schema: the pointer of the schema it is in, itself, and its value. */
type Keyword = readonly [at: string, key: string, value: JsonValue];

/**
 * Every keyword in `schema` (found at `at`). Every value is walked as one may be
 * a schema (a `$ref` may point anywhere), except data and the names a keyword
 * such as `properties` maps from.
 */
export function* keywords(schema: JsonValue, at: string): Generator<Keyword> {
    if (Array.isArray(schema)) {
        for (const [i, item] of (schema as readonly JsonValue[]).entries()) {
            yield* keywords(item, `${at}/${String(i)}`);
        }
    } else if (isObject(schema)) {
        for (const [key, value] of Object.entries(schema)) {
            yield [at, key, value];
            yield* beneath(key, value, `${at}/${escape(key)}`);
        }
    }
}

function* beneath(key: string, value: JsonValue, here: string): Generator<Keyword> {
    if (DATA.has(key)) {
        return;
    }
    if (NAMED_SUBSCHEMAS.has(key) && isObject(value)) {
        for (const [name, sub] of Object.entries(value)) {
            yield* keywords(sub, `${here}/${escape(name)}`);
        }
    } else {
        yield* keywords(value, here);
    }
}

/** What is wrong with the references of `schema` (a valid one), each with its pointer in it. */
export function refProblems(schema: JsonObject): [string, string][] {
    const found: [string, string][] = [];
    for (const [at, key, value] of keywords(schema, "")) {
        const problem = refProblem(schema, at, key, value);
        if (problem !== undefined) {
            found.push([`${at}/${key}`, problem]);
        }
    }
    if (found.length === 0 && measured(schema, false) === undefined) {
        found.push(["", "its $refs lead back to where they started"]);
    }
    return found;
}

function refProblem(root: JsonObject, at: string, key: string, value: JsonValue): string | undefined {
    if (key === "$dynamicRef" || key === "$recursiveRef") {
        return `${key} is not followed: use $ref`;
    }
    if (key === "$id" && at !== "") {
        return "only the whole schema can have a $id";
    }
    return key === "$ref" && target(root, value) === undefined
        ? "a $ref names a place in its own schema, as #/$defs/name does"
        : undefined;
}

/** Why `schema` (one with no `refProblems`) can take too long to match, if it can. */
export function unbounded(schema: JsonObject): string | undefined {
    const size = measured(schema, true);
    if (size === undefined) {
        return "a schema that contains itself";
    }
    return size.all > MAX_SIZE || size.deep > MAX_DEPTH
        ? "a schema this large once its $refs are followed"
        : undefined;
}

/** How many schemas one is, its `$ref`s followed, and how deep they go. */
interface Size {
    readonly all: number;
    readonly deep: number;
}

/**
 * The size of `root`, or undefined when a schema in it leads back to itself: on
 * any way, or (not `intoTheValue`) only on those that match the same value again.
 */
function measured(root: JsonObject, intoTheValue: boolean): Size | undefined {
    const sizes = new Map<JsonObject, Size | "measuring">();
    const cycles = new Set<JsonObject>();
    function measure(node: JsonObject): Size {
        const known = sizes.get(node);
        if (known !== undefined) {
            if (known !== "measuring") {
                return known;
            }
            cycles.add(node);
            return { all: 0, deep: 0 };
        }
        sizes.set(node, "measuring");
        let all = 1;
        let deep = 0;
        for (const [child, into] of childrenOf(root, node)) {
            if (intoTheValue || !into) {
                const size = measure(child);
                all += size.all;
                deep = Math.max(deep, size.deep);
            }
        }
        const size = { all, deep: deep + 1 };
        sizes.set(node, size);
        return size;
    }
    const size = measure(root);
    if (!intoTheValue) {
        // Nothing was followed into the value: each schema there may still hold a cycle of its own.
        for (const node of reachable(root)) {
            measure(node);
        }
    }
    return cycles.size > 0 ? undefined : size;
}

/** Every schema `root` is matched through, itself included. */
function reachable(root: JsonObject): ReadonlySet<JsonObject> {
    const found = new Set<JsonObject>([root]);
    for (const node of found) {
        for (const [child] of childrenOf(root, node)) {
            found.add(child);
        }
    }
    return found;
}

/** The schemas matching `node` matches too, and whether against a part of the value. */
function* childrenOf(root: JsonObject, node: JsonObject): Generator<[JsonObject, boolean]> {
    for (const [key, value] of Object.entries(node)) {
        if (DATA.has(key) || KEPT.has(key)) {
            continue;
        }
        for (const sub of subschemas(root, key, value)) {
            if (isObject(sub)) {
                yield [sub, INTO_THE_VALUE.has(key)];
            }
        }
    }
}

function subschemas(root: JsonObject, key: string, value: JsonValue): readonly (JsonValue | undefined)[] {
    if (key === "$ref") {
        return [target(root, value)];
    }
    if (Array.isArray(value)) {
        return value as readonly JsonValue[];
    }
    return NAMED_SUBSCHEMAS.has(key) && isObject(value) ? Object.values(value) : [value];
}

/**
 * The schema `ref` names inside `root`, if there is one: only what `keywords`
 * walks as a schema, so not data, nor a map of names.
 */
function target(root: JsonObject, ref: JsonValue): JsonObject | boolean | undefined {
    if (ref === "#") {
        return root;
    }
    if (typeof ref !== "string" || !ref.startsWith("#/")) {
        return undefined;
    }
    const path = unquoted(ref.slice(2))
        .split("/")
        .map(part => part.replaceAll("~1", "/").replaceAll("~0", "~"));
    const found = schemaAt(root, path);
    return isObject(found) || typeof found === "boolean" ? found : undefined;
}

/** What is at `path` in `root`, unless the way goes into data, or ends at a map of names. */
function schemaAt(root: JsonObject, path: readonly string[]): JsonValue | undefined {
    let found: JsonValue | undefined = root;
    let names = false; // whether what was found maps names to schemas
    for (const name of path) {
        if (isObject(found)) {
            if (!names && DATA.has(name)) {
                return undefined;
            }
            names = !names && NAMED_SUBSCHEMAS.has(name);
        }
        found = inside(found, name);
    }
    return names ? undefined : found;
}

function inside(value: JsonValue | undefined, name: string): JsonValue | undefined {
    if (Array.isArray(value)) {
        return /^\d+$/.test(name) ? (value as readonly JsonValue[])[Number(name)] : undefined;
    }
    return isObject(value) && Object.hasOwn(value, name) ? value[name] : undefined;
}

function unquoted(text: string): string {
    try {
        return decodeURIComponent(text);
    } catch {
        return text; // not escaped, whatever it is
    }
}

function isObject(value: JsonValue | undefined): value is JsonObject {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

const REGEX_KEYWORDS: ReadonlySet<string> = new Set(["pattern", "patternProperties"]);
/** The keywords that match all beside them again, so that a few nested take for ever. */
const REMATCHING_KEYWORDS: ReadonlySet<string> = new Set(["unevaluatedItems", "unevaluatedProperties"]);
/** The keyword that compares each item with every other: thousands of objects take a minute. */
const COMPARING_KEYWORD = "uniqueItems";

/** What in `schema` can take time without bound to match, each with its pointer in it. */
export function* slowParts(schema: JsonObject): Generator<[where: string, what: string]> {
    for (const [at, key, value] of keywords(schema, "")) {
        if (REGEX_KEYWORDS.has(key)) {
            yield [`${at}/${key}`, "a regex"];
        } else if (REMATCHING_KEYWORDS.has(key)) {
            yield [`${at}/${key}`, key];
        } else if (key === COMPARING_KEYWORD && value === true) {
            yield [`${at}/${key}`, `${key} compares every item with every other, and`];
        }
    }
    // One with a wrong reference is refused already, on every path.
    const what = refProblems(schema).length === 0 ? unbounded(schema) : undefined;
    if (what !== undefined) {
        yield ["", what];
    }
}
