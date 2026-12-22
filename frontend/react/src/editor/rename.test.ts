/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put, type Json } from "../../../testing/flows";
import { checkFlow, parseFlow, type JsonObject } from "../flow";
import { getIn } from "./doc";
import { renameEntry, renameNote, renameProblem } from "./rename";

/** The support example, with a call that returns to a model's choice and a tool condition deep in a transition. */
function support(...edits: [string, Json][]): JsonObject {
    const flow = example("support.waldiez");
    put(flow, "conversations.desk.result.summary.model", "fast");
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    put(flow, "conversations.desk.routing.transitions.0.then.return_to", {
        kind: "choose",
        among: ["billing"],
        by: { model: "fast" },
    });
    put(flow, "conversations.desk.routing.transitions.1.when", {
        kind: "any",
        of: [{ kind: "not", condition: { kind: "tool_called", tool: "issue_refund" } }, { kind: "always" }],
    });
    return flow as JsonObject;
}

test("a model renamed: the entry in its place, every choice of it follows", () => {
    const { doc, selection } = renameEntry(support(), "models", "fast", "quick");
    expect(Object.keys(getIn(doc, ["models"]) as JsonObject)).toEqual(["default", "quick"]);
    expect(getIn(doc, ["participants", "triage", "model"])).toBe("quick");
    expect(getIn(doc, ["participants", "checker", "model"])).toBe("quick");
    expect(getIn(doc, ["conversations", "desk", "routing", "default", "by", "model"])).toBe("quick");
    expect(
        getIn(doc, [
            "conversations",
            "desk",
            "routing",
            "transitions",
            0,
            "then",
            "return_to",
            "by",
            "model",
        ]),
    ).toBe("quick");
    expect(getIn(doc, ["conversations", "desk", "result", "summary", "model"])).toBe("quick");
    expect(selection).toEqual({ kind: "model", id: "quick" });
    expect(parseFlow(doc).ok).toBe(true);
    expect(JSON.stringify(doc)).not.toContain('"fast"');
});

test("a tool renamed: in a participant's tools, a function's tool and a condition however deep", () => {
    const before = support([
        "participants.refunder",
        { kind: "function", name: "refunder", tool: "issue_refund" },
    ]);
    const { doc, selection } = renameEntry(before, "tools", "issue_refund", "refund");
    expect(Object.keys(getIn(doc, ["tools"]) as JsonObject)).toEqual(["lookup_order", "refund", "kb"]);
    expect(getIn(doc, ["participants", "billing", "tools"])).toEqual(["lookup_order", "refund"]);
    expect(getIn(doc, ["participants", "refunder", "tool"])).toBe("refund");
    expect(
        getIn(doc, [
            "conversations",
            "desk",
            "routing",
            "transitions",
            1,
            "when",
            "of",
            0,
            "condition",
            "tool",
        ]),
    ).toBe("refund");
    expect(selection).toEqual({ kind: "tool", id: "refund" });
    // The module function keeps its own name: only the id changed.
    expect(JSON.stringify(doc)).not.toContain('"issue_refund"');
});

test("what is not the flow's shape is passed over", () => {
    const flow = example("support.waldiez");
    put(flow, "participants.odd", 3);
    put(flow, "conversations.desk.routing.transitions", [3, { when: 3, then: 3 }]);
    put(flow, "conversations.desk.routing.default", { kind: "conversation" });
    put(flow, "conversations.status-check.routing", 3);
    const { doc } = renameEntry(flow as JsonObject, "tools", "kb", "kb2");
    expect(getIn(doc, ["participants", "tech", "tools"])).toEqual(["kb2"]);
    const models = renameEntry(flow as JsonObject, "models", "fast", "quick").doc;
    expect(getIn(models, ["participants", "triage", "model"])).toBe("quick");
});

test("what a new id may not be: not an id, or another's", () => {
    const flow = support();
    expect(renameProblem(flow, "models", "fast", "default")).toBe("There is a model default already.");
    expect(renameProblem(flow, "tools", "kb", "lookup_order")).toBe("There is a tool lookup_order already.");
    expect(renameProblem(flow, "models", "fast", "9lives")).toMatch(/^An id starts with a letter/u);
    expect(renameProblem(flow, "models", "fast", "fast")).toBeUndefined();
    expect(renameProblem(flow, "models", "fast", "quick")).toBeUndefined();
    expect(renameProblem(support(["tools", 3]), "tools", "kb", "x")).toBeUndefined();
});

test("a condition on another tool, and a flow with no participants or conversations, are left as they are", () => {
    const flow = support([
        "conversations.desk.routing.transitions.0.when",
        { kind: "tool_called", tool: "kb" },
    ]);
    const { doc } = renameEntry(flow, "tools", "lookup_order", "orders");
    expect(getIn(doc, ["conversations", "desk", "routing", "transitions", 0, "when", "tool"])).toBe("kb");
    const empty = example("support.waldiez");
    put(empty, "participants", 3);
    put(empty, "conversations", 3);
    const bare = renameEntry(empty as JsonObject, "models", "fast", "quick");
    expect(Object.keys(getIn(bare.doc, ["models"]) as JsonObject)).toEqual(["default", "quick"]);
});

