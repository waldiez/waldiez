/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { checkCases, example, put } from "../../../testing/flows";
import { parseFlow } from "./parse";
import { problemText } from "./problems";
import {
    DEFAULT_POLICY,
    general,
    nesting,
    refusals,
    shortestGap,
    worstTurns,
    type DataPathPolicy,
} from "./refusals";
import type { Flow } from "./types";

function parsed(doc: unknown): Flow {
    const result = parseFlow(doc);
    if (!result.ok) {
        throw new Error(`the flow does not parse: ${JSON.stringify(result.problems)}`);
    }
    return result.flow;
}

// The Python loader runs the same cases (`tests/test_refusal_cases.py`).
test.each(checkCases("refusals.json").map(([each, doc]) => [each.name, each, doc] as const))(
    "%s",
    (_name, each, doc) => {
        const policy = { ...DEFAULT_POLICY, ...(each.policy as Partial<DataPathPolicy> | undefined) };
        const found = refusals(parsed(doc), policy);
        expect(found.map(problemText)).toEqual(each.problems);
        expect(found.every(p => p.severity === "error")).toBe(true);
    },
);

test("the default policy is the flow runner's own", () => {
    expect(refusals(parsed(example("review.waldiez")))).toEqual([]);
});

test("calls in a cycle, which the loader refuses, count as nothing here; a call to nowhere too", () => {
    const doc = example("support.waldiez");
    put(doc, "conversations.status-check.routing.default", { kind: "conversation", conversation: "desk" });
    put(doc, "conversations.desk.routing.transitions.1.then", { kind: "conversation", conversation: "gone" });
    const flow = parsed(doc);
    expect(nesting(flow).get("desk")).toBe(2);
    // status-check calls desk back, which is still being measured: 2 × (1 + 0); desk: 20 × (1 + 2 + 0).
    expect(worstTurns(flow).get("desk")).toBe(60);
});

test.each([
    [{ type: "weekly", at: "09:00", days: ["wed"] }, 7 * 86_400],
    [{ type: "weekly", at: "09:00", days: ["sun", "mon"] }, 86_400],
    [{ type: "daily", at: "09:00" }, 86_400],
    [{ type: "cron", expr: "* * * * *" }, undefined],
] as const)("the shortest gap of %j is %d s", (schedule, gap) => {
    expect(shortestGap(schedule)).toBe(gap);
});

test.each([
    [0.5, "0.5"],
    [300, "300"],
    [123456789, "1.23457e+08"],
    [0.000001, "1e-06"],
    [0.0001, "0.0001"],
    [1_000_000, "1e+06"],
])("%d is written %j, as Python's g format writes it", (x, written) => {
    expect(general(x)).toBe(written);
});

test("what the editor may hold that the loader refuses is judged without failing", () => {
    const doc = example("support.waldiez");
    put(doc, "agent.then", ["desk", "gone"]);
    put(doc, "agent.concurrency", 4);
    put(doc, "agent.max_run_turns", 10);
    const flow = parsed(doc);
    const policy = { ...DEFAULT_POLICY, actor_allowlist: null, model_allowlist: null, max_depth: 0 };
    expect(refusals(flow, policy).map(p => p.pointer)).toEqual([
        "/tools/lookup_order",
        "/tools/issue_refund",
        "/agent/entry",
        "/agent/then/0",
    ]);
});

test("a run with no cap of its own is judged by every conversation it goes through, one not there as none", () => {
    const doc = example("review.waldiez");
    put(doc, "agent.then", ["gone"]);
    const flow = parsed(doc);
    expect(refusals(flow, { ...DEFAULT_POLICY, max_run_turns: 5 }).map(problemText)).toEqual([
        "/agent: a run can take 6 turns with its sub-conversations, more than the 5 this flow runner allows",
    ]);
});

test("one run at a time unless the flow says; the system's model is never refused", () => {
    const doc = example("review.waldiez");
    const agent = (doc as { agent: Record<string, unknown> }).agent;
    delete agent["concurrency"];
    put(doc, "models", {});
    const flow = parsed(doc);
    expect(refusals(flow, { ...DEFAULT_POLICY, max_concurrency: 1 })).toEqual([]);
});

test("a model without a name, which the format does not allow, is said as an empty one", () => {
    const flow = parsed(example("review.waldiez"));
    const nameless = { ...flow, models: { odd: { provider: "openai" } } } as const;
    const writer = { ...flow.participants["writer"], model: "odd" } as Flow["participants"][string];
    expect(refusals({ ...nameless, participants: { writer } }).map(problemText)).toEqual([
        "/models/odd: openai model '' is not in this flow runner's model allowlist" +
            " (the deployment sets which models other than the system's a flow may call)",
    ]);
});
