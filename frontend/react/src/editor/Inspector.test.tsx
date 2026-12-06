/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import { parseFlow, type Flow, type JsonObject, type JsonValue } from "../flow";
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

/** The flow ``source`` is, when it is one. */
function drawn(source: JsonObject): Flow | undefined {
    const parsed = parseFlow(source);
    return parsed.ok ? parsed.flow : undefined;
}

interface Shown {
    readonly puts: [Path, JsonValue | undefined][];
    readonly picks: Selection[];
}

function show(flow: JsonObject, selection: Selection): Shown {
    const shown: Shown = { puts: [], picks: [] };
    render(
        <Inspector
            doc={flow}
            flow={drawn(flow)}
            selection={selection}
            put={(path, value) => {
                shown.puts.push([path, value]);
            }}
            settle={() => undefined}
            select={next => {
                shown.picks.push(next);
            }}
        />,
    );
    return shown;
}

const field = (label: string): HTMLInputElement => screen.getByLabelText(label);

test("the flow's fields, and its agent's", async () => {
    const shown = show(doc("review.waldiez", ["agent.max_run_turns", 20]), { kind: "flow" });
    expect(field("Name").value).toBe("Draft review");
    expect(field("Most turns in a run").value).toBe("20");
    await userEvent.clear(field("Most turns in a run"));
    await userEvent.type(field("Description"), "x");
    expect(shown.puts).toEqual([
        [["agent", "max_run_turns"], undefined],
        [["description"], "A writer improves a draft and a critic reviews it, until the critic approves.x"],
    ]);
});

test("an optional field left empty is removed; a required one keeps the empty text", async () => {
    const shown = show(doc("review.waldiez", ["participants.writer.writes", "d"]), {
        kind: "participant",
        id: "writer",
    });
    await userEvent.clear(field("Writes"));
    await userEvent.clear(field("Name"));
    expect(shown.puts).toEqual([
        [["participants", "writer", "writes"], undefined],
        [["participants", "writer", "name"], ""],
    ]);
});

test("an llm's model is chosen from the flow's, or left to the default", async () => {
    const shown = show(doc("review.waldiez", ["participants.writer.model", "gone"]), {
        kind: "participant",
        id: "writer",
    });
    const model = field("Model") as unknown as HTMLSelectElement;
    expect([...model.options].map(o => o.text)).toEqual([
        "none: the flow's default model",
        "gone (not defined)",
        "default",
    ]);
    await userEvent.selectOptions(model, "default");
    await userEvent.selectOptions(model, "");
    expect(shown.puts).toEqual([
        [["participants", "writer", "model"], "default"],
        [["participants", "writer", "model"], undefined],
    ]);
});

test("without models, an llm falls back to the system's", () => {
    show(doc("review.waldiez", ["models", 3], ["participants.writer.model", null]), {
        kind: "participant",
        id: "writer",
    });
    expect((field("Model") as unknown as HTMLSelectElement).value).toBe("");
    expect(screen.getByRole("option", { name: "none: the system's model" })).toBeDefined();
});

test("a prompt in parts is left to the file", () => {
    show(doc("review.waldiez", ["participants.writer.prompt", ["a", "b"]]), {
        kind: "participant",
        id: "writer",
    });
    expect(screen.queryByLabelText("Prompt")).toBeNull();
    expect(screen.getByText(/a list of parts/)).toBeDefined();
});

test("a person's question and how long it waits", () => {
    const flow = doc("support.waldiez");
    const human = Object.entries(flow["participants"] as Record<string, JsonObject>).find(
        ([, p]) => p["kind"] === "human",
    );
    if (human === undefined) {
        throw new Error("support.waldiez has a person");
    }
    const shown = show(flow, { kind: "participant", id: human[0] });
    fireEvent.change(field("Waits (seconds)"), { target: { value: "9" } });
    expect(shown.puts.at(-1)).toEqual([["participants", human[0], "timeout_s"], 9]);
    expect(field("Asks")).toBeDefined();
});

