/**
 * SPDX-License-Identifier: Apache-2.0
 */
import {
    conditionOf,
    fieldOf,
    kindOf,
    newTransition,
    targetOf,
    textOfValue,
    valueOfText,
    type Scope,
} from "./routing";

const scope: Scope = {
    members: ["writer", "critic"],
    tools: ["search"],
    models: ["fast"],
    conversations: ["other"],
};
const none: Scope = { members: [], tools: [], models: [], conversations: [] };
const said = { kind: "text_contains", text: "APPROVED" };

test("a kind and a field are read only from an object that has them", () => {
    expect([kindOf(said), kindOf({ kind: 3 }), kindOf("x"), kindOf(undefined)]).toEqual([
        "text_contains",
        undefined,
        undefined,
        undefined,
    ]);
    expect([fieldOf(said, "text"), fieldOf(said, "nope"), fieldOf([], "text")]).toEqual([
        "APPROVED",
        undefined,
        undefined,
    ]);
});

test.each([
    ["text_equals", said, { kind: "text_equals", text: "APPROVED" }],
    ["text_contains", { kind: "always" }, { kind: "text_contains", text: "DONE" }],
    ["text_contains", { kind: "text_equals", text: "" }, { kind: "text_contains", text: "DONE" }],
    ["from", said, { kind: "from", participant: "writer" }],
    ["tool_called", said, { kind: "tool_called", tool: "search" }],
    ["context_equals", said, { kind: "context_equals", key: "", value: "" }],
    ["all", said, { kind: "all", of: [said] }],
    ["any", undefined, { kind: "any", of: [{ kind: "always" }] }],
    ["not", said, { kind: "not", condition: said }],
    ["always", said, { kind: "always" }],
    ["unheard-of", said, { kind: "always" }],
])("switching to %s from %j keeps what fits", (kind, before, made) => {
    expect(conditionOf(kind, before, scope)).toEqual(made);
});

test("with nothing to name, a condition names nothing yet", () => {
    expect(conditionOf("from", undefined, none)).toEqual({ kind: "from", participant: "" });
    expect(conditionOf("tool_called", undefined, none)).toEqual({ kind: "tool_called", tool: "" });
});

test.each([
    ["participant", { kind: "participant", participant: "writer" }],
    ["choose", { kind: "choose", among: ["writer", "critic"], by: { random: true } }],
    ["conversation", { kind: "conversation", conversation: "other" }],
    ["terminate", { kind: "terminate", reason: "done" }],
    ["stay", { kind: "stay" }],
])("a new %s target", (kind, made) => {
    expect(targetOf(kind, scope)).toEqual(made);
});

test("with nothing to name, a target names nothing yet", () => {
    expect(targetOf("participant", none)).toEqual({ kind: "participant", participant: "" });
    expect(targetOf("conversation", none)).toEqual({ kind: "conversation", conversation: "" });
});

test("a new transition has the first free id, and ends on DONE", () => {
    expect(newTransition(["t-1", "t-3"])).toEqual({
        id: "t-2",
        when: { kind: "text_contains", text: "DONE" },
        then: { kind: "terminate", reason: "done" },
    });
});

test.each([
    ["5", 5, "5"],
    ["true", true, "true"],
    ['"5"', "5", '"5"'],
    ["ready", "ready", "ready"],
    ["", "", ""],
    ['{"a": 1}', { a: 1 }, '{"a":1}'],
] as const)("the context value typed as %j is %j, shown as %j", (typed, value, shown) => {
    expect(valueOfText(typed)).toEqual(value);
    expect(textOfValue(value)).toBe(shown);
});

test("no value shows as nothing", () => {
    expect(textOfValue(undefined)).toBe("");
});
