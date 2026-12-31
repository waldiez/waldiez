/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { defined, example, put as edit, type Json } from "../../../testing/flows";
import { parseFlow, type Flow, type JsonObject, type JsonValue } from "../flow";
import type { Changed } from "./changes";
import { getIn, setIn, type Path } from "./doc";
import { Editor } from "./Editor";
import type { Selection } from "./selection";
import { TransitionFields } from "./Transition";

interface Shown {
    readonly puts: [Path, JsonValue | undefined][];
    readonly changes: Changed[];
    readonly selects: Selection[];
}

function doc(name: string, ...edits: [string, Json][]): JsonObject {
    const flow = example(name);
    for (const [path, value] of edits) {
        edit(flow, path, value);
    }
    return flow as JsonObject;
}

function parsed(flow: JsonObject): Flow {
    const result = parseFlow(flow);
    if (!result.ok) {
        throw new Error(JSON.stringify(result.problems));
    }
    return result.flow;
}

function show(flow: JsonObject, conversation: string, index = 0, valid?: Flow): Shown {
    const shown: Shown = { puts: [], changes: [], selects: [] };
    render(
        <TransitionFields
            doc={flow}
            flow={valid}
            conversation={conversation}
            index={index}
            put={(path, value) => {
                shown.puts.push([path, value]);
            }}
            settle={() => undefined}
            settleWith={() => undefined}
            select={selection => {
                shown.selects.push(selection);
            }}
            change={made => {
                shown.changes.push(made(flow));
            }}
        />,
    );
    return shown;
}

const group = (inside: HTMLElement, name: string): HTMLElement => within(inside).getByRole("group", { name });
const kind = (inside: HTMLElement): HTMLSelectElement =>
    defined(within(inside).getAllByLabelText<HTMLSelectElement>("Kind")[0]);
const body = (): HTMLElement => document.body;

const T = ["conversations", "review", "routing", "transitions", 0];

test("a transition's id and priority, and the conversation it is in", async () => {
    const { puts, selects } = show(doc("review.waldiez"), "review");
    expect(screen.getByRole("region", { name: "Transition approved" })).toBeDefined();
    expect(screen.getByLabelText<HTMLInputElement>("Priority").value).toBe("10");
    await userEvent.type(screen.getByLabelText("Id"), "!");
    fireEvent.change(screen.getByLabelText("Priority"), { target: { value: "" } });
    await userEvent.click(screen.getByRole("button", { name: "review" }));
    expect(puts).toEqual([
        [[...T, "id"], "approved!"],
        [[...T, "priority"], undefined],
    ]);
    expect(selects).toEqual([{ kind: "conversation", id: "review" }]);
});

test("deleting it goes back to its conversation", async () => {
    const { changes } = show(doc("review.waldiez"), "review");
    await userEvent.click(screen.getByRole("button", { name: "Delete transition" }));
    expect(changes[0]?.selection).toEqual({ kind: "conversation", id: "review" });
    expect(getIn(changes[0]?.doc ?? {}, ["conversations", "review", "routing", "transitions"])).toEqual([]);
});

test("its set is edited as an object; emptied, nothing is set", () => {
    const { puts } = show(
        doc("review.waldiez", ["conversations.review.routing.transitions.0.set", { mood: "done" }]),
        "review",
    );
    const box = screen.getByLabelText<HTMLTextAreaElement>("Sets");
    expect(JSON.parse(box.value)).toEqual({ mood: "done" });
    fireEvent.change(box, { target: { value: '{"mood": "{last.text}"}' } });
    expect(puts.at(-1)).toEqual([[...T, "set"], { mood: "{last.text}" }]);
    fireEvent.change(box, { target: { value: "" } });
    expect(puts.at(-1)).toEqual([[...T, "set"], undefined]);
});

