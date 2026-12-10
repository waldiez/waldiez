/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put, type Json } from "../../../testing/flows";
import { parseFlow, type Condition, type Flow } from "../flow";
import {
    describe as describeCondition,
    flowGraph,
    frameId,
    participantId,
    split,
    type GraphEdge,
} from "./graph";

function flowOf(data: Json): Flow {
    const parsed = parseFlow(data);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

function load(name: string, ...edits: [string, Json][]): Flow {
    const data = example(name);
    for (const [path, value] of edits) {
        put(data, path, value);
    }
    return flowOf(data);
}

function edge(edges: readonly GraphEdge[], id: string): GraphEdge | undefined {
    return edges.find(e => e.id === id);
}

describe("the review example", () => {
    const graph = flowGraph(load("review.waldiez"));

    test("one frame, its start, the end its transition reaches, and its two participants", () => {
        expect(graph.nodes.map(n => n.id)).toEqual([
            "frame:review",
            "start:review",
            "end:review",
            "participant:review:writer",
            "participant:review:critic",
            "agent:in",
            "agent:out",
        ]);
        const frame = graph.nodes[0];
        expect(frame).toMatchObject({ type: "frame", title: "review", maxTurns: 6, step: 1, width: 2 });
        expect(frame?.type === "frame" && frame.chips).toEqual([]); // round robin is drawn: see below
    });

    test("they take turns round robin: an edge from each to the next, the last back to the first", () => {
        const turns = graph.edges.filter(e => e.kind === "turn");
        expect(turns).toEqual([
            {
                id: "turn:review:writer",
                kind: "turn",
                source: participantId("review", "writer"),
                target: participantId("review", "critic"),
                conversation: "review",
            },
            {
                id: "turn:review:critic",
                kind: "turn",
                source: participantId("review", "critic"),
                target: participantId("review", "writer"),
                conversation: "review",
            },
        ]);
    });

    test("it starts with the writer and ends when the critic approves", () => {
        expect(edge(graph.edges, "start:review")).toEqual({
            id: "start:review",
            kind: "start",
            source: "start:review",
            target: participantId("review", "writer"),
            label: "start",
            conversation: "review",
        });
        expect(edge(graph.edges, "transition:review:approved:participant:review:critic")).toEqual({
            id: "transition:review:approved:participant:review:critic",
            kind: "transition",
            source: participantId("review", "critic"),
            target: "end:review",
            label: "says “APPROVED”",
            priority: 10,
            conversation: "review",
            transition: "approved",
        });
    });
});

test("round robin that is no ring of edges stays a chip: one participant, or a transition's target", () => {
    const alone = flowGraph(load("review.waldiez", ["conversations.review.participants", ["writer"]]));
    expect(alone.edges.filter(e => e.kind === "turn")).toEqual([]);
    expect(alone.nodes.find(n => n.type === "frame")).toMatchObject({ chips: ["then: round robin"] });
    const passed = flowGraph(
        load("review.waldiez", ["conversations.review.routing.transitions.0.then", { kind: "round_robin" }]),
    );
    expect(passed.nodes.find(n => n.type === "frame")).toMatchObject({
        chips: ["says “APPROVED”: round robin"],
    });
});

test("each edge of a frame says what it draws: a transition, the default, a handoff", () => {
    const support = flowGraph(load("support.waldiez"));
    const owners = new Set(
        support.edges.map(
            e => `${e.kind}|${e.conversation ?? ""}|${e.transition ?? ""}|${e.participant ?? ""}`,
        ),
    );
    expect(owners).toContain("handoff|desk||triage");
    expect(owners).toContain("candidate|desk||");
    expect(owners).toContain("transition|desk|outage-check|");
});

describe("the support example", () => {
    const flow = load("support.waldiez");
    const graph = flowGraph(flow);

    test("the sequence's frame first, then the sub-conversation, numbered only in the sequence", () => {
        const frames = graph.nodes.filter(n => n.type === "frame");
        expect(frames.map(f => [f.id, f.step])).toEqual([
            ["frame:desk", 1],
            ["frame:status-check", undefined],
        ]);
    });

    test("handoffs are dotted edges, and finish a flag", () => {
        const handoffs = graph.edges.filter(e => e.kind === "handoff").map(e => [e.source, e.target]);
        expect(handoffs).toContainEqual([participantId("desk", "triage"), participantId("desk", "billing")]);
        const billing = graph.nodes.find(n => n.id === participantId("desk", "billing"));
        expect(billing?.type === "participant" && billing.canFinish).toBe(true);
    });

    test("a choice is a node of its own, with its candidates", () => {
        const choose = graph.nodes.find(n => n.type === "choose");
        expect(choose).toMatchObject({ id: "choose:default:desk", by: "model fast", index: 0 });
        expect(edge(graph.edges, "default:desk:router:desk")?.target).toBe("choose:default:desk");
        const candidates = graph.edges.filter(e => e.kind === "candidate").map(e => e.target);
        expect(candidates).toEqual([participantId("desk", "billing"), participantId("desk", "tech")]);
    });

    test("a sub-conversation is an edge into its frame", () => {
        const into = edge(graph.edges, `transition:desk:outage-check:${participantId("desk", "tech")}`);
        expect(into).toMatchObject({ target: frameId("status-check"), label: "says “outage”", priority: 5 });
    });

    test("the flow's avatar for a participant is drawn", () => {
        const placed = load("support.waldiez", [
            "ui.participants",
            { billing: { avatar: { prop: "envelope" } } },
        ]);
        const billing = flowGraph(placed).nodes.find(n => n.id === participantId("desk", "billing"));
        expect(billing?.type === "participant" && billing.avatar).toEqual({ prop: "envelope" });
    });
});

describe("the incident example", () => {
    const graph = flowGraph(load("incident.waldiez"));

    test("an `any` of `from`s leaves from each of them", () => {
        const sources = graph.edges
            .filter(e => e.id.startsWith("transition:investigate:status-check:"))
            .map(e => e.source);
        expect(sources).toEqual([
            participantId("investigate", "network"),
            participantId("investigate", "storage"),
        ]);
    });

    test("a failure default is marked", () => {
        expect(edge(graph.edges, "default:investigate:router:investigate")).toMatchObject({
            target: "end:investigate",
            failure: true,
            label: "then",
        });
    });

    test("the sequence's frames are numbered in order", () => {
        const steps = graph.nodes.flatMap(n => (n.type === "frame" ? [[n.conversation, n.step]] : []));
        expect(steps.slice(0, 3)).toEqual([
            ["investigate", 1],
            ["rootcause", 2],
            ["postmortem", 3],
        ]);
    });
});

describe("models", () => {
    const named = (flow: Flow, pid: string): string | undefined => {
        const found = flowGraph(flow).nodes.find(n => n.type === "participant" && n.participant === pid);
        return found?.type === "participant" ? found.model : undefined;
    };

    test("the system's model is said as such, any other by the flow's id for it", () => {
        const support = load("support.waldiez");
        expect(named(support, "triage")).toBe("fast");
        expect(named(support, "billing")).toBe("system");
        expect(named(support, "supervisor")).toBeUndefined();
    });

    test("without a default model, a participant naming none talks to the system's", () => {
        const flow = load("review.waldiez", ["models", {}], ["participants.writer.model", "elsewhere"]);
        const data = example("review.waldiez");
        put(data, "models", {});
        put(data, "participants.writer", { kind: "llm", name: "writer", prompt: "p" });
        expect(named(flowOf(data), "writer")).toBe("system");
        expect(named(flow, "writer")).toBe("elsewhere");
    });
});

describe("routing details", () => {
    const base = (): Json => example("review.waldiez");

    test("a sub-conversation returns, and names it could not find draw nothing", () => {
        const data = base();
        put(data, "conversations.inner", {
            participants: ["critic", "constructor"],
            start: { speaker: "critic", message: "go" },
        });
        put(data, "conversations.review.participants", ["writer", "critic", "ghost"]);
        put(data, "conversations.review.routing.transitions", [
            {
                id: "nested",
                when: { kind: "always" },
                then: {
                    kind: "conversation",
                    conversation: "inner",
                    return_to: { kind: "participant", participant: "writer" },
                },
            },
            {
                id: "gone",
                when: { kind: "from", participant: "ghost" },
                then: { kind: "conversation", conversation: "nowhere" },
            },
            { id: "to-ghost", when: { kind: "always" }, then: { kind: "participant", participant: "ghost" } },
            { id: "stay", when: { kind: "from", participant: "writer" }, then: { kind: "stay" } },
            {
                id: "pick",
                when: { kind: "always" },
                then: {
                    kind: "choose",
                    among: ["critic", "ghost"],
                    by: { participant: "critic" },
                    prompt: "who?",
                },
            },
            {
                id: "dice",
                when: { kind: "always" },
                then: { kind: "choose", among: ["writer"], by: { random: true } },
            },
        ]);
        put(data, "conversations.review.routing.default", { kind: "initiator" });
        put(data, "conversations.review.start.speaker", "ghost");
        put(data, "participants.writer.handoffs", { to: ["critic", "ghost"] });
        put(data, "agent.entry", "review");
        const graph = flowGraph(flowOf(data));
        const ids = graph.edges.map(e => e.id);
        expect(ids).toContain("transition:review:nested:router:review");
        expect(edge(graph.edges, "transition:review:nested:return:frame:inner")).toMatchObject({
            kind: "return",
            source: frameId("inner"),
            target: participantId("review", "writer"),
            label: "back",
        });
        expect(
            ids.filter(id => id.includes("ghost") || id.includes("nowhere") || id.includes("gone")),
        ).toEqual([]);
        expect(ids).not.toContain("start:review");
        const frame = graph.nodes.find(n => n.id === frameId("review"));
        expect(frame?.type === "frame" && frame.chips).toEqual(["same speaker", "then: first speaker"]);
        const choices = graph.nodes.filter(n => n.type === "choose");
        expect(choices).toMatchObject([
            { by: "critic", prompt: "who?", index: 0 },
            { by: "random", index: 1 },
        ]);
        expect(graph.nodes.filter(n => n.type === "participant").map(n => n.id)).not.toContain(
            participantId("inner", "constructor"),
        );
    });

    test("a sequence naming a conversation the file lacks draws the ones it has", () => {
        const flow = load("review.waldiez", ["agent.then", ["nowhere"]]);
        expect(
            flowGraph(flow)
                .nodes.filter(n => n.type === "frame")
                .map(n => n.id),
        ).toEqual(["frame:review"]);
    });

    test("a human may hand off; function and agent participants never do", () => {
        const data = example("support.waldiez");
        put(data, "participants.supervisor.handoffs", { to: ["billing"], finish: true });
        const graph = flowGraph(flowOf(data));
        const supervisor = graph.nodes.find(n => n.id === participantId("desk", "supervisor"));
        expect(supervisor?.type === "participant" && supervisor.canFinish).toBe(true);
        const status = graph.nodes.find(n => n.id === participantId("status-check", "status"));
        expect(status?.type === "participant" && status.canFinish).toBe(false);
    });
});

describe("conditions", () => {
    const flow = load("review.waldiez");
    const from = (participant: string): Condition => ({ kind: "from", participant });
    const says: Condition = { kind: "text_contains", text: "ok" };

    test.each<[string, Condition, readonly string[], Condition | undefined]>([
        ["a from", from("writer"), ["writer"], undefined],
        [
            "an any of froms",
            { kind: "any", of: [from("writer"), from("critic")] },
            ["writer", "critic"],
            undefined,
        ],
        ["an all with a from", { kind: "all", of: [from("writer"), says] }, ["writer"], says],
        ["an all of only a from", { kind: "all", of: [from("writer")] }, ["writer"], undefined],
        [
            "an all with more",
            { kind: "all", of: [says, from("writer"), says] },
            ["writer"],
            { kind: "all", of: [says, says] },
        ],
        ["an all without a from", { kind: "all", of: [says] }, [], { kind: "all", of: [says] }],
        ["an empty any", { kind: "any", of: [] }, [], { kind: "any", of: [] }],
        [
            "a mixed any",
            { kind: "any", of: [from("writer"), says] },
            [],
            { kind: "any", of: [from("writer"), says] },
        ],
    ])("%s", (_what, condition, sources, rest) => {
        expect(split(condition)).toEqual(rest === undefined ? { sources } : { sources, rest });
    });

    test.each<[Condition, string]>([
        [{ kind: "always" }, "always"],
        [from("writer"), "after writer"],
        [from("nobody"), "after nobody"],
        [{ kind: "tool_called", tool: "search" }, "called search"],
        [{ kind: "context_equals", key: "a.b", value: true }, "a.b = true"],
        [says, "says “ok”"],
        [{ kind: "text_equals", text: "bye" }, "says just “bye”"],
        [{ kind: "all", of: [says, { kind: "always" }] }, "(says “ok” and always)"],
        [{ kind: "any", of: [says] }, "says “ok”"],
        [{ kind: "not", condition: says }, "not says “ok”"],
    ])("%j reads as %s", (condition, words) => {
        expect(describeCondition(flow, condition)).toBe(words);
    });
});

test("the way back from a call the default makes draws no transition", () => {
    const doc = example("support.waldiez");
    put(doc, "conversations.desk.routing.default", {
        kind: "conversation",
        conversation: "status-check",
        return_to: { kind: "participant", participant: "triage" },
    });
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    const back = flowGraph(parsed.flow).edges.filter(e => e.kind === "return");
    expect(back.map(e => [e.conversation, e.transition])).toEqual([["desk", undefined]]);
});
