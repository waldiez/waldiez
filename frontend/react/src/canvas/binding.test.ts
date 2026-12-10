/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { Agent } from "../flow";
import { bindingOf, scheduleWords, triggerLines, type TriggerNode } from "./binding";

const agent: Agent = { name: "desk", entry: "a" };

test("a flow run only when asked has no binding drawn", () => {
    expect(bindingOf(agent, ["frame:a"])).toEqual({ nodes: [], edges: [] });
});

test("the trigger has its topics and the input's fields, and goes into the first frame", () => {
    const binding = bindingOf(
        {
            ...agent,
            subscribes: ["alerts/fired", "alerts/manual"],
            input_schema: { type: "object", properties: { alert: { type: "string" }, host: {} } },
        },
        ["frame:a", "frame:b"],
    );
    expect(binding.nodes).toEqual([
        {
            type: "trigger",
            id: "agent:in",
            topics: ["alerts/fired", "alerts/manual"],
            fields: ["alert", "host"],
        },
    ]);
    expect(binding.edges).toEqual([{ id: "agent:in", source: "agent:in", target: "frame:a" }]);
});

test("the publish node has its topic and the output's fields, the format's default without one, from the last frame", () => {
    const own = bindingOf({ ...agent, publishes: "out", output: { id: "{input.id}", text: "{result}" } }, [
        "frame:a",
        "frame:b",
    ]);
    expect(own.nodes).toEqual([{ type: "publish", id: "agent:out", topic: "out", fields: ["id", "text"] }]);
    expect(own.edges).toEqual([{ id: "agent:out", source: "frame:b", target: "agent:out" }]);
    expect(bindingOf({ ...agent, publishes: "out" }, ["frame:a"]).nodes[0]).toMatchObject({
        fields: ["result"],
    });
});

test("a schedule alone starts runs; with no frame drawn, nothing is joined", () => {
    const binding = bindingOf(
        {
            ...agent,
            schedule: { type: "interval", seconds: 300 },
            publishes: "out",
            input_schema: { type: "string" },
        },
        [],
    );
    expect(binding.nodes[0]).toEqual({
        type: "trigger",
        id: "agent:in",
        topics: [],
        schedule: "every 5 min",
        fields: [],
    });
    expect(binding.edges).toEqual([]);
});

test("a schedule in words", () => {
    expect(scheduleWords({ type: "interval", seconds: 30 })).toBe("every 30 s");
    expect(scheduleWords({ type: "daily", at: "09:00" })).toBe("daily at 09:00");
    expect(scheduleWords({ type: "weekly", at: "09:00", days: ["mon", "fri"], tz: "Europe/Athens" })).toBe(
        "Mon, Fri at 09:00 (Europe/Athens)",
    );
    expect(scheduleWords({ type: "weekly", at: "08:00", days: ["tue", "wed", "thu", "sat", "sun"] })).toBe(
        "Tue, Wed, Thu, Sat, Sun at 08:00",
    );
    expect(scheduleWords({ type: "once", at: "2027-01-01T09:00:00" })).toBe("once, 2027-01-01T09:00:00");
    expect(scheduleWords({ type: "cron", expr: "0 9 * * 1-5", tz: "UTC" })).toBe("cron 0 9 * * 1-5 (UTC)");
});

test("a trigger's lines: its topics, then its schedule, said as more when there are topics", () => {
    const trigger: TriggerNode = { type: "trigger", id: "agent:in", topics: ["t"], fields: [] };
    expect(triggerLines(trigger)).toEqual(["t"]);
    expect(triggerLines({ ...trigger, schedule: "every 5 min" })).toEqual(["t", "also every 5 min"]);
    expect(triggerLines({ ...trigger, topics: [], schedule: "every 5 min" })).toEqual(["every 5 min"]);
});
