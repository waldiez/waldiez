/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { defined, example, put as edit, type Json } from "../../../testing/flows";
import { parseFlow, type Flow, type JsonObject, type JsonValue } from "../flow";
import type { Changed } from "./changes";
import { getIn, type Path } from "./doc";
import { RoutingFields, scopeOf } from "./Routing";
import type { Selection } from "./selection";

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

function show(flow: JsonObject, id: string, valid?: Flow): Shown {
    const shown: Shown = { puts: [], changes: [], selects: [] };
    render(
        <RoutingFields
            doc={flow}
            flow={valid}
            id={id}
            put={(path, value) => {
                shown.puts.push([path, value]);
            }}
            settle={() => undefined}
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

const R = ["conversations", "review", "routing"];

test("what a conversation's routing can name", () => {
    const support = doc("support.waldiez");
    const { words, ...lists } = scopeOf(support, "status-check");
    expect(lists).toEqual({
        members: ["checker", "status"],
        tools: ["lookup_order", "issue_refund", "kb"],
        models: ["default", "fast"],
        conversations: ["desk"],
        offers: [],
    });
    expect([words.participant("checker"), words.conversation("desk")]).toEqual([
        getIn(support, ["participants", "checker", "name"]),
        getIn(support, ["conversations", "desk", "name"]) ?? "desk",
    ]);
    expect(scopeOf(support, "desk", parsed(support)).offers.map(o => o.text)).toContain("{last.text}");
    const { words: _words, ...bare } = scopeOf({ conversations: { c: { participants: [1, "a"] } } }, "c");
    expect(bare).toEqual({
        members: ["a"],
        tools: [],
        models: [],
        conversations: [],
        offers: [],
    });
});

test("who starts, and with what: offered what is in reach before any turn", async () => {
    const review = doc("review.waldiez");
    const { puts } = show(review, "review", parsed(review));
    await userEvent.selectOptions(screen.getByLabelText("Who speaks first"), "critic");
    await userEvent.type(screen.getByLabelText("Start message"), "!");
    expect(puts[0]).toEqual([["conversations", "review", "start", "speaker"], "critic"]);
    expect(puts[1]?.[0]).toEqual(["conversations", "review", "start", "message"]);
    const offers = within(screen.getByRole("group", { name: "Can use" }));
    expect(offers.getByRole("button", { name: "{input.text}" })).toBeDefined();
    expect(offers.queryByRole("button", { name: "{last.text}" })).toBeNull();
});

test("the context a conversation starts with: an object, or nothing", async () => {
    const { puts } = show(doc("review.waldiez"), "review");
    const box = screen.getByLabelText<HTMLTextAreaElement>("Starting context");
    expect(box.value).toBe("");
    await userEvent.type(box, '{{"status": "open"}');
    expect(puts.at(-1)).toEqual([["conversations", "review", "context"], { status: "open" }]);
});

test("a start that is not there shows empty: no speaker is claimed", () => {
    show(doc("review.waldiez", ["conversations.review.start", {}]), "review");
    expect(screen.getByLabelText<HTMLSelectElement>("Who speaks first").value).toBe("");
    expect(screen.getByLabelText<HTMLTextAreaElement>("Start message").value).toBe("");
});

test("each transition is a row, in the order they are tried, that opens it", async () => {
    const { selects } = show(
        doc("review.waldiez", [
            "conversations.review.routing.transitions",
            [
                { id: "low", when: { kind: "always" }, then: { kind: "stay" } },
                {
                    id: "high",
                    priority: 3,
                    when: { kind: "from", participant: "critic" },
                    then: { kind: "terminate" },
                },
                { when: { kind: "always" }, then: { kind: "stay" } },
            ],
        ]),
        "review",
    );
    const rows = screen.getAllByRole("button", { name: /^Transition / });
    expect(rows.map(r => r.getAttribute("aria-label"))).toEqual([
        "Transition high",
        "Transition low",
        "Transition (no id)",
    ]);
    expect(rows[0]?.textContent).toBe("highp3after critic → ends");
    await userEvent.click(defined(rows[1]));
    expect(selects).toEqual([{ kind: "transition", conversation: "review", index: 0 }]);
});

test("a new transition is added and opened", async () => {
    const { changes } = show(doc("review.waldiez"), "review");
    await userEvent.click(screen.getByRole("button", { name: "+ transition" }));
    expect(changes[0]?.selection).toEqual({ kind: "transition", conversation: "review", index: 1 });
    expect(getIn(changes[0]?.doc ?? {}, [...R, "transitions", 1])).toEqual({
        id: "t-1",
        when: { kind: "text_contains", text: "DONE" },
        then: { kind: "terminate", reason: "done" },
    });
});

test("the first transition of a conversation without routing; none yet is said", async () => {
    const { changes } = show(doc("review.waldiez", ["conversations.review.routing", {}]), "review");
    expect(screen.getByText("No transitions yet.")).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "+ transition" }));
    expect(getIn(changes[0]?.doc ?? {}, [...R, "transitions"])).toEqual([
        expect.objectContaining({ id: "t-1" }),
    ]);
});

test("the fallback can be left unset, which ends the conversation", async () => {
    const { puts } = show(
        doc("review.waldiez", ["conversations.review.routing.default", { kind: "stay" }]),
        "review",
    );
    const otherwise = screen.getByRole("group", { name: "Otherwise" });
    const kind = within(otherwise).getByLabelText<HTMLSelectElement>("Kind");
    expect(within(kind).getByRole("option", { name: "the conversation ends (no route)" })).toBeDefined();
    await userEvent.selectOptions(kind, "");
    expect(puts).toEqual([[[...R, "default"], undefined]]);
});
