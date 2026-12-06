/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the flow runner refuses that an export accepts: a port of
 * `waldiez/flow/data_path.py`, with its messages in its order, judged by a
 * `DataPathPolicy` as `waldiez/flow/policy.py` holds one. The editor cannot
 * know a deployment's settings, so it judges by the flow runner's defaults
 * unless its host says otherwise. Not ported: packages (whether one is
 * installed where the flow runner runs is not known here) and the topics the
 * flow agent refuses (`waldiez/agent/binding.py`).
 */
import { escape } from "./templates";
import type { Problem } from "./problems";
import { quoted } from "./problems";
import { maxTurns, modelFor, sequence } from "./rules";
import type { Conversation, Flow, Id, JsonValue, Model, Schedule } from "./types";
import { callsOf, schemasOf, targetsOf } from "./walk";

/** How a flow runner judges the flows it is handed (`DataPathPolicy` in Python; null: any). */
export interface DataPathPolicy {
    /** The actors an `agent` participant may ask; null: any but wactorz's own. */
    readonly actor_allowlist: readonly string[] | null;
    /** The models other than the system's a run may call, `provider` or `provider:model`; null: any. */
    readonly model_allowlist: readonly string[] | null;
    /** The most turns one conversation may take. */
    readonly max_turns: number;
    /** How deep sub-conversations may nest below a conversation of the sequence. */
    readonly max_depth: number;
    /** The most turns a run may take. */
    readonly max_run_turns: number;
    /** The most runs at once. */
    readonly max_concurrency: number;
    /** The fewest seconds between two scheduled runs; null: no floor. */
    readonly min_schedule_s: number | null;
}

/** A flow runner's settings when its deployment sets none: the strict defaults. */
export const DEFAULT_POLICY: DataPathPolicy = {
    actor_allowlist: [],
    model_allowlist: [],
    max_turns: 25,
    max_depth: 3,
    max_run_turns: 250,
    max_concurrency: 4,
    min_schedule_s: 300,
};

/** The agents wactorz keeps for itself, which a flow never reaches (`WACTORZ_OWN_ACTORS`). */
export const WACTORZ_OWN_ACTORS: readonly string[] = [
    "main",
    "monitor",
    "installer",
    "home-assistant-agent",
    "anomaly-detector",
    "code-agent",
    "catalog",
];

/** What keeps ``flow`` off the data path, as errors at where each is. */
export function refusals(flow: Flow, policy: DataPathPolicy = DEFAULT_POLICY): Problem[] {
    return [
        ...toolRefusals(flow),
        ...actorRefusals(flow, policy),
        ...modelRefusals(flow, policy),
        ...regexRefusals(flow),
        ...capRefusals(flow, policy),
    ].map(([pointer, message]) => ({ pointer, message, severity: "error" }));
}

type Refusal = readonly [string, string];

function* toolRefusals(flow: Flow): Generator<Refusal> {
    for (const [tid, tool] of Object.entries(flow.tools ?? {})) {
        if (tool.kind === "module") {
            yield [`/tools/${tid}`, "a module tool is code: export only, refused by the flow runner"];
        } else if (tool.kind === "mcp" && tool.command !== undefined) {
            yield [
                `/tools/${tid}/command`,
                "an MCP server started by command is a program: export only;" +
                    " name a server the deployment lists instead",
            ];
        } else if (tool.kind === "mcp" && tool.url !== undefined) {
            yield [
                `/tools/${tid}/url`,
                "an MCP server by url is export only: the flow runner reaches only servers" +
                    " the deployment names; name one instead",
            ];
        }
    }
}

function* actorRefusals(flow: Flow, policy: DataPathPolicy): Generator<Refusal> {
    for (const [pid, part] of Object.entries(flow.participants)) {
        if (part.kind !== "agent") {
            continue;
        }
        const at = `/participants/${pid}/actor`;
        if (WACTORZ_OWN_ACTORS.includes(part.actor)) {
            yield [at, `${quoted(part.actor)} is one of wactorz's own actors`];
        } else if (policy.actor_allowlist !== null && !policy.actor_allowlist.includes(part.actor)) {
            yield [
                at,
                `${quoted(part.actor)} is not in this flow runner's allowlist` +
                    " (the deployment sets which actors a flow may ask)",
            ];
        }
    }
}

