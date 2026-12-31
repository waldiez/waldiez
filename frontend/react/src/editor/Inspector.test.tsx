/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import { parseFlow, type Flow, type JsonObject, type JsonValue } from "../flow";
import type { Changed } from "./changes";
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
    /** What each change made of the document shown. */
    readonly changes: Changed[];
}

function show(flow: JsonObject, selection: Selection): Shown {
    const shown: Shown = { puts: [], picks: [], changes: [] };
    render(
        <Inspector
            settleWith={() => undefined}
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
            change={made => {
                shown.changes.push(made(flow));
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
    const engine = field("Engine") as unknown as HTMLSelectElement;
    expect(engine.value).toBe("");
    expect([...engine.options].map(o => o.text)).toEqual(["wactorz (native)", "AG2", "LangGraph"]);
    await userEvent.selectOptions(engine, "ag2");
    await userEvent.selectOptions(engine, "");
    expect(shown.puts).toEqual([
        [["agent", "max_run_turns"], undefined],
        [["description"], "A writer improves a draft and a critic reviews it, until the critic approves.x"],
        [["engine"], "ag2"],
        [["engine"], undefined],
    ]);
});

test("an optional field left empty is removed; a required one keeps the empty text", async () => {
    const shown = show(doc("review.waldiez", ["participants.writer.writes", "d"]), {
        kind: "participant",
        id: "writer",
    });
    await userEvent.clear(field("Keeps its answer as"));
    await userEvent.clear(field("Name"));
    expect(shown.puts).toEqual([
        [["participants", "writer", "writes"], undefined],
        [["participants", "writer", "name"], ""],
    ]);
});

test("an llm's model: the default is one choice, kept unset; a model not defined is shown as such", async () => {
    const shown = show(
        doc(
            "review.waldiez",
            ["participants.writer.model", "gone"],
            ["models.big", { provider: "anthropic", model: "claude-opus-5-5" }],
            ["models.odd", { provider: "openai" }],
            ["models.anon", { model: "m" }],
        ),
        { kind: "participant", id: "writer" },
    );
    const model = field("Model") as unknown as HTMLSelectElement;
    expect([...model.options].map(o => o.text)).toEqual([
        "default · system (what wactorz runs on)",
        "gone (not defined)",
        "big · anthropic claude-opus-5-5",
        "odd",
        "anon · ? m",
    ]);
    await userEvent.selectOptions(model, "big");
    await userEvent.selectOptions(model, "");
    expect(shown.puts).toEqual([
        [["participants", "writer", "model"], "big"],
        [["participants", "writer", "model"], undefined],
    ]);
});

test("an llm's reply schema: an object, shown as JSON, or none", async () => {
    const schema = { type: "object", properties: { answer: { type: "string" } } };
    const shown = show(doc("review.waldiez", ["participants.writer.response_schema", schema]), {
        kind: "participant",
        id: "writer",
    });
    const box = screen.getByLabelText<HTMLTextAreaElement>("Reply schema");
    expect(JSON.parse(box.value)).toEqual(schema);
    await userEvent.clear(box);
    expect(shown.puts.at(-1)).toEqual([["participants", "writer", "response_schema"], undefined]);
});

test("a model named default shows as the default choice", () => {
    show(doc("review.waldiez", ["participants.writer.model", "default"]), {
        kind: "participant",
        id: "writer",
    });
    expect((field("Model") as unknown as HTMLSelectElement).value).toBe("");
});

test("a default model that is not the system's is said as what it is", () => {
    show(doc("review.waldiez", ["models.default", { provider: "ollama", model: "llama" }]), {
        kind: "participant",
        id: "writer",
    });
    expect(screen.getByRole("option", { name: "default · ollama llama" })).toBeDefined();
});

test("without a default model, an llm falls back to the system's", () => {
    show(doc("review.waldiez", ["models", 3], ["participants.writer.model", null]), {
        kind: "participant",
        id: "writer",
    });
    expect((field("Model") as unknown as HTMLSelectElement).value).toBe("");
    expect(screen.getByRole("option", { name: "system (what wactorz runs on)" })).toBeDefined();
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

test("a person's options, added and taken out; none left is none at all", async () => {
    const at = ["participants", "supervisor", "options"];
    const shown = show(doc("support.waldiez"), { kind: "participant", id: "supervisor" });
    expect(screen.getByText("approve")).toBeDefined();
    await userEvent.type(field("Options"), "escalate{Enter}");
    expect(shown.puts.at(-1)).toEqual([at, ["approve", "reject", "escalate"]]);
    fireEvent.click(screen.getByRole("button", { name: "Take approve out" }));
    expect(shown.puts.at(-1)).toEqual([at, ["reject"]]);
    cleanup();
    const one = show(doc("support.waldiez", ["participants.supervisor.options", ["only"]]), {
        kind: "participant",
        id: "supervisor",
    });
    fireEvent.click(screen.getByRole("button", { name: "Take only out" }));
    expect(one.puts.at(-1)).toEqual([at, undefined]);
});

test("a function participant shows the tool it calls; an agent participant, the actor it asks", () => {
    const flow = doc(
        "support.waldiez",
        ["tools.kb", { kind: "registered", name: "kb" }],
        ["participants.lookup", { kind: "function", name: "lookup", tool: "kb" }],
    );
    show(flow, { kind: "participant", id: "lookup" });
    expect(screen.getByLabelText<HTMLSelectElement>("Calls").value).toBe("kb");
    cleanup();
    show(doc("incident.waldiez"), { kind: "participant", id: "monitor" });
    expect(screen.getByLabelText<HTMLInputElement>(/Asks the actor/u).value).toBe("uptime");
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
    expect(field("Name").getAttribute("placeholder")).toBe("review");
    expect(field("Time limit (s)").getAttribute("placeholder")).toBe("none");
    expect(field("Out of turns").value).toBe("success");
    await userEvent.selectOptions(field("Out of turns"), "failure");
    await userEvent.selectOptions(field("Out of turns"), "success");
    expect(shown.puts).toEqual([
        [["conversations", "review", "max_turns_outcome"], "failure"],
        [["conversations", "review", "max_turns_outcome"], undefined],
    ]);
    await userEvent.click(screen.getByRole("button", { name: "critic" }));
    await userEvent.click(screen.getByRole("button", { name: "Transition approved" }));
    expect(shown.picks).toEqual([
        { kind: "participant", id: "critic", conversation: "review" },
        { kind: "transition", conversation: "review", index: 0 },
    ]);
});

test("a transition is shown on its own", () => {
    show(doc("review.waldiez"), { kind: "transition", conversation: "review", index: 0 });
    expect(screen.getByRole("heading").textContent).toBe("Transition approved");
});

test("a transition gone is said to be", () => {
    show(doc("review.waldiez"), { kind: "transition", conversation: "review", index: 4 });
    expect(screen.getByText(/There is no transition/).textContent).toBe(
        "There is no transition review #5 in the flow now.",
    );
});

test("a conversation whose participants are not a list names none", () => {
    show(doc("review.waldiez", ["conversations.review.participants", "x"]), {
        kind: "conversation",
        id: "review",
    });
    expect(screen.getByText("None yet.")).toBeDefined();
});

test("a value that is not what the field holds shows empty", () => {
    show(doc("review.waldiez", ["name", 5], ["agent.max_run_turns", "x"]), { kind: "flow" });
    expect(field("Name").value).toBe("");
    expect(field("Most turns in a run").value).toBe("");
});

test.each([
    [{ kind: "participant", id: "nobody" }, "There is no participant nobody in the flow now."],
    [{ kind: "conversation", id: "nowhere" }, "There is no conversation nowhere in the flow now."],
    [{ kind: "tool", id: "nothing" }, "There is no tool nothing in the flow now."],
    [{ kind: "model", id: "none" }, "There is no model none in the flow now."],
] as const)("%j, gone, is said to be", (selection, words) => {
    show(doc("review.waldiez"), selection);
    expect(within(screen.getByRole("complementary")).getByText(/There is no/).textContent).toBe(words);
});

test("a participant without a kind, in a flow without conversations, still shows what it has", () => {
    show(doc("review.waldiez", ["participants.writer.kind", 3], ["models", 3]), {
        kind: "participant",
        id: "writer",
    });
    expect(screen.getByRole("heading").textContent).toBe("writerparticipant");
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
            settleWith={() => undefined}
            doc={doc("review.waldiez")}
            flow={undefined}
            selection={{ kind: "participant", id: "writer" }}
            put={() => undefined}
            settle={() => undefined}
            select={() => undefined}
            change={() => undefined}
        />,
    );
    expect(screen.queryByRole("group", { name: "Can use" })).toBeNull();
});

test("a participant is put in a conversation, taken out of one, or deleted", async () => {
    const flow = doc("support.waldiez");
    const shown = show(flow, { kind: "participant", id: "checker" });
    await userEvent.selectOptions(field("Add to conversation"), "desk");
    await userEvent.click(screen.getByRole("button", { name: "Take Status check out" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete participant" }));
    const [joined, left, deleted] = shown.changes;
    expect((joined?.doc["conversations"] as JsonObject)["desk"]).toMatchObject({
        participants: ["triage", "billing", "tech", "supervisor", "checker"],
    });
    expect(joined?.selection).toEqual({ kind: "participant", id: "checker" });
    expect((left?.doc["conversations"] as JsonObject)["status-check"]).toMatchObject({
        participants: ["status"],
    });
    expect(deleted?.selection).toEqual({ kind: "flow" });
});

test("a conversation takes participants in and out, or is deleted", async () => {
    const shown = show(doc("support.waldiez"), { kind: "conversation", id: "status-check" });
    await userEvent.selectOptions(field("Add a participant"), "triage");
    await userEvent.click(screen.getByRole("button", { name: "Take checker out" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete conversation" }));
    const [joined, left, deleted] = shown.changes;
    expect((joined?.doc["conversations"] as JsonObject)["status-check"]).toMatchObject({
        participants: ["checker", "status", "triage"],
    });
    expect((left?.doc["conversations"] as JsonObject)["status-check"]).toMatchObject({
        participants: ["status"],
    });
    expect((deleted?.doc["conversations"] as JsonObject)["status-check"]).toBeUndefined();
});

test("with everyone in it already, there is nothing to add", () => {
    show(doc("review.waldiez"), { kind: "conversation", id: "review" });
    expect(screen.queryByLabelText("Add a participant")).toBeNull();
});

test("a participant is duplicated into the frame it was picked in, or into none", async () => {
    const picked = show(doc("review.waldiez"), { kind: "participant", id: "writer", conversation: "review" });
    await userEvent.click(screen.getByRole("button", { name: "Duplicate into review" }));
    expect(picked.changes[0]?.selection).toEqual({
        kind: "participant",
        id: "writer-2",
        conversation: "review",
    });
});

test("picked from the library, a duplicate joins no conversation", async () => {
    const shown = show(doc("review.waldiez"), { kind: "participant", id: "writer" });
    await userEvent.click(screen.getByRole("button", { name: "Duplicate" }));
    expect(shown.changes[0]?.selection).toEqual({ kind: "participant", id: "writer-2" });
});

test("a participant's id is renamed under Advanced, and it stays picked in its frame", async () => {
    const shown = show(doc("review.waldiez"), { kind: "participant", id: "critic", conversation: "review" });
    await userEvent.click(screen.getByText("Advanced"));
    const id = field("Id");
    await userEvent.clear(id);
    await userEvent.type(id, "editor{Enter}");
    const [renamed] = shown.changes;
    expect(renamed?.selection).toEqual({ kind: "participant", id: "editor", conversation: "review" });
    expect(renamed?.doc["conversations"]).toMatchObject({ review: { participants: ["writer", "editor"] } });
});

test("a conversation's id is renamed under Advanced, the agent's entry with it", async () => {
    const shown = show(doc("review.waldiez"), { kind: "conversation", id: "review" });
    await userEvent.click(screen.getByText("Advanced"));
    const id = field("Id");
    await userEvent.clear(id);
    await userEvent.type(id, "drafting{Enter}");
    const [renamed] = shown.changes;
    expect(renamed?.selection).toEqual({ kind: "conversation", id: "drafting" });
    expect(renamed?.doc["agent"]).toMatchObject({ entry: "drafting" });
});