/** The support example with its summary naming no model: billing, tech and the summary use `default`. */
function unnamed(...edits: [string, Json][]): JsonObject {
    return support(["conversations.desk.result.summary", { prompt: "Write the reply." }], ...edits);
}

test("default renamed: every choice that named no model names the new id", () => {
    const { doc } = renameEntry(unnamed(["participants.odd", 3]), "models", "default", "base");
    expect(Object.keys(getIn(doc, ["models"]) as JsonObject)).toEqual(["base", "fast"]);
    expect(getIn(doc, ["participants", "billing", "model"])).toBe("base");
    expect(getIn(doc, ["participants", "tech", "model"])).toBe("base");
    expect(getIn(doc, ["conversations", "desk", "result", "summary", "model"])).toBe("base");
    expect(getIn(doc, ["participants", "triage", "model"])).toBe("fast");
    expect(getIn(doc, ["participants", "supervisor", "model"])).toBeUndefined();
    expect(getIn(doc, ["participants", "status", "model"])).toBeUndefined();
});

test("another model renamed leaves the choices that name none as they are", () => {
    const { doc } = renameEntry(unnamed(), "models", "fast", "quick");
    expect(getIn(doc, ["participants", "billing", "model"])).toBeUndefined();
    expect(getIn(doc, ["conversations", "desk", "result", "summary", "model"])).toBeUndefined();
});

test("what a rename of a model does beyond itself is said before it is taken", () => {
    const flow = unnamed();
    expect(renameNote(flow, "models", "default", "base")).toBe(
        "3 choices name no model: each will name base, so it keeps using this one.",
    );
    const one = unnamed(
        ["participants.tech.model", "fast"],
        ["conversations.desk.result.summary.model", "fast"],
    );
    expect(renameNote(one, "models", "default", "base")).toBe(
        "1 choice names no model: each will name base, so it keeps using this one.",
    );
    const named: [string, Json][] = [
        ["participants.billing.model", "fast"],
        ["participants.tech.model", "fast"],
        ["conversations.desk.result.summary.model", "fast"],
    ];
    expect(renameNote(unnamed(...named), "models", "default", "base")).toBeUndefined();
    const alone = unnamed(...named, ["models", { fast: { provider: "system" } }]);
    expect(renameNote(alone, "models", "fast", "default")).toBe(
        "Choices that name no model will use this one.",
    );
    const noDefault = unnamed(["models", { fast: { provider: "system" } }]);
    expect(renameNote(noDefault, "models", "fast", "default")).toBe(
        "3 choices name no model: they will use this one instead of the system's.",
    );
    expect(renameNote(flow, "models", "fast", "quick")).toBeUndefined();
    expect(renameNote(flow, "models", "default", "default")).toBeUndefined();
    expect(renameNote(flow, "tools", "kb", "default")).toBeUndefined();
});

