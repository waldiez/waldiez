/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { givenInput, inputHint } from "./input";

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
    put(doc, "agent.input_schema", schema as never);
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