/** Every model reference a run can follow, by pointer (`Flow.model_refs`; undefined: the default). */
function modelRefs(flow: Flow): (Id | undefined)[] {
    const refs: (Id | undefined)[] = Object.values(flow.participants).flatMap(p =>
        p.kind === "llm" ? [p.model] : [],
    );
    for (const conv of Object.values(flow.conversations)) {
        for (const [, tgt] of targetsOf(conv)) {
            if (tgt.kind === "choose" && "model" in tgt.by) {
                refs.push(tgt.by.model);
            }
        }
        const summary = conv.result?.summary;
        if (summary !== undefined) {
            refs.push(summary.model);
        }
    }
    return refs;
}

function* modelRefusals(flow: Flow, policy: DataPathPolicy): Generator<Refusal> {
    const allowed = policy.model_allowlist;
    if (allowed === null) {
        return;
    }
    const called = new Map<Id, Model>();
    for (const ref of modelRefs(flow)) {
        const found = modelFor(flow, ref);
        if (found !== undefined) {
            called.set(found[0], found[1]);
        }
    }
    for (const [mid, model] of called) {
        if (model.provider === "system" || allowed.includes(model.provider)) {
            continue;
        }
        // The format names a model for every provider but the system.
        const name = model.model ?? "";
        if (!allowed.includes(`${model.provider}:${name}`)) {
            yield [
                `/models/${mid}`,
                `${model.provider} model ${quoted(name)} is not in this flow runner's` +
                    " model allowlist (the deployment sets which models other than the" +
                    " system's a flow may call)",
            ];
        }
    }
}

function* regexRefusals(flow: Flow): Generator<Refusal> {
    for (const [at, schema] of schemasOf(flow)) {
        for (const where of regexes(schema, at)) {
            yield [
                where,
                "a regex can take time without bound to match: export only, refused by the flow runner",
            ];
        }
    }
}

const REGEX_KEYWORDS: ReadonlySet<string> = new Set(["pattern", "patternProperties"]);
const NAMED_SUBSCHEMAS: ReadonlySet<string> = new Set([
    "$defs",
    "definitions",
    "dependentSchemas",
    "patternProperties",
    "properties",
]);
const DATA: ReadonlySet<string> = new Set(["const", "default", "enum", "examples"]);

/**
 * Where in ``schema`` (found at ``at``) a regex keyword is. Every value is
 * walked as one may be a schema (a `$ref` may point anywhere), except data
 * and the names a keyword such as `properties` maps from.
 */
export function* regexes(schema: JsonValue, at: string): Generator<string> {
    if (Array.isArray(schema)) {
        for (const [i, item] of (schema as readonly JsonValue[]).entries()) {
            yield* regexes(item, `${at}/${String(i)}`);
        }
    } else if (isObject(schema)) {
        for (const [key, value] of Object.entries(schema)) {
            yield* keywordRegexes(key, value, `${at}/${escape(key)}`);
        }
    }
}

function* keywordRegexes(key: string, value: JsonValue, here: string): Generator<string> {
    if (REGEX_KEYWORDS.has(key)) {
        yield here;
    }
    if (DATA.has(key)) {
        return;
    }
    if (NAMED_SUBSCHEMAS.has(key) && isObject(value)) {
        for (const [name, sub] of Object.entries(value)) {
            yield* regexes(sub, `${here}/${escape(name)}`);
        }
    } else {
        yield* regexes(value, here);
    }
}

function isObject(value: JsonValue): value is Readonly<Record<string, JsonValue>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

/**
 * A measure of each conversation, from what it calls (`worst_turns`, `nesting`).
 * The loader refuses calls in a cycle; the editor may hold one, which counts as nothing.
 */
function measured(
    flow: Flow,
    measure: (conv: Conversation, below: readonly number[]) => number,
): Map<Id, number> {
    const found = new Map<Id, number>();
    const open = new Set<Id>();
    const of = (cid: Id): number => {
        const known = found.get(cid);
        const conv = flow.conversations[cid];
        if (known !== undefined || conv === undefined || open.has(cid)) {
            return known ?? 0;
        }
        open.add(cid);
        const value = measure(
            conv,
            callsOf(conv).map(call => of(call.conversation)),
        );
        open.delete(cid);
        found.set(cid, value);
        return value;
    };
    for (const cid of Object.keys(flow.conversations)) {
        of(cid);
    }
    return found;
}

/** The most turns each conversation can take, its sub-conversations' included. */
export function worstTurns(flow: Flow): Map<Id, number> {
    return measured(flow, (conv, below) => maxTurns(conv) * (1 + below.reduce((sum, n) => sum + n, 0)));
}

/** How many levels of sub-conversation each conversation can start below it. */
export function nesting(flow: Flow): Map<Id, number> {
    return measured(flow, (_conv, below) => (below.length === 0 ? 0 : 1 + Math.max(...below)));
}