/** The support example as a document, with ``edits`` made. */
function supportDoc(...edits: [string, Json][]): JsonObject {
    const flow = example("support.waldiez");
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

/** What the checks say of ``doc``, which must be a flow. */
function said(doc: JsonObject): string[] {
    const parsed = parseFlow(doc);
    expect(parsed.ok).toBe(true);
    return parsed.ok ? checkFlow(parsed.flow).map(p => `${p.severity} ${p.pointer}: ${p.message}`) : [];
}

test("a participant renamed: every reference, its look and its places follow, in their order", () => {
    const before = supportDoc(
        ["conversations.desk.result", { from: "participant", participant: "billing" }],
        [
            "ui",
            {
                conversations: { desk: { nodes: { triage: { x: 1, y: 2 }, billing: { x: 3, y: 4 } } } },
                participants: { billing: { color: "#4a9f45" } },
            },
        ],
    );
    const { doc, selection } = renameEntry(before, "participants", "billing", "accounts");
    expect(Object.keys(getIn(doc, ["participants"]) as JsonObject)).toEqual([
        "triage",
        "accounts",
        "tech",
        "supervisor",
        "status",
        "checker",
    ]);
    expect(getIn(doc, ["participants", "triage", "handoffs", "to"])).toEqual(["accounts", "tech"]);
    expect(getIn(doc, ["conversations", "desk", "routing", "default", "among"])).toEqual([
        "accounts",
        "tech",
    ]);
    expect(Object.keys(getIn(doc, ["ui", "conversations", "desk", "nodes"]) as JsonObject)).toEqual([
        "triage",
        "accounts",
    ]);
    expect(getIn(doc, ["ui", "participants", "accounts"])).toEqual({ color: "#4a9f45" });
    // Its name stays: only its id is renamed.
    expect(JSON.stringify(doc).replace('"name":"billing"', "")).not.toContain('"billing"');
    expect(said(doc)).toEqual(said(before));
    expect(selection).toEqual({ kind: "participant", id: "accounts" });
});

test("a conversation renamed: the entry, the sequence, calls, templates reading its result and its frame follow", () => {
    const before = supportDoc(
        ["agent.then", ["status-check"]],
        ["participants.checker.prompt", "Check {results.status-check.text}, not {context.status}."],
        ["ui", { conversations: { "status-check": { x: 10, y: 20 } } }],
    );
    const { doc, selection } = renameEntry(before, "conversations", "status-check", "probe");
    expect(Object.keys(getIn(doc, ["conversations"]) as JsonObject)).toEqual(["desk", "probe"]);
    expect(getIn(doc, ["agent", "then"])).toEqual(["probe"]);
    expect(getIn(doc, ["participants", "checker", "prompt"])).toBe(
        "Check {results.probe.text}, not {context.status}.",
    );
    expect(getIn(doc, ["ui", "conversations", "probe"])).toEqual({ x: 10, y: 20 });
    expect(JSON.stringify(doc)).not.toContain("status-check");
    // The same problems, said of the new id.
    expect(said(doc)).toEqual(said(before).map(line => line.replaceAll("status-check", "probe")));
    expect(selection).toEqual({ kind: "conversation", id: "probe" });
    expect(renameEntry(before, "conversations", "desk", "front").doc["agent"]).toMatchObject({
        entry: "front",
    });
});

test("a participant or conversation is not renamed in a document that is not a flow yet", () => {
    const broken = supportDoc(["participants.tech.name", 3]);
    expect(renameProblem(broken, "participants", "billing", "accounts")).toMatch(
        /^The flow has problems in its shape/u,
    );
    expect(renameProblem(broken, "conversations", "desk", "billing")).toMatch(
        /^The flow has problems in its shape/u,
    );
    expect(renameProblem(broken, "participants", "billing", "billing")).toBeUndefined();
    expect(renameProblem(broken, "participants", "billing", "tech")).toBe(
        "There is a participant tech already.",
    );
    expect(renameProblem(broken, "models", "fast", "quick")).toBeUndefined();
    expect(renameEntry(broken, "participants", "billing", "accounts").doc).toBe(broken);
});

test("in a document that is not a flow yet, what nothing names is renamed: the entry and its places", () => {
    // Cleared to start over: no conversation yet, a participant added, and its place on the canvas.
    const cleared: JsonObject = {
        schema: 1,
        id: "fresh",
        participants: { "llm-1": { kind: "llm", name: "writer", prompt: "" } },
        conversations: {},
        agent: { name: "fresh", entry: "chat" },
        ui: {
            participants: { "llm-1": { avatar: "robot" } },
            conversations: { chat: { nodes: { "llm-1": { x: 1, y: 2 } } } },
        },
    };
    expect(parseFlow(cleared).ok).toBe(false);
    expect(renameProblem(cleared, "participants", "llm-1", "writer")).toBeUndefined();
    const { doc, selection } = renameEntry(cleared, "participants", "llm-1", "writer");
    expect(getIn(doc, ["participants"])).toEqual({ writer: { kind: "llm", name: "writer", prompt: "" } });
    expect(getIn(doc, ["ui", "participants"])).toEqual({ writer: { avatar: "robot" } });
    expect(getIn(doc, ["ui", "conversations", "chat", "nodes"])).toEqual({ writer: { x: 1, y: 2 } });
    expect(selection).toEqual({ kind: "participant", id: "writer" });
    // Named anywhere else, it may be a reference: not renamed until the document is a flow.
    const named = { ...cleared, conversations: { chat: { participants: ["llm-1"] } } };
    expect(renameProblem(named, "participants", "llm-1", "writer")).toMatch(/^The flow has problems/u);
    expect(renameEntry(named, "participants", "llm-1", "writer").doc).toBe(named);
    // A conversation's places move too.
    const lone: JsonObject = {
        ...cleared,
        agent: { name: "fresh" },
        ui: { conversations: { chat: { x: 0 } } },
    };
    const renamed = renameEntry({ ...lone, conversations: { chat: {} } }, "conversations", "chat", "talk");
    expect(getIn(renamed.doc, ["ui", "conversations"])).toEqual({ talk: { x: 0 } });
});

test("in a document that is not a flow yet, a template reading a conversation's result names it", () => {
    const reading: JsonObject = {
        schema: 1,
        id: "fresh",
        participants: { writer: { kind: "llm", name: "writer", prompt: "Build on {results.chat.text}" } },
        conversations: { chat: {} },
    };
    expect(parseFlow(reading).ok).toBe(false);
    expect(renameProblem(reading, "conversations", "chat", "talk")).toMatch(/^The flow has problems/u);
    expect(renameEntry(reading, "conversations", "chat", "talk").doc).toBe(reading);
    // Another conversation's result does not name this one.
    const other: JsonObject = {
        ...reading,
        participants: { writer: { kind: "llm", name: "writer", prompt: "Build on {results.chatter}" } },
    };
    expect(renameProblem(other, "conversations", "chat", "talk")).toBeUndefined();
});
