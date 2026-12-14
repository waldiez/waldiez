/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { defined, example, put } from "../../../testing/flows";
import { parseFlow, refusals, type JsonObject } from "../flow";
import type { Changed } from "./changes";
import { getIn, setIn } from "./doc";
import { Library } from "./Library";
import type { Selection } from "./selection";

interface Shown {
    readonly picks: Selection[];
    readonly changes: Changed[];
}

function show(doc: JsonObject, selection: Selection): Shown {
    const shown: Shown = { picks: [], changes: [] };
    render(
        <Library
            doc={doc}
            selection={selection}
            select={next => {
                shown.picks.push(next);
            }}
            change={made => {
                shown.changes.push(made(doc));
            }}
        />,
    );
    return shown;
}

const library = (): HTMLElement => screen.getByRole("navigation", { name: "Library" });
const support = (): JsonObject => example("support.waldiez") as JsonObject;

test("participants and conversations are listed by name, their ids in the tooltip; models by id", () => {
    show(support(), { kind: "flow" });
    const triage = within(library()).getByRole("button", { name: "triage" });
    expect(triage.getAttribute("title")).toBeNull();
    const status = within(library()).getByRole("button", { name: "service status" });
    expect(status.textContent).toBe("service status");
    expect(status.getAttribute("title")).toBe("id: status");
    expect(within(library()).getByRole("button", { name: "Desk" }).getAttribute("title")).toBe("id: desk");
    expect(within(library()).getByRole("button", { name: "fast" })).toBeDefined();
});

test("each model and tool is marked by whether the flow runner takes it; none while the flow does not load", () => {
    const doc = support();
    const parsed = parseFlow(doc);
    const refused = parsed.ok ? refusals(parsed.flow) : [];
    render(
        <Library
            doc={doc}
            selection={{ kind: "flow" }}
            select={vi.fn()}
            change={vi.fn()}
            refused={refused}
        />,
    );
    const fast = within(library()).getByRole("button", { name: "fast" });
    expect(fast.getAttribute("aria-describedby")).not.toBeNull();
    expect(within(library()).getByRole("button", { name: "default", description: "flow runner ✓" })).toBe(
        within(library()).getByRole("button", { name: "default" }),
    );
    expect(within(library()).getByRole("button", { name: "fast", description: "export only" })).toBe(fast);
    const module = within(library()).getByRole("button", {
        name: "lookup_order",
        description: "export only",
    });
    const mark = defined(
        document.getElementById(defined(module.getAttribute("aria-describedby"))),
        "its mark",
    );
    expect(mark.title).toBe("A module tool is code: export only, refused by the flow runner.");
    // Neither a conversation nor a participant is marked.
    expect(
        within(library()).getByRole("button", { name: "triage" }).getAttribute("aria-describedby"),
    ).toBeNull();
    cleanup();
    show(support(), { kind: "flow" });
    expect(within(library()).queryByText("export only")).toBeNull();
    expect(within(library()).queryByText("flow runner ✓")).toBeNull();
});

test("one named as another's id is told apart by its own; one with no name is shown as its id", () => {
    const flow = example("support.waldiez");
    put(flow, "participants.billing.name", "triage");
    put(flow, "participants.tech.name", "");
    show(flow as JsonObject, { kind: "flow" });
    expect(within(library()).getByRole("button", { name: "triage (billing)" })).toBeDefined();
    expect(within(library()).getByRole("button", { name: "triage" })).toBeDefined();
    expect(within(library()).getByRole("button", { name: "tech" }).getAttribute("title")).toBeNull();
});

test("a registered tool's name is beside its id", () => {
    const flow = example("support.waldiez");
    put(flow, "tools.kb", { kind: "registered", name: "kb_search" });
    show(flow as JsonObject, { kind: "flow" });
    expect(within(library()).getByRole("button", { name: "kb_search kb" })).toBeDefined();
});

test("picking one selects it, and the one selected is marked", async () => {
    const shown = show(support(), { kind: "model", id: "fast" });
    expect(within(library()).getByRole("button", { name: /^fast/ }).getAttribute("aria-current")).toBe(
        "true",
    );
    await userEvent.click(within(library()).getByRole("button", { name: /^triage/ }));
    expect(shown.picks).toEqual([{ kind: "participant", id: "triage" }]);
});

