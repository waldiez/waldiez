/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put as edit, type Json } from "../../../testing/flows";
import type { JsonObject, JsonValue } from "../flow";
import type { Path } from "./doc";
import { RoutingFields, scopeOf } from "./Routing";

type Puts = [Path, JsonValue | undefined][];

function doc(name: string, ...edits: [string, Json][]): JsonObject {
    const flow = example(name);
    for (const [path, value] of edits) {
        edit(flow, path, value);
    }
    return flow as JsonObject;
}

function show(flow: JsonObject, id: string): Puts {
    const puts: Puts = [];
    render(
        <RoutingFields
            doc={flow}
            id={id}
            put={(path, value) => {
                puts.push([path, value]);
            }}
            settle={() => undefined}
        />,
    );
    return puts;
}

const R = ["conversations", "review", "routing"];
const transition = (id: string): HTMLElement => screen.getByRole("region", { name: `Transition ${id}` });
const group = (inside: HTMLElement, name: string): HTMLElement => within(inside).getByRole("group", { name });
const kind = (inside: HTMLElement): HTMLSelectElement =>
    within(inside).getAllByLabelText("Kind")[0] as HTMLSelectElement;

test("what a conversation's routing can name", () => {
    expect(scopeOf(doc("support.waldiez"), "status-check")).toEqual({
        members: ["checker", "status"],
        tools: ["lookup_order", "issue_refund", "kb"],
        models: ["default", "fast"],
        conversations: ["desk"],
    });
    expect(scopeOf({ conversations: { c: { participants: [1, "a"] } } }, "c")).toEqual({
        members: ["a"],
        tools: [],
        models: [],
        conversations: [],
    });
});

test("who starts, and with what", async () => {
    const puts = show(doc("review.waldiez"), "review");
    await userEvent.selectOptions(screen.getByLabelText("Who speaks first"), "critic");
    await userEvent.type(screen.getByLabelText("To the message"), "!");
    expect(puts[0]).toEqual([["conversations", "review", "start", "speaker"], "critic"]);
    expect(puts[1]?.[0]).toEqual(["conversations", "review", "start", "message"]);
});

test("a start that is not there shows empty", () => {
    show(doc("review.waldiez", ["conversations.review.start", {}]), "review");
    expect(screen.getByLabelText<HTMLSelectElement>("Who speaks first").value).toBe("");
    expect(screen.getByLabelText<HTMLTextAreaElement>("To the message").value).toBe("");
});

test("a transition's id, priority, condition and target; and adding and deleting one", async () => {
    const puts = show(doc("review.waldiez"), "review");
    const approved = transition("approved");
    expect(within(approved).getByLabelText<HTMLInputElement>("Priority").value).toBe("10");
    expect(kind(group(approved, "When")).value).toBe("all");
    await userEvent.click(within(approved).getByRole("button", { name: "Delete transition" }));
    await userEvent.click(screen.getByRole("button", { name: "+ Transition" }));
    expect(puts).toEqual([
        [[...R, "transitions", 0], undefined],
        [
            [...R, "transitions"],
            [
                expect.objectContaining({ id: "approved" }),
                {
                    id: "t-1",
                    when: { kind: "text_contains", text: "DONE" },
                    then: { kind: "terminate", reason: "done" },
                },
            ],
        ],
    ]);
});

test("the first transition of a conversation without routing", async () => {
    const puts = show(doc("review.waldiez", ["conversations.review.routing", {}]), "review");
    await userEvent.click(screen.getByRole("button", { name: "+ Transition" }));
    expect(puts[0]?.[1]).toEqual([expect.objectContaining({ id: "t-1" })]);
    expect(kind(group(document.body, "Otherwise")).value).toBe("");
});

test("a transition's set is shown as it is", () => {
    show(
        doc("review.waldiez", ["conversations.review.routing.transitions.0.set", { mood: "done" }]),
        "review",
    );
    expect(screen.getByText('{"mood":"done"}')).toBeDefined();
});

test("a transition with no id or priority still shows its fields", () => {
    show(
        doc("review.waldiez", ["conversations.review.routing.transitions", [{ when: 1, then: 2 }]]),
        "review",
    );
    const card = screen.getByRole("region", { name: "Transition" });
    expect(within(card).getByLabelText<HTMLInputElement>("Transition id").value).toBe("");
    expect(within(card).getByLabelText<HTMLInputElement>("Priority").value).toBe("");
    expect(kind(group(card, "When")).value).toBe("always");
    expect(kind(group(card, "Then")).value).toBe("");
});

