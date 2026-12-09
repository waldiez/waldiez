/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, exampleNames, exampleText, put, type Json } from "../../../testing/flows";
import { parseFlow, parseFlowText, type Parsed } from "./parse";
import type { Problem } from "./problems";

/** The review example with ``edits`` (dotted path, value) applied. */
function review(...edits: [string, Json][]): Json {
    const flow = example("review.waldiez");
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow;
}

/** What ``parsed`` says is wrong: always errors, so each as where and what. */
function problems(parsed: Parsed): readonly Omit<Problem, "severity">[] {
    if (parsed.ok) {
        return [];
    }
    expect(parsed.problems.every(p => p.severity === "error")).toBe(true);
    return parsed.problems.map(({ pointer, message }) => ({ pointer, message }));
}

test.each(exampleNames())("%s is a flow", name => {
    const parsed = parseFlow(example(name));
    expect(problems(parsed)).toEqual([]);
    expect(parsed.ok && parsed.flow.schema).toBe(1);
});

test.each([[null], [[]], ["flow"], [3]])("%j is not a flow", data => {
    expect(problems(parseFlow(data))).toEqual([{ pointer: "", message: "a flow is a JSON object" }]);
});

test("a file without a schema is a 0.7 one", () => {
    const [problem] = problems(parseFlow({ type: "flow", version: "0.7.1" }));
    expect(problem?.message).toMatch(/waldiez 0\.7 file/);
    expect(problems(parseFlow({ data: {} }))[0]?.message).toMatch(/waldiez 0\.7 file/);
    expect(problems(parseFlow({ type: "other" }))[0]?.message).toMatch(/^not a flow: it has no "schema"/);
    expect(problems(parseFlow({}))[0]?.message).toMatch(/^not a flow: it has no "schema"/);
});

test.each([[2], ["1"], [true]])("schema %j is not one this version reads", version => {
    expect(problems(parseFlow({ schema: version }))).toEqual([
        {
            pointer: "/schema",
            message: `schema ${JSON.stringify(version)} is not one this version reads (1)`,
        },
    ]);
});

test("a tagged object is explained by the branch its kind picks", () => {
    const parsed = parseFlow(
        review(
            ["conversations.review.routing.transitions.0.then", { kind: "terminate", outcome: "maybe" }],
            ["participants.critic.colour", "red"],
        ),
    );
    expect(problems(parsed)).toEqual([
        { pointer: "/participants/critic/colour", message: "is not allowed here" },
        {
            pointer: "/conversations/review/routing/transitions/0/then/outcome",
            message: 'should be one of "success", "failure"',
        },
    ]);
});

test("a schedule is explained by the branch its type picks, as Python does", () => {
    const pointers = problems(parseFlow(review(["agent.schedule", { type: "daily", at: "nine" }]))).map(
        p => p.pointer,
    );
    expect(pointers).toEqual(["/agent/schedule/at"]);
});

test("a kind no branch has is said once, with the kinds there are", () => {
    const pointers = problems(parseFlow(review(["participants.writer.kind", "robot"])));
    expect(pointers).toEqual([
        {
            pointer: "/participants/writer",
            message: "is none of the forms this takes",
        },
        {
            pointer: "/participants/writer/kind",
            message: 'should be one of "llm", "human", "function", "agent"',
        },
    ]);
});

test("a union without a kind keeps its own error", () => {
    const parsed = parseFlow(review(["participants.writer.prompt", 3]));
    expect(problems(parsed)).toEqual([
        {
            pointer: "/participants/writer/prompt",
            message: "is none of the forms this takes",
        },
    ]);
});

test.each<[string, Json, string]>([
    ["models.default", { provider: "anthropic", model: "" }, "/models/default/model"],
    ["tools", { t: { kind: "registered", name: "" } }, "/tools/t/name"],
    ["tools", { t: { kind: "mcp", url: "" } }, "/tools/t/url"],
    ["tools", { t: { kind: "mcp", server: "" } }, "/tools/t/server"],
    ["tools", { t: { kind: "mcp", command: ["npx", ""] } }, "/tools/t/command/1"],
    ["agent.subscribes", "", "/agent/subscribes"],
    ["agent.subscribes", ["a", ""], "/agent/subscribes/1"],
    ["agent.publishes", "", "/agent/publishes"],
])("an empty %s is said at its field, as Python does", (path, value, where) => {
    expect(problems(parseFlow(review([path, value]))).map(p => p.pointer)).toEqual([where]);
});

test("plain problems are reported where they are", () => {
    const parsed = parseFlow(
        review(["models.default.base_url", "https://example.test"], ["conversations.review.max_turns", 0]),
    );
    expect(problems(parsed)).toEqual([
        { pointer: "/models/default/base_url", message: "is not allowed here" },
        { pointer: "/conversations/review/max_turns", message: "is below the least, 1" },
    ]);
});

test("text is read as JSON first", () => {
    expect(parseFlowText(exampleText("review.waldiez")).ok).toBe(true);
    const [problem] = problems(parseFlowText("{ not json"));
    expect(problem?.pointer).toBe("");
    expect(problem?.message).toMatch(/^not JSON: /);
});

test("only a SyntaxError is explained as text that is not JSON", () => {
    const failure = new RangeError("out of memory");
    vi.spyOn(JSON, "parse").mockImplementation(() => {
        throw failure;
    });
    expect(() => parseFlowText("{}")).toThrow(failure);
});
