/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The hand-written types against the format's JSON Schema.
 *
 * Each list below names every key of one type: `satisfies Record<keyof T, true>`
 * makes the compiler refuse a list that misses a key or adds one. Each test
 * then compares a list with the keys the schema allows in the same place, so a
 * key added to one side and not the other fails here.
 */
import schema from "../../../../waldiez/flow/schema/flow-1.json";
import type * as F from "./types";

type Keys<T> = Record<keyof T, true>;

/** A JSON Schema node, as far as these tests read one. */
interface Node {
    readonly properties?: Readonly<Record<string, unknown>>;
    readonly oneOf?: readonly Node[];
    readonly $ref?: string;
    readonly additionalProperties?: Node | boolean;
    readonly items?: Node;
}

const defs = schema.$defs as unknown as Readonly<Record<string, Node>>;

/** The node at a path of property names and `$ref`s, from a `$def` or the root. */
function at(start: Node, ...path: string[]): Node {
    let node = start;
    for (const step of path) {
        const next = node.properties?.[step] as Node | undefined;
        if (next === undefined) {
            throw new Error(`no ${step} in the schema`);
        }
        node = resolve(next);
    }
    return node;
}

function resolve(node: Node): Node {
    const ref = node.$ref?.replace("#/$defs/", "");
    return ref === undefined ? node : resolve(def(ref));
}

function def(name: string): Node {
    const found = defs[name];
    if (found === undefined) {
        throw new Error(`no $def ${name}`);
    }
    return found;
}

function names(node: Node): string[] {
    return Object.keys(node.properties ?? {}).sort();
}

/** A tagged union's keys for one `kind` (or other tag): the shared ones and its branch's. */
function branch(union: Node, kind: string, by = "kind"): string[] {
    const found = union.oneOf?.find(b => {
        const tag = b.properties?.[by] as { const?: string; enum?: readonly string[] } | undefined;
        return tag?.const === kind || (tag?.enum?.includes(kind) ?? false);
    });
    if (found === undefined) {
        throw new Error(`no branch ${kind}`);
    }
    return [...new Set([...names(union), ...names(found)])].sort();
}

function sorted(keys: object): string[] {
    return Object.keys(keys).sort();
}

const root = schema as unknown as Node;

test("the flow's own keys", () => {
    const flow = {
        schema: true,
        version: true,
        id: true,
        name: true,
        description: true,
        tags: true,
        createdAt: true,
        updatedAt: true,
        engine: true,
        models: true,
        tools: true,
        participants: true,
        conversations: true,
        agent: true,
        ui: true,
    } satisfies Keys<F.Flow>;
    expect(sorted(flow)).toEqual(names(root));
});

test("models", () => {
    const model = { provider: true, model: true, params: true } satisfies Keys<F.Model>;
    const params = { temperature: true, max_tokens: true } satisfies Keys<F.ModelParams>;
    expect(sorted(model)).toEqual(names(def("model")));
    expect(sorted(params)).toEqual(names(at(def("model"), "params")));
});

test("tools, by kind", () => {
    const tool = def("tool");
    const registered = { kind: true, name: true, description: true } satisfies Keys<F.RegisteredTool>;
    const module = {
        kind: true,
        ref: true,
        description: true,
        requires: true,
    } satisfies Keys<F.ModuleTool>;
    const mcp = {
        kind: true,
        description: true,
        url: true,
        server: true,
        command: true,
        env: true,
        include: true,
    } satisfies Keys<F.McpTool>;
    expect(sorted(registered)).toEqual(branch(tool, "registered"));
    expect(sorted(module)).toEqual(branch(tool, "module"));
    expect(sorted(mcp)).toEqual(branch(tool, "mcp"));
});

test("participants, by kind", () => {
    const participant = def("participant");
    const llm = {
        kind: true,
        name: true,
        description: true,
        prompt: true,
        model: true,
        tools: true,
        response_schema: true,
        handoffs: true,
        writes: true,
    } satisfies Keys<F.LlmParticipant>;
    const human = {
        kind: true,
        name: true,
        description: true,
        via: true,
        prompt: true,
        options: true,
        timeout_s: true,
        handoffs: true,
        writes: true,
    } satisfies Keys<F.HumanParticipant>;
    const fn = {
        kind: true,
        name: true,
        description: true,
        tool: true,
        args: true,
        writes: true,
    } satisfies Keys<F.FunctionParticipant>;
    const agent = {
        kind: true,
        name: true,
        description: true,
        actor: true,
        timeout_s: true,
        writes: true,
    } satisfies Keys<F.AgentParticipant>;
    const handoffs = { to: true, finish: true } satisfies Keys<F.Handoffs>;
    expect(sorted(llm)).toEqual(branch(participant, "llm"));
    expect(sorted(human)).toEqual(branch(participant, "human"));
    expect(sorted(fn)).toEqual(branch(participant, "function"));
    expect(sorted(agent)).toEqual(branch(participant, "agent"));
    expect(sorted(handoffs)).toEqual(names(def("handoffs")));
});