// ── conditions ────────────────────────────────────────────────────────────────

function when(condition: Json): { puts: Puts; box: HTMLElement } {
    const puts = show(
        doc("support.waldiez", ["conversations.desk.routing.transitions.0.when", condition]),
        "desk",
    );
    return { puts, box: group(transition("outage-check"), "When") };
}

const DESK_WHEN = ["conversations", "desk", "routing", "transitions", 0, "when"];

test("a condition's kind replaces it with one of that kind", async () => {
    const { puts, box } = when({ kind: "text_contains", text: "outage" });
    await userEvent.selectOptions(kind(box), "not");
    expect(puts).toEqual([
        [DESK_WHEN, { kind: "not", condition: { kind: "text_contains", text: "outage" } }],
    ]);
});

test("a text condition: its text and whether case counts", async () => {
    const { puts, box } = when({ kind: "text_equals", text: "bye", case_sensitive: true });
    await userEvent.click(within(box).getByLabelText("Match case"));
    await userEvent.type(within(box).getByLabelText("Text"), "!");
    expect(puts).toEqual([
        [[...DESK_WHEN, "case_sensitive"], undefined],
        [[...DESK_WHEN, "text"], "bye!"],
    ]);
});

test("case is made to count", async () => {
    const { puts, box } = when({ kind: "text_contains", text: "bye" });
    await userEvent.click(within(box).getByLabelText("Match case"));
    expect(puts).toEqual([[[...DESK_WHEN, "case_sensitive"], true]]);
});

test("a text condition without a text shows it empty", () => {
    const { box } = when({ kind: "text_contains" });
    expect(within(box).getByLabelText<HTMLInputElement>("Text").value).toBe("");
});

test("who took the turn, or which tool it called", async () => {
    const from = when({ kind: "from", participant: "triage" });
    await userEvent.selectOptions(within(from.box).getByLabelText("Participant"), "tech");
    expect(from.puts).toEqual([[[...DESK_WHEN, "participant"], "tech"]]);
});

test("a tool condition, its tool among the flow's", async () => {
    const tool = when({ kind: "tool_called", tool: 4 });
    await userEvent.selectOptions(within(tool.box).getByLabelText("Tool"), "kb");
    expect(tool.puts).toEqual([[[...DESK_WHEN, "tool"], "kb"]]);
});

test("a context value is typed as JSON, or as text", () => {
    const { puts, box } = when({ kind: "context_equals", key: "outage", value: true });
    expect(within(box).getByLabelText<HTMLInputElement>("Value").value).toBe("true");
    fireEvent.change(within(box).getByLabelText("Value"), { target: { value: "42" } });
    fireEvent.change(within(box).getByLabelText("Value"), { target: { value: "down" } });
    fireEvent.change(within(box).getByLabelText("Key"), { target: { value: "status" } });
    expect(puts).toEqual([
        [[...DESK_WHEN, "value"], 42],
        [[...DESK_WHEN, "value"], "down"],
        [[...DESK_WHEN, "key"], "status"],
    ]);
});

test("a context condition without a key shows it empty", () => {
    const { box } = when({ kind: "context_equals", value: 1 });
    expect(within(box).getByLabelText<HTMLInputElement>("Key").value).toBe("");
});

test("all and any hold conditions, added and removed; the last is kept", async () => {
    const { puts, box } = when({
        kind: "any",
        of: [{ kind: "always" }, { kind: "from", participant: "tech" }],
    });
    await userEvent.click(within(box).getByRole("button", { name: "Remove condition 1" }));
    await userEvent.click(within(box).getByRole("button", { name: "+ condition" }));
    expect(puts).toEqual([
        [[...DESK_WHEN, "of", 0], undefined],
        [
            [...DESK_WHEN, "of"],
            [
                { kind: "always" },
                { kind: "from", participant: "tech" },
                { kind: "text_contains", text: "DONE" },
            ],
        ],
    ]);
});

test("one condition in a list cannot be removed; a list that is not one holds none", () => {
    const one = when({ kind: "all", of: [{ kind: "always" }] });
    expect(within(one.box).queryByRole("button", { name: /Remove condition/ })).toBeNull();
});

