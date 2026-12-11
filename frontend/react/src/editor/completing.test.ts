/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { Expression } from "../flow";
import { begunAt, completed, matching } from "./completing";

const LAST_TEXT: Expression = { text: "{last.text}", says: "the last turn's text" };
const OFFERS: readonly Expression[] = [
    LAST_TEXT,
    { text: "{input.topic}", says: "the input's topic" },
    { text: "{review.verdict}", says: "the review's verdict" },
    { text: "{input}", says: "the run's input" },
    { text: "{previous.result}", says: "the conversation before's result" },
];

test.each([
    ["Hi {", 4, { from: 3, to: 4, typed: "" }],
    ["Hi {inp", 7, { from: 3, to: 7, typed: "inp" }],
    ["Hi {input.to", 12, { from: 3, to: 12, typed: "input.to" }],
    ["{a} and {la", 11, { from: 8, to: 11, typed: "la" }],
    ["Hi {inp and more", 7, { from: 3, to: 7, typed: "inp" }],
])("%j at %i begins an expression", (text, caret, begun) => {
    expect(begunAt(text, caret)).toEqual(begun);
});

test.each([
    ["Hi there", 8],
    ["Hi {input}", 10], // closed
    ["Hi {in put", 10], // a space ends it
    ["Hi {Input", 9], // a root is lower case
    ["Hi {input", 2], // the caret before it
])("%j at %i begins none", (text, caret) => {
    expect(begunAt(text, caret)).toBeUndefined();
});

test("what is typed matches offers it begins first, then those it is in, case aside", () => {
    expect(matching(OFFERS, "").map(o => o.text)).toEqual(OFFERS.map(o => o.text));
    expect(matching(OFFERS, "INPUT").map(o => o.text)).toEqual(["{input.topic}", "{input}"]);
    expect(matching(OFFERS, "re").map(o => o.text)).toEqual(["{review.verdict}", "{previous.result}"]);
    expect(matching(OFFERS, "nothing")).toEqual([]);
});

test.each([
    ["Hi {la", 6, "Hi {last.text}", 14],
    ["Hi {la and on", 6, "Hi {last.text} and on", 14],
    ["Hi {la}", 6, "Hi {last.text}", 14], // its } is not doubled
    ["Hi {la|st.x} on", 6, "Hi {last.text} on", 14], // the rest of it goes too
    ["Hi {last.te", 11, "Hi {last.text}", 14],
])("%j completed at %i reads %j", (text, caret, after, at) => {
    const plain = text.replace("|", "");
    const begun = begunAt(plain, caret) ?? { from: -1, to: -1, typed: "none begun" };
    expect(completed(plain, begun, LAST_TEXT)).toEqual({ text: after, caret: at });
});