test("a participant names the conversations it is in, a conversation its participants", async () => {
    const flow = doc("review.waldiez");
    const shown = show(flow, { kind: "participant", id: "critic" });
    await userEvent.click(screen.getByRole("button", { name: "review" }));
    expect(shown.picks).toEqual([{ kind: "conversation", id: "review" }]);
});

test("a conversation's fields", async () => {
    const shown = show(doc("review.waldiez"), { kind: "conversation", id: "review" });
    expect(field("Most turns").value).toBe("6");
    expect(screen.getByText("Empty: shown as review.")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "critic" }));
    expect(shown.picks).toEqual([{ kind: "participant", id: "critic", conversation: "review" }]);
});

test("a conversation whose participants are not a list names none", () => {
    show(doc("review.waldiez", ["conversations.review.participants", "x"]), {
        kind: "conversation",
        id: "review",
    });
    expect(screen.queryByText("Participants")).toBeNull();
});

test("a value that is not what the field holds shows empty", () => {
    show(doc("review.waldiez", ["name", 5], ["agent.max_run_turns", "x"]), { kind: "flow" });
    expect(field("Name").value).toBe("");
    expect(field("Most turns in a run").value).toBe("");
});

test("a model or tool is shown as the file has it", () => {
    show(doc("review.waldiez"), { kind: "model", id: "default" });
    expect(screen.getByRole("heading").textContent).toBe("Model default");
    expect(screen.getByText(/"provider"/)).toBeDefined();
});

test.each([
    [{ kind: "participant", id: "nobody" }, "There is no participant nobody in the flow now."],
    [{ kind: "conversation", id: "nowhere" }, "There is no conversation nowhere in the flow now."],
    [{ kind: "tool", id: "nothing" }, "There is no tool nothing in the flow now."],
] as const)("%j, gone, is said to be", (selection, words) => {
    show(doc("review.waldiez"), selection);
    expect(within(screen.getByRole("complementary")).getByText(/There is no/).textContent).toBe(words);
});

test("a tool, when there is one", () => {
    show(doc("review.waldiez", ["tools", { t: { kind: "builtin", name: "x" } }]), { kind: "tool", id: "t" });
    expect(screen.getByRole("heading").textContent).toBe("Tool t");
});

test("a participant without a kind, in a flow without conversations, still shows what it has", () => {
    show(doc("review.waldiez", ["participants.writer.kind", 3], ["models", 3]), {
        kind: "participant",
        id: "writer",
    });
    expect(screen.getByRole("heading").textContent).toBe("Participant writer");
    expect(screen.queryByLabelText("Model")).toBeNull();
});

test("a prompt offers the expressions it can use, each put in at the caret", async () => {
    const shown = show(doc("support.waldiez"), { kind: "participant", id: "supervisor" });
    const asks = field("Asks") as unknown as HTMLTextAreaElement;
    asks.setSelectionRange(0, 0);
    const offers = screen.getByRole("group", { name: "Can use" });
    const status = within(offers).getByRole("button", { name: "{context.status}" });
    expect(status.title).toBe("the context's status");
    await userEvent.click(status);
    expect(shown.puts.at(-1)).toEqual([
        ["participants", "supervisor", "prompt"],
        "{context.status}Approve this refund?\n\n{last.text}",
    ]);
});

test("an expression that is empty at first says so", () => {
    show(doc("review.waldiez"), { kind: "participant", id: "writer" });
    const last = screen.getByRole("button", { name: "{last.text}" });
    expect(last.title).toBe(
        "what the last turn said. {last.text}: empty on writer's first turn, which opens conversation 'review'",
    );
});

test("with no flow to read, nothing is offered", () => {
    render(
        <Inspector
            doc={doc("review.waldiez")}
            flow={undefined}
            selection={{ kind: "participant", id: "writer" }}
            put={() => undefined}
            settle={() => undefined}
            select={() => undefined}
        />,
    );
    expect(screen.queryByRole("group", { name: "Can use" })).toBeNull();
});