function* capRefusals(flow: Flow, policy: DataPathPolicy): Generator<Refusal> {
    for (const [cid, conv] of Object.entries(flow.conversations)) {
        const cap = maxTurns(conv);
        if (cap > policy.max_turns) {
            yield [
                `/conversations/${cid}/max_turns`,
                `${String(cap)} turns, more than the ${String(policy.max_turns)} this flow runner allows`,
            ];
        }
    }
    const depths = nesting(flow);
    for (const [i, cid] of sequence(flow.agent).entries()) {
        const depth = depths.get(cid) ?? 0;
        if (depth > policy.max_depth) {
            yield [
                i === 0 ? "/agent/entry" : `/agent/then/${String(i - 1)}`,
                `sub-conversations nest ${String(depth)} deep below ${quoted(cid)},` +
                    ` more than the ${String(policy.max_depth)} this flow runner allows`,
            ];
        }
    }
    yield* runTurnRefusals(flow, policy);
    const concurrency = flow.agent.concurrency ?? 1;
    if (concurrency > policy.max_concurrency) {
        yield [
            "/agent/concurrency",
            `${String(concurrency)} runs at once,` +
                ` more than the ${String(policy.max_concurrency)} this flow runner allows`,
        ];
    }
    yield* scheduleRefusals(flow, policy);
}

function* runTurnRefusals(flow: Flow, policy: DataPathPolicy): Generator<Refusal> {
    const cap = flow.agent.max_run_turns;
    if (cap !== undefined) {
        if (cap > policy.max_run_turns) {
            yield [
                "/agent/max_run_turns",
                `${String(cap)} turns a run, more than the ${String(policy.max_run_turns)} this flow runner allows`,
            ];
        }
        return;
    }
    const worst = worstTurns(flow);
    const total = sequence(flow.agent).reduce((sum, cid) => sum + (worst.get(cid) ?? 0), 0);
    if (total > policy.max_run_turns) {
        yield [
            "/agent",
            `a run can take ${String(total)} turns with its sub-conversations,` +
                ` more than the ${String(policy.max_run_turns)} this flow runner allows`,
        ];
    }
}

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const DAY_S = 86_400;

/** The fewest seconds between two runs of ``schedule`` (`shortest_gap_s`); undefined for a cron. */
export function shortestGap(schedule: Schedule): number | undefined {
    switch (schedule.type) {
        case "interval":
            return schedule.seconds;
        case "daily":
            return DAY_S;
        case "weekly": {
            const days = [...new Set(schedule.days.map(d => DAYS.indexOf(d)))].sort((a, b) => a - b);
            // Days from the run day before (the last, for the first) to each: 1 to 7, a single day a week.
            let before = Math.max(...days);
            const gaps = days.map(day => {
                const gap = ((day - before - 1 + 7) % 7) + 1;
                before = day;
                return gap;
            });
            return Math.min(...gaps) * DAY_S;
        }
        case "once":
            return Number.POSITIVE_INFINITY;
        case "cron":
            return undefined;
    }
}

function* scheduleRefusals(flow: Flow, policy: DataPathPolicy): Generator<Refusal> {
    const schedule = flow.agent.schedule;
    if (schedule === undefined) {
        return;
    }
    if (schedule.type === "cron") {
        yield [
            "/agent/schedule",
            "a cron schedule is export only: its rate is not known without reading it;" +
                " use interval, daily, weekly or once",
        ];
        return;
    }
    const gap = shortestGap(schedule);
    const floor = policy.min_schedule_s;
    if (floor !== null && gap !== undefined && gap < floor) {
        yield [
            "/agent/schedule",
            `a run every ${general(gap)}s, more often than the every ${general(floor)}s this flow runner allows`,
        ];
    }
}

/**
 * A number as Python's `format(x, "g")` writes it: six significant digits, no
 * trailing zeros, an exponent below 1e-4 or from 1e6. (A tie at the sixth
 * digit rounds up here and to even there; seconds are whole in practice.)
 */
export function general(x: number): string {
    const [mantissa = "", power = "0"] = x.toExponential(5).split("e");
    const exponent = Number(power);
    if (exponent >= -4 && exponent < 6) {
        return trimmed(x.toPrecision(6));
    }
    const sign = exponent < 0 ? "-" : "+";
    return `${trimmed(mantissa)}e${sign}${String(Math.abs(exponent)).padStart(2, "0")}`;
}

function trimmed(digits: string): string {
    return digits.includes(".") ? digits.replace(/\.?0+$/, "") : digits;
}