test("conditions, by kind", () => {
    const condition = def("condition");
    const cases: [string, object][] = [
        ["always", { kind: true } satisfies Keys<F.Always>],
        ["from", { kind: true, participant: true } satisfies Keys<F.From>],
        ["tool_called", { kind: true, tool: true } satisfies Keys<F.ToolCalled>],
        ["context_equals", { kind: true, key: true, value: true } satisfies Keys<F.ContextEquals>],
        ["text_contains", { kind: true, text: true, case_sensitive: true } satisfies Keys<F.TextContains>],
        ["text_equals", { kind: true, text: true, case_sensitive: true } satisfies Keys<F.TextEquals>],
        ["all", { kind: true, of: true } satisfies Keys<F.AllAny>],
        ["any", { kind: true, of: true } satisfies Keys<F.AllAny>],
        ["not", { kind: true, condition: true } satisfies Keys<F.Not>],
    ];
    for (const [kind, keys] of cases) {
        expect(sorted(keys), kind).toEqual(branch(condition, kind));
    }
});

test("targets, by kind", () => {
    const target = def("target");
    const conversation = {
        kind: true,
        conversation: true,
        message: true,
        return_to: true,
        writes: true,
    } satisfies Keys<F.ToConversation>;
    const cases: [string, object][] = [
        ["participant", { kind: true, participant: true } satisfies Keys<F.ToParticipant>],
        ["round_robin", { kind: true } satisfies Keys<F.Relative>],
        ["stay", { kind: true } satisfies Keys<F.Relative>],
        ["initiator", { kind: true } satisfies Keys<F.Relative>],
        ["terminate", { kind: true, reason: true, outcome: true } satisfies Keys<F.Terminate>],
        ["choose", { kind: true, among: true, by: true, prompt: true } satisfies Keys<F.Choose>],
        ["conversation", conversation],
    ];
    for (const [kind, keys] of cases) {
        expect(sorted(keys), kind).toEqual(branch(target, kind));
    }
    const by = (at(def("target").oneOf?.find(b => names(b).includes("among")) ?? {}, "by").oneOf ?? [])
        .map(names)
        .sort();
    expect(by).toEqual([["model"], ["participant"], ["random"]]);
});

test("conversations and their parts", () => {
    const conversation = {
        name: true,
        description: true,
        participants: true,
        start: true,
        routing: true,
        max_turns: true,
        max_turns_outcome: true,
        timeout_s: true,
        context: true,
        result: true,
    } satisfies Keys<F.Conversation>;
    const transition = {
        id: true,
        when: true,
        then: true,
        priority: true,
        set: true,
    } satisfies Keys<F.Transition>;
    const conv = def("conversation");
    expect(sorted(conversation)).toEqual(names(conv));
    expect(sorted(transition)).toEqual(names(def("transition")));
    expect(sorted({ speaker: true, message: true } satisfies Keys<F.Start>)).toEqual(
        names(at(conv, "start")),
    );
    expect(sorted({ transitions: true, default: true } satisfies Keys<F.Routing>)).toEqual(
        names(at(conv, "routing")),
    );
    expect(sorted({ from: true, participant: true, summary: true } satisfies Keys<F.Result>)).toEqual(
        names(at(conv, "result")),
    );
    expect(sorted({ model: true, prompt: true } satisfies Keys<F.Summary>)).toEqual(
        names(at(conv, "result", "summary")),
    );
});

test("the agent", () => {
    const agent = {
        name: true,
        description: true,
        subscribes: true,
        publishes: true,
        schedule: true,
        schedule_input: true,
        input_schema: true,
        output_schema: true,
        concurrency: true,
        max_run_turns: true,
        requires: true,
        entry: true,
        then: true,
        output: true,
        avatar: true,
    } satisfies Keys<F.Agent>;
    expect(sorted(agent)).toEqual(names(def("agent")));
    expect(sorted({ packages: true, ram_mb: true } satisfies Keys<F.Requires>)).toEqual(
        names(at(def("agent"), "requires")),
    );
});

test("schedules, by type", () => {
    const schedule = at(def("agent"), "schedule");
    const interval = { type: true, seconds: true } satisfies Keys<F.IntervalSchedule>;
    const daily = { type: true, at: true, tz: true } satisfies Keys<F.DailySchedule>;
    const weekly = { type: true, at: true, days: true, tz: true } satisfies Keys<F.WeeklySchedule>;
    const once = { type: true, at: true, tz: true } satisfies Keys<F.OnceSchedule>;
    const cron = { type: true, expr: true, tz: true } satisfies Keys<F.CronSchedule>;
    expect(sorted(interval)).toEqual(branch(schedule, "interval", "type"));
    expect(sorted(daily)).toEqual(branch(schedule, "daily", "type"));
    expect(sorted(weekly)).toEqual(branch(schedule, "weekly", "type"));
    expect(sorted(once)).toEqual(branch(schedule, "once", "type"));
    expect(sorted(cron)).toEqual(branch(schedule, "cron", "type"));
});

test("editor data", () => {
    const ui = def("ui");
    expect(sorted({ viewport: true, conversations: true, participants: true } satisfies Keys<F.Ui>)).toEqual(
        names(ui),
    );
    expect(sorted({ x: true, y: true, zoom: true } satisfies Keys<F.Viewport>)).toEqual(
        names(at(ui, "viewport")),
    );
    const frame = at(ui, "conversations").additionalProperties as Node;
    expect(sorted({ x: true, y: true, nodes: true } satisfies Keys<F.FramePlacement>)).toEqual(names(frame));
    const point = at(frame, "nodes").additionalProperties as Node;
    expect(sorted({ x: true, y: true } satisfies Keys<F.Point>)).toEqual(names(point));
    const look = at(ui, "participants").additionalProperties as Node;
    expect(sorted({ avatar: true, color: true } satisfies Keys<F.ParticipantLook>)).toEqual(names(look));
});
