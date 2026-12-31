/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The JSON Schemas a flow carries (`input_schema`, `response_schema`…): whether
 * each is one, and what a value breaks in one.
 *
 * A schema is checked against the 2020-12 metaschema the Python loader uses,
 * written out by `scripts/metaschema.py` with its `$dynamicRef`s made plain
 * `$ref`s, which this validator follows. The words of a problem are this
 * validator's own; the Python loader's library puts them differently.
 */
import { Validator, type OutputUnit, type Schema } from "@cfworker/json-schema";

import metaschema from "./json-schema-2020-12.json";
import type { JsonObject, JsonValue } from "./types";

/** Keywords whose failure only says that something beneath them failed. */
const WRAPPERS: ReadonlySet<string> = new Set([
    "$ref",
    "allOf",
    "properties",
    "patternProperties",
    "additionalProperties",
    "items",
    "prefixItems",
]);

let checker: Validator | undefined;

/** What makes ``schema`` not a JSON Schema, or undefined when it is one. */
export function schemaProblem(schema: JsonObject): string | undefined {
    if (checker === undefined) {
        checker = new Validator(metaschema.root as Schema, "2020-12", false);
        for (const vocabulary of metaschema.vocabularies) {
            checker.addSchema(vocabulary as Schema);
        }
    }
    const result = checker.validate(schema);
    return result.valid ? undefined : said(result.errors)[0];
}

/** What ``value`` breaks in ``schema`` (a valid one), each at its JSON pointer. */
export function valueProblems(schema: JsonObject, value: JsonValue): string[] {
    const result = new Validator(withoutFormats(schema) as Schema, "2020-12", false).validate(value);
    return result.valid ? [] : said(result.errors);
}

/** ``schema`` with no `format`: a remark in 2020-12, which this validator would hold a value to. */
function withoutFormats(schema: JsonValue): JsonValue {
    if (Array.isArray(schema)) {
        return (schema as readonly JsonValue[]).map(withoutFormats);
    }
    if (typeof schema !== "object" || schema === null) {
        return schema;
    }
    // A property may be called `format`: its schema is an object, the keyword's value a name.
    const kept = Object.entries(schema).filter(
        ([key, value]) => key !== "format" || typeof value !== "string",
    );
    return Object.fromEntries(kept.map(([key, value]) => [key, withoutFormats(value)]));
}

function said(units: readonly OutputUnit[]): string[] {
    return units
        .filter(unit => !WRAPPERS.has(unit.keyword))
        .map(unit => {
            const at = unit.instanceLocation.replace(/^#/, "");
            return at === "" ? unit.error : `at ${at}: ${unit.error}`;
        });
}
