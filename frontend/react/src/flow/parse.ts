/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Reading a `.waldiez` file: its JSON checked against the format's schema.
 *
 * The same JSON Schema the Python loader checks first, so a file the canvas
 * takes is one the loader's first stage takes too. The loader's second stage
 * (references between ids, templates, the data path) is not repeated here:
 * a canvas draws whatever ids a file names, and marks the ones that are missing.
 *
 * The validator interprets the schema rather than compiling it to code, so it
 * runs on pages that forbid `eval`, the wactorz dashboard among them.
 */
import { Validator, type OutputUnit, type Schema } from "@cfworker/json-schema";

import schema from "../../../../waldiez/flow/schema/flow-1.json";
import { readJson, whyNotRead } from "./json";
import type { Problem } from "./problems";
import { inWords } from "./wording";
import type { Flow } from "./types";

/** The schema numbers this library reads. */
export const SUPPORTED_SCHEMAS: readonly number[] = [1];

/** A file read as a flow, or why it is not one. */
export type Parsed =
    | { readonly ok: true; readonly flow: Flow }
    | { readonly ok: false; readonly problems: readonly Problem[] };

/**
 * Keywords whose failure only says that something beneath them failed. The
 * failure beneath says what, so these are left out of what is reported.
 */
const WRAPPERS: ReadonlySet<string> = new Set([
    "$ref",
    "allOf",
    "properties",
    "patternProperties",
    "additionalProperties",
    "items",
    "prefixItems",
    "if",
    "then",
    "else",
]);

let validator: Validator | undefined;
let lenient: Validator | undefined;

/** The flow in ``data`` (parsed JSON), or every problem the schema finds in it. */
export function parseFlow(data: unknown): Parsed {
    validator ??= new Validator(schema as Schema, "2020-12", false);
    return parseWith(validator, data);
}

/**
 * As `parseFlow`, but with no participant or no conversation allowed: a flow
 * being made, which a canvas can draw (`drawableFlow`), though no runner runs it.
 */
export function parseFlowBeingMade(data: unknown): Parsed {
    lenient ??= new Validator(withEmptyCollections(schema as Schema), "2020-12", false);
    return parseWith(lenient, data);
}

/** The schema, with ``participants`` and ``conversations`` allowed to be empty. */
function withEmptyCollections(strict: Schema): Schema {
    const copy = structuredClone(strict) as Schema & { properties: Record<string, Record<string, unknown>> };
    for (const key of ["participants", "conversations"]) {
        delete copy.properties[key]?.minProperties;
    }
    return copy;
}

function parseWith(checker: Validator, data: unknown): Parsed {
    if (typeof data !== "object" || data === null || Array.isArray(data)) {
        return refused("", "a flow is a JSON object");
    }
    if (!("schema" in data)) {
        return noSchema(data);
    }
    const version: unknown = data.schema;
    if (typeof version !== "number" || !SUPPORTED_SCHEMAS.includes(version)) {
        return refused(
            "/schema",
            `schema ${JSON.stringify(version)} is not one this version reads (${SUPPORTED_SCHEMAS.join(", ")})`,
        );
    }
    const result = checker.validate(data);
    if (result.valid) {
        return { ok: true, flow: data as Flow };
    }
    const explained = explain(result.errors).filter(e => !WRAPPERS.has(e.keyword));
    return { ok: false, problems: explained.map(problem) };
}

/** An object with no `schema`: a 0.7 file (what every one has: "type": "flow", or its "data"), or no flow. */
function noSchema(data: object): Parsed {
    return "data" in data || ("type" in data && data.type === "flow")
        ? refused("", "this is a waldiez 0.7 file (it has no `schema`): open it with waldiez 0.7")
        : refused("", 'not a flow: it has no "schema" (a flow file begins with "schema": 1)');
}

/** A file's text read as a flow: JSON first, then `parseFlow`. */
export function parseFlowText(text: string): Parsed {
    let data: unknown;
    try {
        data = readJson(text);
    } catch (error: unknown) {
        // It throws a SyntaxError for text that is not JSON, and nothing
        // else for a string; anything else is not this function's to explain.
        if (!(error instanceof SyntaxError)) {
            throw error;
        }
        return refused("", whyNotRead(error));
    }
    return parseFlow(data);
}

/**
 * The errors that say what is wrong, rather than "not valid under any of"
 * (the Python loader's `_explain`, the same rule).
 *
 * The format's tagged objects (tools, participants, conditions, targets) are a
 * `oneOf` over their `kind`, and a schedule over its `type`. When one branch's
 * tag matches, that branch's own errors are the useful ones; otherwise the
 * `oneOf`'s error stands. An untagged `oneOf` (a string or a list of them) is
 * explained the same way, by the one branch of the value's type.
 *
 * The validator reports depth first, so a `oneOf`'s branches are the run of
 * errors after it whose keyword location is beneath it. A key no branch allows
 * is reported at its own instance location instead, right after the error of
 * the branch that refused it.
 */
function explain(units: readonly OutputUnit[]): OutputUnit[] {
    const explained: OutputUnit[] = [];
    let i = 0;
    for (let unit = units[i]; unit !== undefined; unit = units[i]) {
        i += 1;
        if (unit.keyword !== "oneOf") {
            explained.push(unit);
            continue;
        }
        const branches = new Map<string, OutputUnit[]>();
        const within = `${unit.keywordLocation}/`;
        let branch: string | undefined;
        for (let next = units[i]; next !== undefined; next = units[i]) {
            branch = next.keywordLocation.startsWith(within)
                ? next.keywordLocation.slice(within.length).split("/", 1)[0]
                : next.keyword === "false"
                  ? branch
                  : undefined;
            if (branch === undefined) {
                break;
            }
            branches.set(branch, [...(branches.get(branch) ?? []), next]);
            i += 1;
        }
        const tags = TAGS.map(tag => `${unit.instanceLocation}/${tag}`);
        const ruledOut = (e: OutputUnit): boolean =>
            (KIND_KEYWORDS.has(e.keyword) && tags.includes(e.instanceLocation)) ||
            (e.keyword === "type" && e.instanceLocation === unit.instanceLocation);
        const [only, ...others] = [...branches.values()].filter(errors => !errors.some(ruledOut));
        if (only !== undefined && others.length === 0) {
            explained.push(...explain(only));
        } else {
            explained.push(unit);
        }
    }
    return explained;
}

/** The keys a tagged object is told apart by. */
const TAGS: readonly string[] = ["kind", "type"];

/** The keywords a branch's tag is checked with. */
const KIND_KEYWORDS: ReadonlySet<string> = new Set(["const", "enum"]);

function refused(pointer: string, message: string): Parsed {
    return { ok: false, problems: [{ pointer, message, severity: "error" }] };
}

function problem(unit: OutputUnit): Problem {
    const message = unit.keyword === "false" ? "is not allowed here" : inWords(unit.keyword, unit.error);
    return { pointer: unit.instanceLocation.replace(/^#/, ""), message, severity: "error" };
}
