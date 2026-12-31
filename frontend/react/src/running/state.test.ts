/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { asked, heard, lost, NOTHING_RUN, reached, steppable, type RunState } from "./state";

const speaking = { event: "speaking", run: "r1", seq: 1, conversation: "c", depth: 0, turn: 1, speaker: "a" };
const done = {
    event: "done",
    run: "r1",
    seq: 2,
    outcome: "success",
    conversation: "c",
    reason: "ok",
    output: null,
    total_cost_usd: 0,
};
const question = {
    type: "question",
    id: "q1",
    text: "Approve?",
    options: ["yes", 2, "no"],
    context: "the draft",
};

function after(...messages: unknown[]): RunState {
    return messages.reduce<RunState>(
        (state, message) => heard(state, message, 0),
        asked(NOTHING_RUN, "here", false),
    );
}

test("a run's events are followed, and its done ends it, with whatever it still asked", () => {
    const going = after({ type: "event", event: speaking }, question);
    expect(going.going).toBe(true);
    expect(going.runs.order).toEqual(["r1"]);
    expect(going.questions).toEqual([
        { id: "q1", text: "Approve?", options: ["yes", "no"], context: "the draft" },
    ]);
    const ended = heard(going, { type: "event", event: done }, 0);
    expect([ended.going, ended.questions]).toEqual([false, []]);
});

test("a run on wactorz is starting until it tells something, or is refused", () => {
    const starting = asked(NOTHING_RUN, "wactorz", false);
    expect(starting.starting).toBe(true);
    expect(heard(starting, { type: "event", event: speaking }, 0).starting).toBe(false);
    expect(heard(starting, { type: "refused", message: "no" }, 0).starting).toBe(false);
    expect(lost(starting, 0, "gone").starting).toBe(false);
});

test("a question no longer waiting goes; one in words has no options", () => {
    const state = after(question, { type: "question", id: "q2", text: "Say?" }, { type: "asked", id: "q1" });
    expect(state.questions).toEqual([{ id: "q2", text: "Say?", options: [], context: "" }]);
});

test("a question with a time limit is waited on until then, by the page's clock", () => {
    const limited = heard(asked(NOTHING_RUN, "here", false), { ...question, timeout_s: 90 }, 1000);
    expect(limited.questions[0]?.until).toBe(91_000);
    const free = heard(asked(NOTHING_RUN, "here", false), { ...question, timeout_s: null }, 1000);
    expect(free.questions[0]).not.toHaveProperty("until");
});

test("a refusal ends the run with why; what the server could not take is said", () => {
    const refused = after({ type: "refused", message: "no", problems: ["/a: b", 3] });
    expect([refused.going, refused.refused]).toEqual([false, { message: "no", problems: ["/a: b"] }]);
    expect(after({ type: "refused", message: "no" }).refused?.problems).toEqual([]);
    expect(after({ type: "error", message: 5 }).trouble).toBe("");
});

test("a new run starts with nothing refused or asked, its runs kept", () => {
    const before = after(
        { type: "event", event: speaking },
        { type: "refused", message: "no", problems: [] },
    );
    const again = asked(before, "here", false);
    expect([again.going, again.refused, again.runs.order]).toEqual([true, undefined, ["r1"]]);
});

test.each([
    null,
    "text",
    { type: "dance" },
    { type: "event", event: { event: "nope" } },
    { type: "question", id: 1 },
])("%j changes nothing", message => {
    const state = asked(NOTHING_RUN, "here", false);
    expect(heard(state, message, 0)).toBe(state);
});

test("a link lost ends what was going, and says so", () => {
    const gone = lost(after(question), 0, "gone");
    expect([gone.going, gone.questions]).toEqual([false, []]);
    expect(gone.trouble).toBe("gone");
    expect(gone.runs.byId.get("r1")?.ended).toBeUndefined(); // it had told nothing
    const told = after({ type: "event", event: speaking });
    const cut = lost(told, 0, "gone").runs.byId.get("r1");
    expect([cut?.ended?.outcome, cut?.ended?.reason, cut?.speaking]).toEqual([
        "stopped",
        "connection lost",
        undefined,
    ]);
    // One already done ended as it did.
    const over = after({ type: "event", event: speaking }, { type: "event", event: done });
    expect(lost(over, 0, "gone").runs.byId.get("r1")).toBe(over.runs.byId.get("r1"));
});

test("each run is timed by the page, from its first event to its done; a lost link ends them", () => {
    const begun = heard(asked(NOTHING_RUN, "wactorz", false), { type: "event", event: speaking }, 1000);
    expect(begun.times.get("r1")).toEqual({ began: 1000 });
    const ended = heard(begun, { type: "event", event: done }, 42_000);
    expect(ended.times.get("r1")).toEqual({ began: 1000, ended: 42_000 });
    // Gone before its done: it ended then; one already done keeps its end.
    expect(lost(begun, 9000, "gone").times.get("r1")).toEqual({ began: 1000, ended: 9000 });
    expect(lost(ended, 99_000, "gone").times.get("r1")).toEqual({ began: 1000, ended: 42_000 });
});

test("the times of runs no longer kept go with them", () => {
    let state = asked(NOTHING_RUN, "here", false);
    for (let n = 1; n <= 30; n += 1) {
        state = heard(state, { type: "event", event: { ...speaking, run: `r${String(n)}` } }, n);
    }
    expect([...state.times.keys()]).toEqual(state.runs.order);
});

test("only a run asked to be stepped can be, the one going, until it is done", () => {
    const event = { type: "event", event: speaking };
    const going = heard(asked(NOTHING_RUN, "here", true), event, 0);
    expect(steppable(going, "r1")).toBe(true);
    expect(steppable(going, "r0")).toBe(false);
    expect(steppable(heard(going, { type: "event", event: done }, 0), "r1")).toBe(false);
    expect(steppable(after(event), "r1")).toBe(false);
});

test("what went wrong with a message is said until the run goes on", () => {
    const told = after({ type: "error", message: "the run was not told" });
    expect(told.trouble).toBe("the run was not told");
    expect(heard(told, { type: "event", event: speaking }, 0)).not.toHaveProperty("trouble");
});

test.each([
    [{ type: "event" }, true],
    [{ type: "error" }, false],
    [{ type: "question" }, undefined],
    [{}, undefined],
    [null, undefined],
    ["event", undefined],
])("%j says whether what the run was told reached it: %s", (message, did) => {
    expect(reached(message)).toBe(did);
});
