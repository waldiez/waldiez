/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import type { JsonObject, JsonValue } from "../flow";
import { getIn, type Path } from "./doc";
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
    /** What each change larger than a field made of the document. */
    readonly changed: JsonObject[];
}

function show(flow: JsonObject): Shown {
    const shown: Shown = { puts: [], picks: [], changed: [] };
    render(
        <Inspector
            settleWith={() => undefined}
            doc={flow}
            flow={undefined}
            selection={{ kind: "flow" }}
            put={(path, value) => {
                shown.puts.push([path, value]);
            }}
            settle={() => undefined}
            select={next => {
                shown.picks.push(next);
            }}
            change={made => {
                shown.changed.push(made(flow).doc);
            }}
        />,
    );
    return shown;
}

const choice = (label: string): HTMLSelectElement => screen.getByLabelText(label);
const button = (name: string): HTMLElement => screen.getByRole("button", { name });

test("one of the sequence is moved earlier or later; not past either end", async () => {
    const { puts } = show(doc("incident.waldiez"));
    expect(button("Move Root cause earlier")).toHaveProperty("disabled", true);
    expect(button("Move Postmortem later")).toHaveProperty("disabled", true);
    await userEvent.click(button("Move Root cause later"));
    await userEvent.click(button("Move Postmortem earlier"));
    expect(puts).toEqual([
        [
            ["agent", "then"],
            ["postmortem", "rootcause"],
        ],
        [
            ["agent", "then"],
            ["postmortem", "rootcause"],
        ],
    ]);
});

test("its agent: what it does, runs at once and most turns", async () => {
    const { puts } = show(doc("incident.waldiez"));
    expect(screen.getByLabelText<HTMLInputElement>("Runs at once").value).toBe("2");
    await userEvent.type(screen.getByLabelText("What it does"), "!");
    expect(puts).toEqual([[["agent", "description"], "Turns a fired alert into a reviewed postmortem.!"]]);
});

test("what a run goes through: the entry, then the others in order", async () => {
    const { puts, picks, changed } = show(doc("incident.waldiez"));
    expect(choice("Starts with").value).toBe("investigate");
    expect([...choice("Run after them").options].map(o => o.value)).toEqual(["", "status-check"]);
    expect([...choice("Starts with").options].map(o => o.text)).toContain("Root cause");
    await userEvent.click(button("Root cause"));
    await userEvent.selectOptions(choice("Run after them"), "status-check");
    await userEvent.click(button("Take Root cause out"));
    await userEvent.selectOptions(choice("Starts with"), "rootcause");
    await userEvent.selectOptions(choice("Starts with"), "status-check");
    expect(picks).toEqual([{ kind: "conversation", id: "rootcause" }]);
    expect(puts).toEqual([
        [
            ["agent", "then"],
            ["rootcause", "postmortem", "status-check"],
        ],
        [["agent", "then"], ["postmortem"]],
    ]);
    expect(changed.map(made => getIn(made, ["agent"]))).toEqual([
        expect.objectContaining({ entry: "rootcause", then: ["postmortem"] }),
        expect.objectContaining({ entry: "status-check", then: ["rootcause", "postmortem"] }),
    ]);
});

test("the only one in then chosen to start with leaves then out", async () => {
    const { changed } = show(doc("incident.waldiez", ["agent.then", ["rootcause"]]));
    await userEvent.selectOptions(choice("Starts with"), "rootcause");
    const agent = getIn(changed[0] ?? {}, ["agent"]) as Record<string, unknown>;
    expect(agent["entry"]).toBe("rootcause");
    expect(Object.hasOwn(agent, "then")).toBe(false);
    expect(agent["name"]).toBe("incident-desk");
});

test("the last one taken out of the sequence removes it", async () => {
    const { puts } = show(doc("incident.waldiez", ["agent.then", ["postmortem"]]));
    await userEvent.click(button("Take Postmortem out"));
    expect(puts).toEqual([[["agent", "then"], undefined]]);
});

test("conversations that are not an object: nothing to start with but the entry, not defined", () => {
    show(doc("chat.waldiez", ["conversations", []]));
    expect([...choice("Starts with").options].map(o => o.value)).toEqual(["", "chat"]);
});