test("a broken list holds nothing to show", () => {
    const { box } = when({ kind: "all", of: 3 });
    expect(within(box).queryByRole("group")).toBeNull();
});

test("not holds one condition", async () => {
    const { puts, box } = when({ kind: "not", condition: { kind: "always" } });
    await userEvent.selectOptions(kind(group(box, "Not this")), "from");
    expect(puts).toEqual([[[...DESK_WHEN, "condition"], { kind: "from", participant: "triage" }]]);
});

// ── targets ───────────────────────────────────────────────────────────────────

const THEN = [...R, "transitions", 0, "then"];

function then(target: Json): { puts: Puts; box: HTMLElement } {
    const puts = show(
        doc("review.waldiez", ["conversations.review.routing.transitions.0.then", target]),
        "review",
    );
    return { puts, box: group(transition("approved"), "Then") };
}

test("a target's kind replaces it with one of that kind", async () => {
    const { puts, box } = then({ kind: "terminate" });
    await userEvent.selectOptions(kind(box), "stay");
    expect(puts).toEqual([[THEN, { kind: "stay" }]]);
});

test("a participant speaks next", async () => {
    const { puts, box } = then({ kind: "participant", participant: "writer" });
    await userEvent.selectOptions(within(box).getByLabelText("Participant"), "critic");
    expect(puts).toEqual([[[...THEN, "participant"], "critic"]]);
});

test("the end: its reason and its outcome", async () => {
    const { puts, box } = then({ kind: "terminate", reason: "approved", outcome: "failure" });
    await userEvent.selectOptions(within(box).getByLabelText("Outcome"), "success");
    await userEvent.selectOptions(within(box).getByLabelText("Outcome"), "failure");
    expect(puts).toEqual([
        [[...THEN, "outcome"], undefined],
        [[...THEN, "outcome"], "failure"],
    ]);
});

test("a choice: among whom, by whom, and what it is asked", async () => {
    const { puts, box } = then({ kind: "choose", among: ["writer"], by: { model: "default" } });
    expect(within(box).getByLabelText<HTMLSelectElement>("Chosen by").value).toBe("model:default");
    await userEvent.click(within(box).getByLabelText("critic"));
    await userEvent.click(within(box).getByLabelText("writer"));
    await userEvent.selectOptions(within(box).getByLabelText("Chosen by"), "participant:critic");
    await userEvent.selectOptions(within(box).getByLabelText("Chosen by"), "random");
    expect(puts).toEqual([
        [
            [...THEN, "among"],
            ["writer", "critic"],
        ],
        [[...THEN, "among"], []],
        [[...THEN, "by"], { participant: "critic" }],
        [[...THEN, "by"], { random: true }],
    ]);
});

test.each([
    [{ participant: "critic" }, "participant:critic"],
    [{ random: true }, "random"],
    [{}, ""],
    [3, ""],
])("chosen by %j shows as %j", (by, shown) => {
    const { box } = then({ kind: "choose", among: 5, by });
    expect(within(box).getByLabelText<HTMLSelectElement>("Chosen by").value).toBe(shown);
});

test("another conversation runs: which, with what, kept where; where it returns is shown", async () => {
    const { puts, box } = then({
        kind: "conversation",
        conversation: "elsewhere",
        return_to: { kind: "stay" },
    });
    expect(within(box).getByText('{"kind":"stay"}')).toBeDefined();
    await userEvent.type(within(box).getByLabelText("Writes"), "k");
    expect(puts).toEqual([[[...THEN, "writes"], "k"]]);
});

test("the fallback can be left unset", async () => {
    const puts = show(
        doc("review.waldiez", ["conversations.review.routing.default", { kind: "stay" }]),
        "review",
    );
    await userEvent.selectOptions(kind(group(document.body, "Otherwise")), "");
    expect(puts).toEqual([[[...R, "default"], undefined]]);
});

test("a call runs one of the other conversations", async () => {
    const puts = show(
        doc("support.waldiez", [
            "conversations.desk.routing.default",
            { kind: "conversation", conversation: "x" },
        ]),
        "desk",
    );
    const box = group(document.body, "Otherwise");
    await userEvent.selectOptions(within(box).getByLabelText("Conversation"), "status-check");
    expect(puts).toEqual([[["conversations", "desk", "routing", "default", "conversation"], "status-check"]]);
});
