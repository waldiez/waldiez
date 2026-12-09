/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen, within, type BoundFunctions, type queries } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";

import { append, example, put, type Json } from "../../../testing/flows";
import type { Flow, JsonObject } from "../flow";
import { Editor } from "./Editor";

function flow(name: string, ...edits: [string, Json][]): JsonObject {
    const doc = example(name);
    for (const [path, value] of edits) {
        put(doc, path, value);
    }
    return doc as JsonObject;
}

const dialog = (): HTMLElement => screen.getByRole("dialog", { name: "Run this flow" });
const inDialog = (): BoundFunctions<typeof queries> => within(dialog());

test("Run, with no host to run it, says how: what to set, and the commands for its file", async () => {
    const user = userEvent.setup();
    const { container } = render(<Editor doc={flow("review.waldiez")} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    const needs = inDialog().getByRole("heading", { name: "What it needs first" }).nextElementSibling;
    expect(needs?.textContent).toBe(
        "LLM_PROVIDER: the provider wactorz runs with, for what names no model of its own (or --llm; else" +
            " anthropic)LLM_MODEL: its model (or --model; else wactorz's default for it)LLM_API_KEY: its key," +
            " where the provider's own variable is not set",
    );
    const commands = inDialog()
        .getAllByRole("code")
        .map(code => code.textContent);
    expect(commands).toContain("waldiez run review.waldiez");
    expect(inDialog().getByText(/it would take this one/)).toBeDefined();
    const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
    expect(results.violations.map(v => v.id)).toEqual([]);
    await user.click(inDialog().getByRole("button", { name: "Copy waldiez run review.waldiez" }));
    expect(await navigator.clipboard.readText()).toBe("waldiez run review.waldiez");
    expect(inDialog().getByText("Copied")).toBeDefined();
    await user.click(inDialog().getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
});

test("a flow with its own models, actors and tools says them, and what a flow runner refuses", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<Editor doc={flow("support.waldiez")} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(inDialog().getByText(/the anthropic key, for model fast/)).toBeDefined();
    expect(inDialog().getByText("the wactorz actor it asks, running:").textContent).toBe(
        "the wactorz actor it asks, running: uptime",
    );
    expect(inDialog().getByText(/what its tools read/)).toBeDefined();
    expect(inDialog().getByText(/not for this flow: it asks wactorz actors \(uptime\)/)).toBeDefined();
    expect(
        inDialog().getByText(
            "A flow runner on a running wactorz takes a flow as data. By a flow runner's default settings, it" +
                " would refuse this one: 4 reasons, listed under Problems.",
        ),
    ).toBeDefined();
    unmount();
    const two = example("support.waldiez");
    put(two, "participants.pager", { kind: "agent", name: "pager", actor: "pager" });
    append(two, "conversations.status-check.participants", "pager");
    render(<Editor doc={two as JsonObject} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(inDialog().getByText(/the wactorz actors it asks/).textContent).toBe(
        "the wactorz actors it asks, running: uptime, pager",
    );
});

test("a flow that needs nothing set says so; one refusal is one reason (an Ollama model, by default)", async () => {
    const user = userEvent.setup();
    render(
        <Editor
            doc={flow("review.waldiez", ["models.default", { provider: "ollama", model: "qwen2.5:7b" }])}
        />,
    );
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(inDialog().getByText("Nothing: no keys to set, and no actors to ask.")).toBeDefined();
    expect(inDialog().getByText(/it would refuse this one: one reason/)).toBeDefined();
});

test("a page with no clipboard says to select the command instead", async () => {
    const user = userEvent.setup();
    render(<Editor doc={flow("review.waldiez")} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    const copy = vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("not allowed"));
    await user.click(inDialog().getByRole("button", { name: "Copy waldiez validate review.waldiez" }));
    copy.mockRestore();
    expect(await inDialog().findByText("Select it to copy")).toBeDefined();
});

test("a file with errors still has its commands, and says to fix it first", async () => {
    const user = userEvent.setup();
    render(<Editor doc={flow("review.waldiez", ["participants.writer.name", ""])} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(inDialog().getByText(/It has problems to fix first/)).toBeDefined();
    expect(inDialog().queryByRole("heading", { name: "What it needs first" })).toBeNull();
    expect(inDialog().queryByText(/A flow runner on a running wactorz/)).toBeNull();
    expect(inDialog().getByText("waldiez run review.waldiez")).toBeDefined();
});

test("the file downloads from the dialog too", async () => {
    const user = userEvent.setup();
    const names: string[] = [];
    URL.createObjectURL = (): string => "blob:flow";
    URL.revokeObjectURL = (): void => undefined;
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
        this: HTMLAnchorElement,
    ) {
        names.push(this.download);
    });
    render(<Editor doc={flow("review.waldiez")} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    await user.click(inDialog().getByRole("button", { name: "Download review.waldiez" }));
    click.mockRestore();
    expect(names).toEqual(["review.waldiez"]);
});

test("a host that runs flows is handed the document, once it loads", async () => {
    const user = userEvent.setup();
    const ran: JsonObject[] = [];
    const host = {
        onRun: (doc: JsonObject, _flow: Flow): void => {
            ran.push(doc);
        },
    };
    const { unmount } = render(<Editor doc={flow("review.waldiez")} host={host} />);
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(ran).toEqual([flow("review.waldiez")]);
    expect(screen.queryByRole("dialog")).toBeNull();
    unmount();
    render(<Editor doc={flow("review.waldiez", ["participants.writer.name", ""])} host={host} />);
    const run = screen.getByRole("button", { name: "Run" });
    expect((run as HTMLButtonElement).disabled).toBe(true);
    const why = run.getAttribute("aria-describedby") ?? "";
    expect(document.getElementById(why)?.textContent).toBe("Fix the errors under Problems to run it");
});