test("a participant is added to the conversation selected, or the one its participant was picked in", async () => {
    const inDesk = show(support(), { kind: "conversation", id: "desk" });
    expect(screen.getByText("A new one joins Desk.")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "+ llm" }));
    expect(inDesk.changes[0]?.selection).toEqual({ kind: "participant", id: "llm-1", conversation: "desk" });
});

test("picked in a frame, a participant's frame is where the next goes; else nowhere yet", async () => {
    const picked = show(support(), { kind: "participant", id: "triage", conversation: "desk" });
    await userEvent.click(defined(screen.getAllByRole("button", { name: "+ human" })[0], "a button"));
    expect(picked.changes[0]?.selection).toEqual({
        kind: "participant",
        id: "human-1",
        conversation: "desk",
    });
});

test("with nothing that holds participants selected, one is added to no conversation", async () => {
    const shown = show(support(), { kind: "participant", id: "triage" });
    expect(
        screen.getByText("A new one joins no conversation: select one first to add it there."),
    ).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "+ human" }));
    expect(shown.changes[0]?.selection).toEqual({ kind: "participant", id: "human-1" });
});

test("every kind of participant is offered; a function only when the flow has a tool to call", async () => {
    const shown = show(support(), { kind: "flow" });
    const fn = screen.getByRole("button", { name: "+ function" });
    expect(fn.title).toBe(
        "One of the flow's tools, called with its arguments: no model. Or drag it onto a conversation.",
    );
    await userEvent.click(fn);
    expect(getIn(shown.changes[0]?.doc, ["participants", "function-1", "kind"])).toBe("function");
    await userEvent.click(screen.getByRole("button", { name: "+ wactorz agent" }));
    expect(getIn(shown.changes[1]?.doc, ["participants", "agent-1", "kind"])).toBe("agent");
    cleanup();
    show(setIn(support(), ["tools"], undefined), { kind: "flow" });
    const none = screen.getByRole<HTMLButtonElement>("button", { name: "+ function" });
    expect(none.disabled).toBe(true);
    expect(none.title).toBe("A function calls one of the flow's tools: add a tool first.");
    expect(none.getAttribute("draggable")).toBeNull();
});

test("a conversation is added, and run last", async () => {
    const shown = show(support(), { kind: "flow" });
    await userEvent.click(screen.getByRole("button", { name: "+ Conversation" }));
    expect(getIn(shown.changes[0]?.doc, ["agent", "then"])).toEqual(["conversation-1"]);
});

test("sections that are missing, or not objects, list nothing; entries that are not objects show their id", () => {
    show({ participants: { odd: 3 }, models: 5 }, { kind: "flow" });
    expect(within(library()).getByRole("button", { name: "odd" })).toBeDefined();
    expect(within(library()).getAllByRole("listitem")).toHaveLength(1);
});

test("a model added is the system's, a tool of each kind is named by its own empty field; each selected", async () => {
    const shown = show(support(), { kind: "flow" });
    await userEvent.click(within(library()).getByRole("button", { name: "+ Model" }));
    for (const kind of ["wactorz tool", "Python function", "MCP server"]) {
        await userEvent.click(within(library()).getByRole("button", { name: `+ ${kind}` }));
    }
    const [model, registered, module, mcp] = shown.changes.map(c => defined(c));
    expect(getIn(model?.doc, ["models", "model-1"])).toEqual({ provider: "system" });
    expect(model?.selection).toEqual({ kind: "model", id: "model-1" });
    expect(getIn(registered?.doc, ["tools", "registered-1"])).toEqual({ kind: "registered", name: "" });
    expect(getIn(module?.doc, ["tools", "module-1"])).toEqual({ kind: "module", ref: "" });
    expect(getIn(mcp?.doc, ["tools", "mcp-1"])).toEqual({ kind: "mcp", url: "" });
    expect(mcp?.selection).toEqual({ kind: "tool", id: "mcp-1" });
});

test("a pattern, folded under the conversations, adds a conversation made ready to fill", async () => {
    const user = userEvent.setup();
    const shown = show(support(), { kind: "flow" });
    await user.click(within(library()).getByText("Patterns"));
    const reflection = within(library()).getByRole("button", { name: "+ Reflection loop" });
    expect(reflection.title).toMatch(
        /^A writer and a critic, back and forth, until the critic says APPROVED\. Or drag it/u,
    );
    await user.click(reflection);
    const made = shown.changes[0];
    expect(made?.selection).toEqual({ kind: "conversation", id: "reflection" });
    expect(made === undefined ? undefined : getIn(made.doc, ["participants", "critic", "kind"])).toBe("llm");
});
