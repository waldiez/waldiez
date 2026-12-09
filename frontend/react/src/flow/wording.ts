/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the schema validator says, in words a person editing a flow reads.
 * The validator (`@cfworker/json-schema`) says "Instance does not have at
 * least 1 properties" and the like. Each of its messages is matched by its
 * keyword, and the values it names are said again plainly. A message not
 * known here is kept as the validator gave it.
 */

/** How JSON's types are said. */
const TYPES: Readonly<Record<string, string>> = {
    string: "text",
    integer: "a whole number",
    number: "a number",
    boolean: "true or false",
    object: "a set of fields",
    array: "a list",
    null: "nothing (null)",
};

/** How a few formats are said. */
const FORMATS: Readonly<Record<string, string>> = {
    uri: "an address (URL)",
    "uri-reference": "an address (URL)",
    "date-time": "a date and time",
    date: "a date",
    email: "an email address",
};

type Rewording = readonly [RegExp, (...groups: string[]) => string];

/** For each keyword, the validator's message and what it is said as. */
const REWORDINGS: Readonly<Record<string, Rewording>> = {
    type: [
        /^Instance type "(\w+)" is invalid\. Expected "(.+)"\.$/u,
        (given, expected) => typed(given, expected),
    ],
    const: [/^Instance does not match (.+)\.$/u, value => `should be ${value}`],
    enum: [/^Instance does not match any of (.+)\.$/u, values => `should be one of ${listed(values)}`],
    required: [/^Instance does not have required property "(.+)"\.$/u, key => `needs “${key}”`],
    minProperties: [
        /at least (\d+) properties/u,
        n => (n === "1" ? "is empty: add one" : `needs at least ${n}`),
    ],
    maxProperties: [/at least (\d+) properties/u, n => `has more than ${n}`],
    propertyNames: [
        /^Property name "(.+)" does not match schema\.$/u,
        key => `“${key}” is not a name this takes`,
    ],
    minItems: [/< (\d+)\)/u, n => (n === "1" ? "is empty: add one" : `needs at least ${n}`)],
    maxItems: [/> (\d+)\)/u, n => `has more than ${n}`],
    uniqueItems: [
        /indexes (\d+) and (\d+)/u,
        (j, k) => `has the same item twice (${ordinal(j)} and ${ordinal(k)})`,
    ],
    minimum: [
        /is less than (or equal to )? ?(.+)\.$/u,
        (or, n) => (or === "" ? `is below the least, ${n}` : `should be more than ${n}`),
    ],
    maximum: [
        /is greater than (or equal to )? ?(.+)\.$/u,
        (or, n) => (or === "" ? `is above the most, ${n}` : `should be less than ${n}`),
    ],
    exclusiveMinimum: [/is less than (.+)\.$/u, n => `should be more than ${n}`],
    exclusiveMaximum: [/or equal to (.+)\.$/u, n => `should be less than ${n}`],
    multipleOf: [/a multiple of (.+)\.$/u, n => `should be a multiple of ${n}`],
    minLength: [/< (\d+)\)/u, n => (n === "1" ? "is empty" : `is too short: at least ${n} characters`)],
    maxLength: [/> (\d+)\)/u, n => `is too long: at most ${n} characters`],
    pattern: [/^String does not match pattern\.$/u, () => "is not in the form this takes"],
    format: [/format "(.+)"/u, format => `is not ${FORMATS[format] ?? `a valid ${format}`}`],
    dependentRequired: [
        /has "(.+)" but does not have "(.+)"/u,
        (key, other) => `has “${key}”, which needs “${other}” too`,
    ],
    oneOf: [/exactly one subschema/u, () => "is none of the forms this takes"],
    contains: [/./u, () => "has none of the items it needs"],
};

/** The validator's message for ``keyword``, in words; kept as it is when it is not one known here. */
export function inWords(keyword: string, message: string): string {
    const rewording = REWORDINGS[keyword];
    const found = rewording?.[0].exec(message);
    return rewording === undefined || found === null || found === undefined
        ? message
        : rewording[1](...found.slice(1).map((group: string | undefined) => group ?? ""));
}

function typed(given: string, expected: string): string {
    const wanted = expected.split('", "').map(type => TYPES[type] ?? type);
    return `is ${TYPES[given] ?? given}, and should be ${wanted.join(" or ")}`;
}

/** A JSON list of values, said as a list. */
function listed(json: string): string {
    let values: unknown;
    try {
        values = JSON.parse(json);
    } catch {
        return json;
    }
    return Array.isArray(values) ? values.map(value => JSON.stringify(value)).join(", ") : json;
}

/** The item at a list's index, counted from one. */
function ordinal(index: string): string {
    const n = Number(index) + 1;
    const suffix =
        n % 10 === 1 && n % 100 !== 11
            ? "st"
            : n % 10 === 2 && n % 100 !== 12
              ? "nd"
              : n % 10 === 3 && n % 100 !== 13
                ? "rd"
                : "th";
    return `${String(n)}${suffix}`;
}
