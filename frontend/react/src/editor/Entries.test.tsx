/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import type { JsonObject, JsonValue } from "../flow";
import type { Changed } from "./changes";
import { getIn, type Path } from "./doc";
import { Inspector } from "./Inspector";
import type { Selection } from "./selection";

function doc(...edits: [string, Json][]): JsonObject {
    const flow = example("support.waldiez");
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

interface Shown {
    readonly puts: [Path, JsonValue | undefined][];
    readonly changes: Changed[];
}

function show(flow: JsonObject, selection: Selection): Shown {
    const shown: Shown = { puts: [], changes: [] };
    render(
        <Inspector
            settleWith={() => undefined}
            doc={flow}
            flow={undefined}
            selection={selection}
            put={(path, value) => {
                shown.puts.push([path, value]);
            }}
            settle={() => undefined}
            select={() => undefined}
            change={made => {
                shown.changes.push(made(flow));
            }}
        />,
    );
    return shown;
}

const choice = (label: string): HTMLSelectElement => screen.getByLabelText(label);
const box = (label: string): HTMLInputElement => screen.getByLabelText(label);

test("a model: its provider, name and params; deleted, what names it is left", async () => {
    const shown = show(doc(), { kind: "model", id: "fast" });
    expect(screen.getByRole("heading").textContent).toBe("Model fast");
    expect(choice("Provider").value).toBe("anthropic");
    expect(box("Model name").value).toBe("claude-haiku-5-5");
    expect(box("Temperature").value).toBe("0");
    expect(box("Temperature").step).toBe("0.1");
    fireEvent.change(box("Most tokens"), { target: { value: "800" } });
    await userEvent.selectOptions(choice("Provider"), "Ollama");
    await userEvent.click(screen.getByRole("button", { name: "Delete model" }));
    expect(shown.puts).toEqual([
        [["models", "fast", "params", "max_tokens"], 800],
        [["models", "fast"], { provider: "ollama", model: "claude-haiku-5-5", params: { temperature: 0 } }],
    ]);
    expect(getIn(shown.changes[0]?.doc, ["models", "fast"])).toBeUndefined();
    expect(shown.changes[0]?.selection).toEqual({ kind: "flow" });
});

test("the system's model has no name: choosing it takes the name out", async () => {
    const shown = show(doc(), { kind: "model", id: "fast" });
    await userEvent.selectOptions(choice("Provider"), "system (what wactorz runs on)");
    expect(shown.puts).toEqual([[["models", "fast"], { provider: "system", params: { temperature: 0 } }]]);
});

test("the system's model says where it comes from", () => {
    show(doc(), { kind: "model", id: "default" });
    expect(screen.queryByLabelText("Model name")).toBeNull();
    expect(screen.getByText(/The model wactorz runs on/u)).toBeTruthy();
});

test("a model with a provider that is not a string chooses none", () => {
    show(doc(["models.fast.provider", 3], ["models.fast.params", { temperature: "hot" }]), {
        kind: "model",
        id: "fast",
    });
    expect(choice("Provider").value).toBe("");
    expect(box("Temperature").value).toBe("");
});

test("a registered tool: its name as the catalog lists it, and its description", async () => {
    const shown = show(doc(["tools.web", { kind: "registered", name: "web.search" }]), {
        kind: "tool",
        id: "web",
    });
    expect(screen.getByRole("heading").textContent).toBe("Tool webregistered");
    expect(box("Name").value).toBe("web.search");
    await userEvent.type(box("Description"), "x");
    await userEvent.click(screen.getByRole("button", { name: "Delete tool" }));
    expect(shown.puts).toEqual([[["tools", "web", "description"], "x"]]);
    expect(getIn(shown.changes[0]?.doc, ["tools", "web"])).toBeUndefined();
});

test("a module tool: its function and the packages it needs", async () => {
    const shown = show(doc(), { kind: "tool", id: "lookup_order" });
    expect(screen.getByText("module · export only")).toBeTruthy();
    expect(box("Function").value).toBe("tools:lookup_order");
    await userEvent.type(box("Packages it needs"), "httpx{Enter}");
    expect(shown.puts).toEqual([[["tools", "lookup_order", "requires"], ["httpx"]]]);
    shown.puts.length = 0;
});

test("a module tool's last package taken out removes the list", async () => {
    const shown = show(doc(["tools.lookup_order.requires", ["httpx", 3]]), {
        kind: "tool",
        id: "lookup_order",
    });
    await userEvent.click(screen.getByRole("button", { name: "Take httpx out" }));
    expect(shown.puts).toEqual([[["tools", "lookup_order", "requires"], undefined]]);
});

test("an MCP tool by a server's name; switching to an address or a program drops the others", async () => {
    const shown = show(doc(), { kind: "tool", id: "kb" });
    expect(choice("Reached").value).toBe("server");
    expect(box("Server name").value).toBe("kb");
    await userEvent.selectOptions(choice("Reached"), "by address");
    await userEvent.selectOptions(choice("Reached"), "by a program it starts (export only)");
    await userEvent.click(screen.getByRole("button", { name: "Take search_articles out" }));
    const include = ["search_articles"];
    expect(shown.puts).toEqual([
        [["tools", "kb"], { kind: "mcp", include, url: "" }],
        [["tools", "kb"], { kind: "mcp", include, command: [""] }],
        [["tools", "kb", "include"], undefined],
    ]);
});

test("switching to a program keeps the variables it is passed; to another way drops them", async () => {
    const shown = show(doc(["tools.kb", { kind: "mcp", url: "https://x", env: ["TOKEN"] }]), {
        kind: "tool",
        id: "kb",
    });
    await userEvent.selectOptions(choice("Reached"), "by a program it starts (export only)");
    await userEvent.selectOptions(choice("Reached"), "by a server the deployment names");
    expect(shown.puts).toEqual([
        [["tools", "kb"], { kind: "mcp", command: [""], env: ["TOKEN"] }],
        [["tools", "kb"], { kind: "mcp", server: "" }],
    ]);
});

test("a model that is not an object yet, given a provider, is one", async () => {
    const shown = show(doc(["models.fast", { provider: "openai" }]), { kind: "model", id: "fast" });
    await userEvent.selectOptions(choice("Provider"), "Ollama");
    expect(shown.puts).toEqual([[["models", "fast"], { provider: "ollama" }]]);
});

test("an MCP tool by address", () => {
    show(doc(["tools.kb", { kind: "mcp", url: "https://x" }]), { kind: "tool", id: "kb" });
    expect(box("Address").value).toBe("https://x");
});

test("an MCP tool by a program: its arguments one to a line, repeats kept; its variables", async () => {
    const shown = show(doc(["tools.kb", { kind: "mcp", command: ["npx", "-y", "-y"] }]), {
        kind: "tool",
        id: "kb",
    });
    const args = screen.getByLabelText<HTMLTextAreaElement>("Program and arguments");
    expect(args.value).toBe("npx\n-y\n-y");
    fireEvent.change(args, { target: { value: "npx\n" } });
    fireEvent.change(args, { target: { value: "" } });
    await userEvent.type(box("Variables passed to it"), "GITHUB_TOKEN{Enter}");
    const at = (key: string): Path => ["tools", "kb", key];
    expect(shown.puts).toEqual([
        [at("command"), ["npx", ""]],
        [at("command"), [""]], // still a program's, and the box with it
        [at("env"), ["GITHUB_TOKEN"]],
    ]);
});

test("an MCP tool reached no way chooses none; a tool of no kind shows only its description", () => {
    show(doc(["tools.kb", { kind: "mcp" }]), { kind: "tool", id: "kb" });
    expect(choice("Reached").value).toBe("");
});

test("a tool of a kind there is not, or none, shows its description", () => {
    show(doc(["tools.kb", { kind: "builtin" }], ["tools.other", { name: "x" }]), { kind: "tool", id: "kb" });
    expect(screen.getByRole("heading").textContent).toBe("Tool kbbuiltin");
    expect(box("Description").value).toBe("");
});

test("a tool with no kind has no chip", () => {
    show(doc(["tools.other", { name: "x" }]), { kind: "tool", id: "other" });
    expect(screen.getByRole("heading").textContent).toBe("Tool other");
});

test("an id is renamed on Enter or on leaving the box, not while it is not one; Escape puts it back", async () => {
    const shown = show(doc(), { kind: "model", id: "fast" });
    const id = box("Id");
    await userEvent.clear(id);
    await userEvent.type(id, "9{Enter}");
    expect(screen.getByText(/^An id starts with a letter/u)).toBeTruthy();
    await userEvent.type(id, "{Escape}");
    expect(id.value).toBe("fast");
    await userEvent.type(id, "er{Enter}");
    expect(shown.changes.map(c => c.selection)).toEqual([{ kind: "model", id: "faster" }]);
    expect(getIn(shown.changes[0]?.doc, ["participants", "triage", "model"])).toBe("faster");
});

test("renaming default says what it does to the choices that name no model, then does it", async () => {
    const shown = show(doc(), { kind: "model", id: "default" });
    const id = box("Id");
    await userEvent.clear(id);
    await userEvent.type(id, "base");
    expect(
        screen.getByText("2 choices name no model: each will name base, so it keeps using this one."),
    ).toBeTruthy();
    await userEvent.type(id, "{Enter}");
    expect(getIn(shown.changes[0]?.doc, ["participants", "billing", "model"])).toBe("base");
});

test("a tool's id: taken by another is said, and leaving the box takes a good one", async () => {
    const shown = show(doc(), { kind: "tool", id: "kb" });
    const id = box("Id");
    await userEvent.clear(id);
    await userEvent.type(id, "lookup_order");
    expect(screen.getByText("There is a tool lookup_order already.")).toBeTruthy();
    fireEvent.blur(id);
    await userEvent.clear(id);
    await userEvent.type(id, "docs");
    fireEvent.blur(id);
    fireEvent.blur(id);
    expect(shown.changes.map(c => c.selection)).toEqual([
        { kind: "tool", id: "docs" },
        { kind: "tool", id: "docs" },
    ]);
});
