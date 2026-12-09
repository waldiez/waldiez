/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import type { JsonObject, JsonValue } from "../flow";
import type { Path } from "./doc";
import { Inspector } from "./Inspector";
import type { Selection } from "./selection";

function doc(name: string, ...edits: [string, Json][]): JsonObject {
    const flow = example(name);
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

interface Shown {
    readonly puts: [Path, JsonValue | undefined][];
    readonly picks: Selection[];
    settled: number;
}

function show(flow: JsonObject, id: string): Shown {
    const shown: Shown = { puts: [], picks: [], settled: 0 };
    render(
        <Inspector
            settleWith={() => undefined}
            doc={flow}
            flow={undefined}
            selection={{ kind: "participant", id }}
            put={(path, value) => {
                shown.puts.push([path, value]);
            }}
            settle={() => {
                shown.settled += 1;
            }}
            select={next => {
                shown.picks.push(next);
            }}
            change={() => undefined}
        />,
    );
    return shown;
}

const button = (name: string): HTMLElement => screen.getByRole("button", { name });
const choice = (label: string): HTMLSelectElement => screen.getByLabelText(label);
const finish = (): HTMLInputElement => screen.getByLabelText("Can finish the conversation");

test("an llm's tools: each opens the tool; one added, one taken out, each a step", async () => {
    const shown = show(doc("support.waldiez"), "billing");
    expect([...choice("Add a tool").options].map(o => o.value)).toEqual(["", "kb"]);
    await userEvent.click(button("issue_refund"));
    await userEvent.selectOptions(choice("Add a tool"), "kb");
    await userEvent.click(button("Take issue_refund out"));
    expect(shown.picks).toEqual([{ kind: "tool", id: "issue_refund" }]);
    expect(shown.puts).toEqual([
        [
            ["participants", "billing", "tools"],
            ["lookup_order", "issue_refund", "kb"],
        ],
        [["participants", "billing", "tools"], ["lookup_order"]],
    ]);
    expect(shown.settled).toBe(2);
});

test("the last tool taken out removes the list", async () => {
    const shown = show(doc("support.waldiez"), "tech");
    await userEvent.click(button("Take kb out"));
    expect(shown.puts).toEqual([[["participants", "tech", "tools"], undefined]]);
});

test("handoffs: each opens the participant; added, taken out, and finish turned off", async () => {
    const shown = show(doc("support.waldiez"), "billing");
    expect(finish().checked).toBe(true);
    expect([...choice("Add one to pass to").options].map(o => o.value)).toEqual([
        "",
        "triage",
        "tech",
        "status",
        "checker",
    ]);
    await userEvent.click(button("supervisor"));
    await userEvent.selectOptions(choice("Add one to pass to"), "tech");
    await userEvent.click(button("Take supervisor out"));
    await userEvent.click(finish());
    expect(shown.picks).toEqual([{ kind: "participant", id: "supervisor" }]);
    expect(shown.puts).toEqual([
        [["participants", "billing", "handoffs"], { to: ["supervisor", "tech"], finish: true }],
        [["participants", "billing", "handoffs"], { finish: true }],
        [["participants", "billing", "handoffs"], { to: ["supervisor"] }],
    ]);
});

test("handoffs with neither a participant nor finish are removed; finish turned on makes them", async () => {
    const shown = show(doc("support.waldiez"), "tech");
    await userEvent.click(finish());
    expect(shown.puts).toEqual([[["participants", "tech", "handoffs"], undefined]]);
    cleanup();
    const human = show(doc("support.waldiez"), "supervisor");
    await userEvent.click(finish());
    expect(human.puts).toEqual([[["participants", "supervisor", "handoffs"], { finish: true }]]);
});

test("a person hands off but has no tools", () => {
    show(doc("support.waldiez"), "supervisor");
    expect(screen.queryByText("Tools")).toBeNull();
    expect(screen.getByText("Can pass the turn to")).toBeTruthy();
});

test("a handoff to one in no conversation with it is said to be never offered", () => {
    show(
        doc("support.waldiez", ["participants.triage.handoffs.to", ["billing", "status", "checker"]]),
        "triage",
    );
    expect(screen.getByText(/Never offered: service status, checker are in no conversation/u)).toBeTruthy();
});

test("one never offered is said in the singular; a list with what is not an id keeps the ids", () => {
    show(doc("support.waldiez", ["participants.triage.handoffs.to", ["status", 3]]), "triage");
    expect(screen.getByText(/Never offered: service status is in no conversation/u)).toBeTruthy();
});

test("a structured reply does not hand off: said, unless it has handoffs for the problem list", () => {
    show(doc("support.waldiez", ["participants.checker.response_schema", { type: "object" }]), "checker");
    expect(screen.getByText(/Its reply is structured/u)).toBeTruthy();
    expect(screen.queryByText("Can pass the turn to")).toBeNull();
    show(doc("support.waldiez", ["participants.tech.response_schema", { type: "object" }]), "tech");
    expect(screen.getByText("Can pass the turn to")).toBeTruthy();
});

test("tools and handoffs that are not lists or objects show as none", () => {
    show(
        doc("support.waldiez", ["participants.billing.tools", "kb"], ["participants.billing.handoffs", "x"]),
        "billing",
    );
    expect(screen.getAllByText("None yet.")).toHaveLength(2);
    expect(finish().checked).toBe(false);
});
