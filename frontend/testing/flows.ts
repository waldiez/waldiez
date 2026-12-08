/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Test helpers: the repository's example flows and fixtures, and editing JSON
 * by dotted paths, so a test reads as the change it makes to a file (as the
 * Python tests' `conftest.py` does).
 */
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

/** Any JSON value, as a test edits it. */
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

/** The repository's root, which the test configuration passes in. */
function repo(...parts: string[]): string {
    const root = process.env["WALDIEZ_REPO"];
    if (root === undefined) {
        throw new Error("WALDIEZ_REPO is not set: run the tests through vitest.config.ts");
    }
    return join(root, ...parts);
}

function read(path: string): Json {
    return JSON.parse(readFileSync(path, "utf8")) as Json;
}

/** The example flows the Python tests load, by file name. */
export function exampleNames(): string[] {
    return readdirSync(repo("tests", "flows"))
        .filter(name => name.endsWith(".waldiez"))
        .sort();
}

/** A fresh copy of an example flow. */
export function example(name: string): Json {
    return read(repo("tests", "flows", name));
}

/** An example flow's text, as a file holds it. */
export function exampleText(name: string): string {
    return readFileSync(repo("tests", "flows", name), "utf8");
}

/** The conformance fixtures every engine passes, by file name, with their content. */
export function conformance(): [string, Json][] {
    const dir = repo("tests", "conformance");
    return readdirSync(dir)
        .filter(name => name.endsWith(".json"))
        .sort()
        .map(name => [name, read(join(dir, name))]);
}

/** The value at a dotted path (list items by index). */
export function node(doc: Json, path: string): Json {
    let current = doc;
    for (const part of path === "" ? [] : path.split(".")) {
        const next: Json | undefined = Array.isArray(current)
            ? current[Number(part)]
            : typeof current === "object" && current !== null
              ? current[part]
              : undefined;
        if (next === undefined) {
            throw new Error(`nothing at ${path}`);
        }
        current = next;
    }
    return current;
}

/** Set the value at a dotted path. */
export function put(doc: Json, path: string, value: Json): void {
    const dot = path.lastIndexOf(".");
    const parent = node(doc, dot === -1 ? "" : path.slice(0, dot));
    const last = path.slice(dot + 1);
    if (Array.isArray(parent)) {
        parent[Number(last)] = value;
    } else if (typeof parent === "object" && parent !== null) {
        parent[last] = value;
    } else {
        throw new Error(`${path}: its parent is not a container`);
    }
}

/** Append ``value`` to the list at a dotted path. */
export function append(doc: Json, path: string, value: Json): void {
    const items = node(doc, path);
    if (!Array.isArray(items)) {
        throw new Error(`${path} is not a list`);
    }
    items.push(value);
}

/** Remove the key at a dotted path. */
export function drop(doc: Json, path: string): void {
    const dot = path.lastIndexOf(".");
    const parent = node(doc, dot === -1 ? "" : path.slice(0, dot));
    if (typeof parent !== "object" || parent === null || Array.isArray(parent)) {
        throw new Error(`${path}: its parent is not an object`);
    }
    // eslint-disable-next-line @typescript-eslint/no-dynamic-delete -- a test's edit of plain JSON
    delete parent[path.slice(dot + 1)];
}

/** What every shared case has: an example flow, and the edits made to it. */
export interface Case {
    readonly name: string;
    readonly flow: string;
    readonly edits: readonly {
        readonly put?: string;
        readonly append?: string;
        readonly drop?: string;
        readonly value?: Json;
    }[];
}

/**
 * One of the cases the Python loader and the editor both run: the checks'
 * (`tests/checks/cases.json`) or the flow runner's refusals (`refusals.json`,
 * each judged by its `policy`, Python's field names, else the default).
 */
export interface CheckCase extends Case {
    readonly problems: readonly string[];
    readonly policy?: Json;
}

/** A flow's needs, as both sides tell them (`needs.json`). */
export interface NeedCase extends Case {
    readonly needs: readonly string[];
    readonly system_model: boolean;
    readonly extras: readonly string[];
}

/** The cases in ``file`` (`tests/checks/`), each with its flow edited as the case says. */
export function checkCases<T extends Case = CheckCase>(file = "cases.json"): [T, Json][] {
    const cases = read(repo("tests", "checks", file)) as unknown as T[];
    return cases.map(each => {
        const doc = example(each.flow);
        for (const edit of each.edits) {
            const value = structuredClone(edit.value ?? null);
            if (edit.put !== undefined) {
                put(doc, edit.put, value);
            } else if (edit.append !== undefined) {
                append(doc, edit.append, value);
            } else {
                drop(doc, edit.drop ?? "");
            }
        }
        return [each, doc];
    });
}

/** ``value``, which a test expects to be there; a failure says so when it is not. */
export function defined<T>(value: T | null | undefined, what = "a value"): T {
    if (value === undefined || value === null) {
        throw new Error(`expected ${what}`);
    }
    return value;
}
