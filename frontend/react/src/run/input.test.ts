/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { drop, example, put } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { exampleInput, givenInput, inputHint } from "./input";

test.each([
    ["", {}],
    ["  ", {}],
    ['{"id": "d1"}', { id: "d1" }],
    ["hi", { text: "hi" }],
    ["[1]", { text: "[1]" }],
    ["null", { text: "null" }],
])("%j is given as %j", (text, given) => {
    expect(givenInput(text)).toEqual(given);
});

function flowWith(schema: unknown): Flow {
    const doc = example("review.waldiez");
    if (schema === undefined) {
        drop(doc, "agent.input_schema");
    } else {
        put(doc, "agent.input_schema", schema as never);
    }
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error("the example does not load");
    }
    return parsed.flow;
}

test("the hint names what the input must hold, or says what any input may be", () => {
    expect(inputHint(flowWith({ type: "object", required: ["id", "text"] }))).toBe("takes id, text");
    expect(inputHint(flowWith({ type: "object" }))).toBe("text, a JSON object, or nothing");
});

test.each([
    [[{ text: "A post about bees." }, { text: "another" }], "A post about bees."],
    [[{ text: "hi", id: "d1" }], '{"text":"hi","id":"d1"}'],
    [[{ id: "d1" }], '{"id":"d1"}'],
    [[{ text: '{"id": 1}' }], '{"text":"{\\"id\\": 1}"}'],
    [["not an object"], ""],
    [[], ""],
])("the example among %j is typed as %j", (examples, typed) => {
    expect(exampleInput(flowWith({ type: "object", examples }))).toBe(typed);
});

test("a flow with no example, or that takes any input, gives none to type", () => {
    expect(exampleInput(flowWith({ type: "object" }))).toBe("");
    expect(exampleInput(flowWith(undefined))).toBe("");
});
