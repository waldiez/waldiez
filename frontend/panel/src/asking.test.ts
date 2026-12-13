/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined } from "../../testing/flows";
import { answerOf, posted, readOpen, runOf, runsRoute, startedRun, stopRoute } from "./asking";

const asked = {
    id: "waldiez-r1-3",
    agent_id: "a-1",
    agent: "draft-review",
    text: "Your turn as editor.",
    options: ["APPROVED", 2, "revise"],
    context: "writer: A draft.",
};

test("the open questions of the agent's runs are read, the rest left out", () => {
    const open = readOpen(
        {
            open: [
                asked,
                { ...asked, id: "w2", agent: "draft-review" }, // not a run's
                { ...asked, agent: "other" },
                { ...asked, agent_id: 7 },
                { ...asked, id: "waldiez-r1-4", options: "none", text: null, context: 1 },
                "not a question",
            ],
        },
        "draft-review",
    );
    expect(open).toEqual([
        {
            id: "waldiez-r1-3",
            agentId: "a-1",
            run: "r1",
            text: "Your turn as editor.",
            options: ["APPROVED", "revise"],
            context: "writer: A draft.",
        },
        { id: "waldiez-r1-4", agentId: "a-1", run: "r1", text: "", options: [], context: "" },
    ]);
    expect(readOpen({ open: [{ ...asked, id: "waldiez-odd" }] }, "draft-review")[0]?.run).toBeUndefined();
});

test.each([
    ["waldiez-r1-3", "r1"],
    ["waldiez-a-b-12", "a-b"],
    ["waldiez-r1-x", undefined],
    ["waldiez--3", undefined],
    ["waldiez-r1", undefined],
])("the question %s is asked by run %s", (id, run) => {
    expect(runOf(id)).toBe(run);
});

test.each([null, {}, { open: "none" }])("%j has no open question", value => {
    expect(readOpen(value, "draft-review")).toEqual([]);
});

test("an option is picked, words are sent as text, on the question's route", () => {
    const [picking, saying] = readOpen(
        { open: [asked, { ...asked, id: "waldiez-r1-4", options: [] }] },
        "draft-review",
    );
    expect(answerOf(defined(picking), "revise")).toEqual({
        path: "/api/questions/a-1/waldiez-r1-3/answer",
        body: '{"option":"revise"}',
    });
    expect(answerOf(defined(saying), "fine").body).toBe('{"text":"fine"}');
    expect(runsRoute("a b")).toBe("/api/waldiez/flows/a%20b/runs");
    expect(posted("{}")).toEqual({
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
    });
});

test("a started run's id is read from the runs route's answer, when it is one", () => {
    expect(startedRun({ run: "r2", events: "extensions/waldiez/x/turns" })).toBe("r2");
    expect(startedRun({ run: 2 })).toBeUndefined();
    expect(startedRun("r2")).toBeUndefined();
    expect(stopRoute("draft review", "r/2")).toBe("/api/waldiez/flows/draft%20review/runs/r%2F2/stop");
});