test("one with no id or priority, or nothing in it, still shows its fields", () => {
    show(
        doc("review.waldiez", ["conversations.review.routing.transitions", [{ when: 1, then: 2 }]]),
        "review",
    );
    expect(screen.getByRole("region", { name: "Transition" })).toBeDefined();
    expect(screen.getByLabelText<HTMLInputElement>("Id").value).toBe("");
    expect(screen.getByLabelText<HTMLInputElement>("Priority").value).toBe("");
    expect(kind(group(body(), "When")).value).toBe("always");
    expect(kind(group(body(), "Then")).value).toBe("");
});

// ── conditions ────────────────────────────────────────────────────────────────

const DESK_WHEN = ["conversations", "desk", "routing", "transitions", 0, "when"];

function when(condition: Json): Shown & { box: HTMLElement } {
    const shown = show(
        doc("support.waldiez", ["conversations.desk.routing.transitions.0.when", condition]),
        "desk",
    );
    return { ...shown, box: group(body(), "When") };
}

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

test("who took the turn", async () => {
    const { puts, box } = when({ kind: "from", participant: "triage" });
    await userEvent.selectOptions(within(box).getByLabelText("Participant"), "tech");
    expect(puts).toEqual([[[...DESK_WHEN, "participant"], "tech"]]);
});

