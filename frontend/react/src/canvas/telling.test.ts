/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { Conversation, Flow, Participant } from "../flow";
import { duration, frameFacts, participantFacts } from "./telling";

const FLOW = {
    agent: { name: "a", entry: "desk" },
    participants: { writer: { kind: "llm", name: "Writer", prompt: "" } },
    tools: {
        a: { kind: "module", ref: "m:a" },
        b: { kind: "module", ref: "m:b" },
        kb: { kind: "mcp", url: "http://kb" },
        named: { kind: "mcp", server: "kb" },
        started: { kind: "mcp", command: ["kb"] },
        search: { kind: "registered", name: "search" },
    },
} as unknown as Flow;

const facts = (participant: object): string[] => participantFacts(FLOW, participant as Participant);

test("a wait is said as a person says it", () => {
    expect([45, 300, 3600, 5400, 89].map(duration)).toEqual(["45 s", "5 min", "1 h", "1 h 30 min", "1 min"]);
});

test("a participant's tools: module ones counted, the others by id with how an MCP server is reached", () => {
    expect(facts({ kind: "llm", tools: ["a", "b", "kb", "named", "started", "search", "gone"] })).toEqual([
        "2 module tools",
        "kb · mcp url",
        "named · mcp server",
        "started · mcp command",
        "search",
        "gone",
    ]);
    expect(facts({ kind: "llm", tools: ["a"] })).toEqual(["1 module tool"]);
    expect(facts({ kind: "llm" })).toEqual([]);
});

test("a human's options and wait, a function's tool, an agent's actor and wait", () => {
    expect(facts({ kind: "human", options: ["approve", "reject"], timeout_s: 3600 })).toEqual([
        "approve / reject",
        "1 h",
    ]);
    expect(facts({ kind: "human", options: [] })).toEqual([]);
    expect(facts({ kind: "human" })).toEqual([]);
    expect(facts({ kind: "function", tool: "a" })).toEqual(["calls a"]);
    expect(facts({ kind: "agent", actor: "monitor" })).toEqual(["asks monitor"]);
    expect(facts({ kind: "agent", actor: "monitor", timeout_s: 30 })).toEqual(["asks monitor", "30 s"]);
});

test("a frame: where a run meets it, its time limit, what it gives back", () => {
    const at = (conversation: object, cid = "desk", inSequence = true): string[] =>
        frameFacts(FLOW, cid, conversation as Conversation, inSequence);
    expect(at({ timeout_s: 7200 })).toEqual(["entry", "within 2 h", "gives its last turn"]);
    expect(at({ result: { from: "last" } }, "next")).toEqual(["gives its last turn"]);
    expect(at({ result: { from: "participant", participant: "writer" } }, "aside", false)).toEqual([
        "called only",
        "gives Writer's last turn",
    ]);
    expect(at({ result: { from: "participant", participant: "gone" } }, "next")).toEqual([
        "gives gone's last turn",
    ]);
    expect(at({ result: { from: "participant" } }, "next")).toEqual(["gives a participant's last turn"]);
    expect(at({ result: { from: "summary" } }, "next")).toEqual(["gives a summary"]);
});
