/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import { parseFlow, type JsonObject, type JsonValue } from "../flow";
import type { Path } from "./doc";
import { Inspector } from "./Inspector";
import { DEFAULT_SUMMARY_PROMPT } from "./Result";

function doc(name: string, ...edits: [string, Json][]): JsonObject {
    const flow = example(name);
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

function show(flow: JsonObject, id: string): [Path, JsonValue | undefined][] {
    const puts: [Path, JsonValue | undefined][] = [];
    const parsed = parseFlow(flow);
    render(
        <Inspector
            settleWith={() => undefined}
            doc={flow}
            flow={parsed.ok ? parsed.flow : undefined}
            selection={{ kind: "conversation", id }}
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

const choice = (label: string): HTMLSelectElement => screen.getByLabelText(label);
const at = (...rest: string[]): Path => ["conversations", "desk", "result", ...rest];
const status = (...rest: string[]): Path => ["conversations", "status-check", "result", ...rest];

test("the default summary prompt is the native runtime's", () => {
    const runtime = readFileSync(
        join(process.env["WALDIEZ_REPO"] ?? "", "waldiez", "engine", "native", "runtime.py"),
        "utf8",
    );
    expect(runtime).toContain(`"${DEFAULT_SUMMARY_PROMPT}"`);
});

test("the last turn is the unset choice, as `last` and no result are", async () => {
    const puts = show(doc("support.waldiez"), "status-check");
    expect(choice("Result").value).toBe("");
    expect(choice("Result").options[0]?.text).toBe("its last turn");
    await userEvent.selectOptions(choice("Result"), "a participant's last turn");
    await userEvent.selectOptions(choice("Result"), "a summary by a model");
    expect(puts).toEqual([
        [status(), { from: "participant", participant: "checker" }],
        [status(), { from: "summary", summary: {} }],
    ]);
});

test("a participant's: whose, among its participants; back to the last turn removes the result", async () => {
    const puts = show(doc("review.waldiez"), "review");
    expect(choice("Whose last turn").value).toBe("writer");
    await userEvent.selectOptions(choice("Whose last turn"), "critic");
    await userEvent.selectOptions(choice("Result"), "its last turn");
    expect(puts).toEqual([
        [["conversations", "review", "result", "participant"], "critic"],
        [["conversations", "review", "result"], undefined],
    ]);
});

test("a participant's, in a conversation with no start speaker, names its first", async () => {
    const puts = show(doc("support.waldiez", ["conversations.status-check.start", {}]), "status-check");
    await userEvent.selectOptions(choice("Result"), "a participant's last turn");
    expect(puts).toEqual([[status(), { from: "participant", participant: "checker" }]]);
});

test("a participant's, in a conversation with no one in it, names no one", async () => {
    const puts = show(
        doc(
            "support.waldiez",
            ["conversations.status-check.start", {}],
            ["conversations.status-check.participants", "x"],
        ),
        "status-check",
    );
    await userEvent.selectOptions(choice("Result"), "a participant's last turn");
    expect(puts).toEqual([[status(), { from: "participant" }]]);
});

test("a summary: its model, unset for the default, and its prompt with what it can use", async () => {
    const puts = show(doc("support.waldiez"), "desk");
    expect(choice("Result").value).toBe("summary");
    expect(choice("Summary by").value).toBe("fast");
    const prompt = screen.getByLabelText("Summary prompt");
    expect((prompt as HTMLTextAreaElement).placeholder).toBe(DEFAULT_SUMMARY_PROMPT);
    expect(screen.getAllByText("{last.text}").length).toBeGreaterThan(0);
    await userEvent.selectOptions(choice("Summary by"), "");
    await userEvent.clear(prompt);
    expect(puts).toEqual([
        [at("summary", "model"), undefined],
        [at("summary", "prompt"), undefined],
    ]);
});

test("a summary by a model: one is chosen", async () => {
    const puts = show(doc("support.waldiez", ["conversations.desk.result.summary", {}]), "desk");
    expect(choice("Summary by").value).toBe("");
    await userEvent.selectOptions(choice("Summary by"), "fast");
    expect(puts).toEqual([[at("summary", "model"), "fast"]]);
});

test("a result that is not an object, or not a flow to offer from, shows the last turn", () => {
    show(doc("support.waldiez", ["conversations.desk.result", "x"], ["name", 3]), "desk");
    expect(choice("Result").value).toBe("");
});

test("a summary in a document that is not a flow offers nothing", () => {
    show(doc("support.waldiez", ["name", 3]), "desk");
    expect(screen.queryByText("{last.text}")).toBeNull();
});

test("the entry conversation is marked", () => {
    show(doc("support.waldiez"), "desk");
    expect(screen.getByText("entry")).toBeTruthy();
});