test("a tool condition, its tool among the flow's", async () => {
    const { puts, box } = when({ kind: "tool_called", tool: 4 });
    await userEvent.selectOptions(within(box).getByLabelText("Tool"), "kb");
    expect(puts).toEqual([[[...DESK_WHEN, "tool"], "kb"]]);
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

test("a context value stays as it is typed until its field is left", async () => {
    const at = [...DESK_WHEN];
    const flow = doc("support.waldiez");
    render(<Editor doc={setIn(flow, at, { kind: "context_equals", key: "outage", value: true })} />);
    fireEvent.click(screen.getByRole("group", { name: /^Conversation desk/iu }));
    fireEvent.click(defined(screen.getAllByRole("button", { name: /^Transition /u })[0]));
    const box = screen.getByRole("group", { name: "When" });
    const value = within(box).getByLabelText<HTMLInputElement>("Value");
    for (const [typed, left] of [
        ["1.05", "1.05"],
        ["1.0", "1"],
        ['"5"', '"5"'],
        ["9007199254740993", "9007199254740993"],
    ] as const) {
        await userEvent.clear(value);
        await userEvent.type(value, typed);
        expect(value.value).toBe(typed);
        fireEvent.blur(value);
        expect(value.value).toBe(left);
    }
});

test("a context condition without a key or a value shows them empty", () => {
    const { box } = when({ kind: "context_equals" });
    expect(within(box).getByLabelText<HTMLInputElement>("Key").value).toBe("");
    expect(within(box).getByLabelText<HTMLInputElement>("Value").value).toBe("");
});

test("all and any hold conditions, added and removed", async () => {
    const { puts, box } = when({
        kind: "any",
        of: [{ kind: "always" }, { kind: "from", participant: "tech" }],
    });
    expect(kind(group(box, "Condition 2")).value).toBe("from");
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

test("the one condition of a list is kept", () => {
    const { box } = when({ kind: "all", of: [{ kind: "always" }] });
    expect(within(box).queryByRole("button", { name: /Remove condition/ })).toBeNull();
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

const THEN = [...T, "then"];

function then(target: Json, valid = false): Shown & { box: HTMLElement } {
    const flow = doc("review.waldiez", ["conversations.review.routing.transitions.0.then", target]);
    const shown = show(flow, "review", 0, valid ? parsed(flow) : undefined);
    return { ...shown, box: group(body(), "Then") };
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

test("another conversation runs: which, with what, kept where, and who speaks afterwards", async () => {
    const { puts, box } = then({
        kind: "conversation",
        conversation: "elsewhere",
        return_to: { kind: "stay" },
    });
    await userEvent.type(within(box).getByLabelText("Result kept as"), "k");
    expect(puts).toEqual([[[...THEN, "writes"], "k"]]);
    const afterwards = group(box, "Afterwards");
    expect(kind(afterwards).value).toBe("stay");
    await userEvent.selectOptions(kind(afterwards), "");
    expect(puts.at(-1)).toEqual([[...THEN, "return_to"], undefined]);
    await userEvent.selectOptions(kind(afterwards), "round_robin");
    expect(puts.at(-1)).toEqual([[...THEN, "return_to"], { kind: "round_robin" }]);
    expect(within(afterwards).getByRole("option", { name: "whoever called it speaks again" })).toBeDefined();
});

test("a call runs one of the other conversations, its message offered what is in reach after a turn", async () => {
    const flow = doc("support.waldiez");
    const { puts } = show(flow, "desk", 0, parsed(flow));
    const box = group(body(), "Then");
    expect(within(box).getByRole("button", { name: "{last.text}" })).toBeDefined();
    await userEvent.selectOptions(within(box).getByLabelText("Conversation"), "status-check");
    expect(puts).toEqual([
        [["conversations", "desk", "routing", "transitions", 0, "then", "conversation"], "status-check"],
    ]);
});

test("a choice's question is offered the same", () => {
    const { box } = then({ kind: "choose", among: ["writer"], by: { random: true } }, true);
    expect(within(box).getByRole("button", { name: "{last.text}" })).toBeDefined();
});

test("a transition's id edited: the place of the choice it hands to follows, in the same step", async () => {
    const user = userEvent.setup();
    const at = { x: 40, y: 50 };
    const told: JsonObject[] = [];
    const flow = doc("review.waldiez");
    const nodes = ["ui", "conversations", "review", "nodes"];
    const placedFlow = setIn(flow, nodes, {
        "@choose:transition:approved": at,
        "@choose:transition:approved:return": at,
    });
    render(
        <Editor
            doc={placedFlow}
            onChange={now => {
                told.push(now);
            }}
        />,
    );
    fireEvent.click(
        within(screen.getByRole("navigation")).getByRole("button", { name: /^Draft review|^review/i }),
    );
    await user.click(screen.getByRole("button", { name: "Transition approved" }));
    await user.type(screen.getByLabelText("Id"), "-now");
    await user.tab();
    expect(getIn(defined(told.at(-1)), nodes)).toEqual({
        "@choose:transition:approved-now": at,
        "@choose:transition:approved-now:return": at,
    });
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(told.at(-1)).toEqual(placedFlow);
});

test("a choice among someone gone shows who, to be taken out", async () => {
    const { puts, box } = then({ kind: "choose", among: ["writer", "ghost"], by: { model: "default" } });
    const gone = within(box).getByLabelText<HTMLInputElement>("ghost (not defined)");
    expect(gone.checked).toBe(true);
    await userEvent.click(gone);
    expect(puts).toEqual([[[...THEN, "among"], ["writer"]]]);
});

test("an id typed back as it was, or made one that has a place already, moves no place", async () => {
    const user = userEvent.setup();
    const nodes = ["ui", "conversations", "review", "nodes"];
    const places = {
        "@choose:transition:approved": { x: 1, y: 2 },
        "@choose:transition:approvedd": { x: 3, y: 4 },
    };
    const told: JsonObject[] = [];
    render(
        <Editor
            doc={setIn(doc("review.waldiez"), nodes, places)}
            onChange={now => {
                told.push(now);
            }}
        />,
    );
    fireEvent.click(
        within(screen.getByRole("navigation")).getByRole("button", { name: /^Draft review|^review/i }),
    );
    await user.click(screen.getByRole("button", { name: "Transition approved" }));
    await user.type(screen.getByLabelText("Id"), "d{Backspace}");
    await user.tab();
    await user.type(screen.getByLabelText("Id"), "d");
    await user.tab();
    expect(getIn(defined(told.at(-1)), nodes)).toEqual(places);
});
