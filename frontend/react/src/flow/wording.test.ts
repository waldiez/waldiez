/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { inWords } from "./wording";

test.each([
    [
        "type",
        'Instance type "string" is invalid. Expected "integer".',
        "is text, and should be a whole number",
    ],
    [
        "type",
        'Instance type "x" is invalid. Expected "string", "array".',
        "is x, and should be text or a list",
    ],
    ["const", 'Instance does not match "llm".', 'should be "llm"'],
    ["enum", 'Instance does not match any of ["a","b"].', 'should be one of "a", "b"'],
    ["enum", "Instance does not match any of [nope.", "should be one of [nope"],
    ["enum", 'Instance does not match any of {"a":1}.', 'should be one of {"a":1}'],
    ["required", 'Instance does not have required property "agent".', "needs “agent”"],
    ["minProperties", "Instance does not have at least 1 properties.", "is empty: add one"],
    ["minProperties", "Instance does not have at least 2 properties.", "needs at least 2"],
    ["maxProperties", "Instance does not have at least 3 properties.", "has more than 3"],
    ["propertyNames", 'Property name "A B" does not match schema.', "“A B” is not a name this takes"],
    ["minItems", "Array has too few items (0 < 1).", "is empty: add one"],
    ["minItems", "Array has too few items (1 < 2).", "needs at least 2"],
    ["maxItems", "Array has too many items (3 > 2).", "has more than 2"],
    ["uniqueItems", "Duplicate items at indexes 0 and 1.", "has the same item twice (1st and 2nd)"],
    ["uniqueItems", "Duplicate items at indexes 2 and 10.", "has the same item twice (3rd and 11th)"],
    ["uniqueItems", "Duplicate items at indexes 10 and 11.", "has the same item twice (11th and 12th)"],
    ["uniqueItems", "Duplicate items at indexes 12 and 20.", "has the same item twice (13th and 21st)"],
    ["uniqueItems", "Duplicate items at indexes 21 and 22.", "has the same item twice (22nd and 23rd)"],
    ["minimum", "0 is less than 1.", "is below the least, 1"],
    ["minimum", "0 is less than or equal to  0.", "should be more than 0"],
    ["maximum", "9 is greater than 5.", "is above the most, 5"],
    ["maximum", "5 is greater than or equal to  5.", "should be less than 5"],
    ["exclusiveMinimum", "0 is less than 0.", "should be more than 0"],
    ["exclusiveMaximum", "5 is greater than or equal to 5.", "should be less than 5"],
    ["multipleOf", "3 is not a multiple of 2.", "should be a multiple of 2"],
    ["minLength", "String is too short (0 < 1).", "is empty"],
    ["minLength", "String is too short (1 < 3).", "is too short: at least 3 characters"],
    ["maxLength", "String is too long (9 > 8).", "is too long: at most 8 characters"],
    ["pattern", "String does not match pattern.", "is not in the form this takes"],
    ["format", 'String does not match format "uri".', "is not an address (URL)"],
    ["format", 'String does not match format "ipv4".', "is not a valid ipv4"],
    ["dependentRequired", 'Instance has "a" but does not have "b".', "has “a”, which needs “b” too"],
    [
        "oneOf",
        "Instance does not match exactly one subschema (0 matches).",
        "is none of the forms this takes",
    ],
    ["contains", "Array does not contain item matching schema.", "has none of the items it needs"],
    ["allOf", "Instance does not match every subschema.", "Instance does not match every subschema."],
    ["type", "a message not known", "a message not known"],
    ["type", 'Instance type "null" is invalid. Expected "file".', "is nothing (null), and should be file"],
])("%s: %j is said as %j", (keyword, message, said) => {
    expect(inWords(keyword, message)).toBe(said);
});