test("topics: one listened on is a string, more a list, none removed", async () => {
    const { puts } = show(doc("incident.waldiez"));
    await userEvent.type(screen.getByLabelText("Listens on"), "alerts/again{Enter}");
    await userEvent.click(button("Take alerts/fired out"));
    await userEvent.type(screen.getByLabelText("Answers on"), "x");
    expect(puts).toEqual([
        [
            ["agent", "subscribes"],
            ["alerts/fired", "alerts/again"],
        ],
        [["agent", "subscribes"], undefined],
        [["agent", "publishes"], "incidents/postmortemsx"],
    ]);
});

test("a list of topics with one taken out is a string", async () => {
    const { puts } = show(doc("chat.waldiez", ["agent.subscribes", ["a", 3, "b"]]));
    await userEvent.click(button("Take a out"));
    expect(puts).toEqual([[["agent", "subscribes"], "b"]]);
});

test("tags: listed, the last removed", async () => {
    const { puts } = show(doc("chat.waldiez"));
    await userEvent.type(screen.getByLabelText("Tags"), "support{Enter}");
    expect(puts).toEqual([[["tags"], ["example", "chat", "human", "support"]]]);
    const again = show(doc("chat.waldiez", ["tags", ["example"]]));
    // The first one shown is still there, with its own "example": this is the second's.
    await userEvent.click(
        screen.getAllByRole("button", { name: "Take example out" }).at(-1) ?? document.body,
    );
    expect(again.puts).toEqual([[["tags"], undefined]]);
});

test("needs: packages listed, the last removed; memory", async () => {
    const { puts } = show(doc("chat.waldiez"));
    await userEvent.type(screen.getByLabelText("Python packages"), "httpx{Enter}");
    fireEvent.change(screen.getByLabelText("Memory (MB)"), { target: { value: "512" } });
    expect(puts[0]).toEqual([["agent", "requires", "packages"], ["httpx"]]);
    expect(puts.at(-1)).toEqual([["agent", "requires", "ram_mb"], 512]);
    const again = show(doc("chat.waldiez", ["agent.requires", { packages: ["httpx"] }]));
    await userEvent.click(screen.getAllByRole("button", { name: "Take httpx out" })[0] ?? document.body);
    expect(again.puts).toEqual([[["agent", "requires", "packages"], undefined]]);
});

test("input and output: the file's objects shown as JSON", () => {
    show(doc("review.waldiez"));
    expect(screen.getByLabelText<HTMLTextAreaElement>("Output").value).toContain('"text": "{result}"');
    expect(screen.getByLabelText<HTMLTextAreaElement>("Output schema").value).toBe("");
});

test("the agent's avatar: parts over what the file names, back to its own removes it", async () => {
    const { puts } = show(doc("incident.waldiez"));
    expect(choice("Holds").value).toBe("=clipboard");
    await userEvent.selectOptions(choice("Hat"), "tophat");
    await userEvent.click(button("Back to its own"));
    expect(puts).toEqual([
        [["agent", "avatar"], { kind: "monitor", accent: "#e0603a", prop: "clipboard", top: "tophat" }],
        [["agent", "avatar"], undefined],
    ]);
});

test("an agent with no name is still drawn", () => {
    show(doc("chat.waldiez", ["agent.name", 3]));
    expect(document.querySelector(".wz-portrait")).not.toBeNull();
});

test("a conversation run twice in then: × takes out the one it is beside", async () => {
    const { puts } = show(doc("incident.waldiez", ["agent.then", ["rootcause", "postmortem", "rootcause"]]));
    const outs = screen.getAllByRole("button", { name: "Take Root cause out" });
    await userEvent.click(outs[1] ?? document.body);
    expect(puts).toEqual([
        [
            ["agent", "then"],
            ["rootcause", "postmortem"],
        ],
    ]);
});

test("a topic named twice: × takes out the one it is beside", async () => {
    const { puts } = show(doc("chat.waldiez", ["agent.subscribes", ["a", "b", "a"]]));
    await userEvent.click(screen.getAllByRole("button", { name: "Take a out" })[0] ?? document.body);
    expect(puts).toEqual([
        [
            ["agent", "subscribes"],
            ["b", "a"],
        ],
    ]);
});

test("an agent that is not an object yet, given an entry, is one", async () => {
    const { changed } = show(doc("chat.waldiez", ["agent", 3]));
    await userEvent.selectOptions(choice("Starts with"), "chat");
    expect(getIn(changed[0] ?? {}, ["agent"])).toEqual({ entry: "chat" });
});
