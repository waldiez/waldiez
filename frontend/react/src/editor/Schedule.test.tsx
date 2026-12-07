/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import type { JsonObject, JsonValue } from "../flow";
import type { Path } from "./doc";
import { Inspector } from "./Inspector";

function doc(...edits: [string, Json][]): JsonObject {
    const flow = example("review.waldiez");
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

function show(flow: JsonObject): [Path, JsonValue | undefined][] {
    const puts: [Path, JsonValue | undefined][] = [];
    render(
        <Inspector
            settleWith={() => undefined}
            doc={flow}
            flow={undefined}
            selection={{ kind: "flow" }}
            put={(path, value) => {
                puts.push([path, value]);
            }}
            settle={() => undefined}
            select={() => undefined}
            change={() => undefined}
        />,
    );
    return puts;
}

const runs = (): HTMLSelectElement => screen.getByLabelText("Runs by itself");
const field = (label: string): HTMLInputElement => screen.getByLabelText(label);
const AT: Path = ["agent", "schedule"];

test("no schedule: it runs only when asked; each kind starts whole where it can", async () => {
    const puts = show(doc());
    expect(runs().value).toBe("");
    expect(screen.queryByLabelText("Input of a scheduled run")).toBeNull();
    for (const kind of [
        "every so many seconds",
        "every day",
        "on days of the week",
        "once",
        "by a cron expression (export only)",
    ]) {
        await userEvent.selectOptions(runs(), kind);
    }
    expect(puts).toEqual([
        [AT, { type: "interval", seconds: 3600 }],
        [AT, { type: "daily", at: "09:00" }],
        [AT, { type: "weekly", at: "09:00", days: ["mon"] }],
        [AT, { type: "once", at: "" }],
        [AT, { type: "cron", expr: "" }],
    ]);
});

test("weekly: its days in the week's order; to daily keeps the time and zone; to never removes it", async () => {
    const puts = show(
        doc(["agent.schedule", { type: "weekly", at: "07:30", days: ["fri", "mon"], tz: "Europe/Athens" }]),
    );
    expect(screen.getByLabelText<HTMLInputElement>("Mon").checked).toBe(true);
    expect(screen.getByLabelText<HTMLInputElement>("Tue").checked).toBe(false);
    expect(field("At (HH:MM)").value).toBe("07:30");
    expect(field("Time zone").value).toBe("Europe/Athens");
    await userEvent.click(screen.getByLabelText("Wed"));
    await userEvent.click(screen.getByLabelText("Mon"));
    await userEvent.selectOptions(runs(), "every day");
    await userEvent.selectOptions(runs(), "once");
    await userEvent.selectOptions(runs(), "every so many seconds");
    await userEvent.selectOptions(runs(), "never: only when asked");
    expect(puts).toEqual([
        [
            [...AT, "days"],
            ["mon", "wed", "fri"],
        ],
        [[...AT, "days"], ["fri"]],
        [AT, { type: "daily", at: "07:30", tz: "Europe/Athens" }],
        [AT, { type: "once", at: "", tz: "Europe/Athens" }],
        [AT, { type: "interval", seconds: 3600 }],
        [AT, undefined],
    ]);
});

test("an interval's seconds, and the input of a scheduled run", async () => {
    const puts = show(doc(["agent.schedule", { type: "interval", seconds: 60 }]));
    expect(field("Every (seconds)").value).toBe("60");
    expect(screen.queryByLabelText("Time zone")).toBeNull();
    await userEvent.clear(field("Every (seconds)"));
    expect(puts).toEqual([[[...AT, "seconds"], undefined]]);
    expect(screen.getByLabelText("Input of a scheduled run")).toBeTruthy();
});

test("once: its moment; cron: its expression; from once, a day's time starts at nine", async () => {
    const puts = show(doc(["agent.schedule", { type: "once", at: "2026-12-24T18:00" }]));
    expect(field("At (ISO 8601)").value).toBe("2026-12-24T18:00");
    await userEvent.selectOptions(runs(), "every day");
    expect(puts).toEqual([[AT, { type: "daily", at: "09:00" }]]);
});

test("cron's expression is shown", () => {
    show(doc(["agent.schedule", { type: "cron", expr: "0 9 * * *" }]));
    expect(field("Cron expression").value).toBe("0 9 * * *");
});

test("an input with no schedule is still shown; what is not a schedule shows as none", () => {
    show(doc(["agent.schedule", "daily"], ["agent.schedule_input", {}]));
    expect(runs().value).toBe("");
    expect(screen.getByLabelText("Input of a scheduled run")).toBeTruthy();
});

test("a schedule of no kind, days not a list, and a time not a string show as empty", () => {
    show(doc(["agent.schedule", { type: "weekly", at: 9, days: "mon" }]));
    expect(field("At (HH:MM)").value).toBe("");
    expect(screen.getByLabelText<HTMLInputElement>("Mon").checked).toBe(false);
});

test("an interval whose seconds are not a number shows them empty", () => {
    show(doc(["agent.schedule", { type: "interval", seconds: "x" }]));
    expect(field("Every (seconds)").value).toBe("");
});

test("a schedule whose type is not a string chooses nothing", () => {
    show(doc(["agent.schedule", { type: 3 }]));
    expect(runs().value).toBe("");
    expect(field("Time zone").value).toBe("");
});
