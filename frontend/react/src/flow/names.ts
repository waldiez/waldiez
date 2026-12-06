/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The names a template reads, and the context keys a conversation holds: that
 * each is in reach where it is read (the template and context half of
 * `waldiez/flow/checks.py`, with the same messages in the same order).
 */
import { fieldProblem, resultFields, turnFields, type Fields } from "./fields";
import { quoted, type Problem } from "./problems";
import { known, lastOf, own, sequence } from "./rules";
import { leaves, placeholders } from "./templates";
import type { Conversation, Flow, Id, JsonValue, Participant, Target } from "./types";
import { callsOf, coordinatorsOf, transitionsOf } from "./walk";

/** The names a template may start with. */
export const ROOTS = ["input", "context", "last", "previous", "results", "result"] as const;

/** What a template can see where it is rendered. */
interface Scope {
    /** The conversation whose context and turns are in reach; undefined outside one. */
    readonly conversation: Id | undefined;
    /** Whether a turn has been taken (``{last.*}``). */
    readonly last: boolean;
    /** Whether this is the flow's output (``{result}``). */
    readonly result?: boolean;
}

/** For each context key a conversation can hold, the fields known for each of its writers. */
type Writers = Map<string, Fields[]>;

type Judge = (rest: readonly string[], scope: Scope) => string | undefined;

const UNWRITTEN =
    "nothing in this conversation writes this key" +
    " (its initial context, a participant's writes, a transition's set," +
    " or a conversation target's writes)";

/** What the templates and context keys of one flow can reach. */
export class Reach {
    private placesOf: Map<Id, Set<number>> | undefined;
    private readonly judges: Readonly<Record<string, Judge>> = {
        input: rest => this.inputProblem(rest),
        context: (rest, scope) => this.contextNameProblem(rest, scope),
        last: lastProblem,
        previous: (rest, scope) => this.previousProblem(rest, scope),
        results: (rest, scope) => this.resultsProblem(rest, scope),
        result: (rest, scope) => this.resultProblem(rest, scope),
    };

    constructor(private readonly flow: Flow) {}

    // ── templates ────────────────────────────────────────────────────────────

    /** Every template name out of reach where it is, and the openers' `{last.*}`. */
    templateProblems(): Problem[] {
        const found: Problem[] = [];
        for (const [cid, conv] of Object.entries(this.flow.conversations)) {
            for (const [at, text, last] of conversationTexts(cid, conv)) {
                found.push(...this.textProblems(at, text, { conversation: cid, last }));
            }
        }
        for (const [pid, part] of Object.entries(this.flow.participants)) {
            found.push(...this.participantProblems(pid, part));
        }
        for (const [at, text] of leaves(this.flow.agent.output ?? { result: "{result}" }, "/agent/output")) {
            found.push(
                ...this.textProblems(at, text, { conversation: undefined, last: false, result: true }),
            );
        }
        return found;
    }

    private participantProblems(pid: Id, part: Participant): Problem[] {
        const found: Problem[] = [];
        const texts = participantTexts(pid, part);
        for (const cid of this.conversationsOf(pid)) {
            const opens = this.flow.conversations[cid]?.start.speaker === pid;
            for (const [at, text] of texts) {
                found.push(...this.textProblems(at, text, { conversation: cid, last: true }, cid));
                if (opens) {
                    found.push(...openingWarnings(at, text, pid, cid));
                }
            }
        }
        return found;
    }

    /**
     * What would be said of ``text`` as participant ``pid``'s prompt: checked in
     * each conversation it speaks in, as `templateProblems` checks its own.
     */
    promptProblems(pid: Id, text: string): Problem[] {
        return this.participantProblems(pid, { kind: "human", name: pid, prompt: text });
    }

    /**
     * What would be said of ``text`` written in conversation ``cid``'s own
     * routing: before any turn (its start message), or after one (a target's).
     */
    conversationTextProblems(cid: Id, text: string, turnTaken: boolean): Problem[] {
        return this.textProblems("", text, { conversation: cid, last: turnTaken });
    }

    /** Each context key something in ``conv`` writes, with the fields known for what it writes. */
    contextKeys(conv: Conversation): [string, Fields][] {
        return this.writesIn(conv);
    }

    private textProblems(at: string, text: string, scope: Scope, where?: Id): Problem[] {
        const suffix = where === undefined ? "" : ` (in conversation ${quoted(where)})`;
        const found: Problem[] = [];
        for (const parts of placeholders(text)) {
            const [root = "", ...rest] = parts;
            const judge = own(this.judges, root);
            const message =
                judge === undefined ? `unknown name; templates know ${ROOTS.join(", ")}` : judge(rest, scope);
            if (message !== undefined) {
                found.push({
                    pointer: at,
                    message: `{${parts.join(".")}}: ${message}${suffix}`,
                    severity: "error",
                });
            }
        }
        return found;
    }

    private inputProblem(rest: readonly string[]): string | undefined {
        const props = this.flow.agent.input_schema?.["properties"];
        const [first] = rest;
        if (first !== undefined && isObject(props) && !Object.hasOwn(props, first)) {
            return `agent.input_schema has no property ${quoted(first)}`;
        }
        return undefined;
    }

    private contextNameProblem(rest: readonly string[], scope: Scope): string | undefined {
        const conv =
            scope.conversation === undefined ? undefined : own(this.flow.conversations, scope.conversation);
        if (conv === undefined) {
            return "context is only in reach inside a conversation";
        }
        return rest.length > 0 ? this.contextProblem(conv, rest) : undefined;
    }

    private previousProblem(rest: readonly string[], scope: Scope): string | undefined {
        if (rest[0] !== "result") {
            return "use {previous.result}";
        }
        const order = sequence(this.flow.agent);
        const runsAt =
            scope.conversation === undefined ? new Set([order.length]) : this.placesOf_(scope.conversation);
        if (runsAt.has(0)) {
            return "the entry conversation has no previous result";
        }
        const before = [...new Set(order.filter((_cid, i) => runsAt.has(i + 1)))].sort();
        for (const cid of before) {
            const problem = fieldProblem(
                `the result of ${quoted(cid)}`,
                rest.slice(1),
                resultFields(this.flow, cid),
            );
            if (problem !== undefined) {
                return problem;
            }
        }
        return undefined;
    }

    private resultsProblem(rest: readonly string[], scope: Scope): string | undefined {
        const [cid] = rest;
        if (cid === undefined) {
            return "use {results.<conversation>}";
        }
        const order = sequence(this.flow.agent);
        if (!order.includes(cid)) {
            return `${quoted(cid)} is not a conversation in agent.entry / agent.then`;
        }
        const here = scope.conversation;
        if (here !== undefined) {
            const runsAt = this.placesOf_(here);
            if (runsAt.size > 0 && order.indexOf(cid) >= Math.min(...runsAt)) {
                return `${quoted(cid)} has not run yet when ${quoted(here)} runs`;
            }
        }
        return fieldProblem(`the result of ${quoted(cid)}`, rest.slice(1), resultFields(this.flow, cid));
    }

    private resultProblem(rest: readonly string[], scope: Scope): string | undefined {
        if (scope.result !== true) {
            return "{result} is the flow's result, only in agent.output";
        }
        const last = lastOf(this.flow.agent);
        return fieldProblem(`the flow's result (of ${quoted(last)})`, rest, resultFields(this.flow, last));
    }

    /** The places in the sequence ``cid`` can run under. */
    private placesOf_(cid: Id): ReadonlySet<number> {
        this.placesOf ??= places(this.flow);
        return known(this.placesOf, cid);
    }

    // ── context ──────────────────────────────────────────────────────────────

    /** What is wrong with reading the context path ``parts`` in ``conv``. */
    contextProblem(conv: Conversation, parts: readonly string[]): string | undefined {
        const [key = "", ...rest] = parts;
        const writers = this.contextWriters(conv).get(key);
        if (writers === undefined) {
            return UNWRITTEN;
        }
        const [first] = rest;
        if (
            first !== undefined &&
            !writers.includes(undefined) &&
            !writers.some(f => f?.has(first) === true)
        ) {
            return `nothing that writes ${quoted(key)} has a field ${quoted(first)}`;
        }
        return undefined;
    }

    private contextWriters(conv: Conversation): Writers {
        const writers: Writers = new Map();
        for (const [key, fields] of this.writesIn(conv)) {
            writers.set(key, [...(writers.get(key) ?? []), fields]);
        }
        return writers;
    }

    /** Each key something in ``conv`` writes, with the fields known for what it writes. */
    private writesIn(conv: Conversation): [string, Fields][] {
        return [
            ...Object.entries(conv.context ?? {}).map(([key, value]): [string, Fields] => [
                key,
                new Set(isObject(value) ? Object.keys(value) : []),
            ]),
            ...conv.participants.flatMap((pid): [string, Fields][] => {
                const part = own(this.flow.participants, pid);
                return part?.writes === undefined ? [] : [[part.writes, turnFields(part)]];
            }),
            ...transitionsOf(conv).flatMap(tr =>
                Object.keys(tr.set ?? {}).map((key): [string, Fields] => [key, undefined]),
            ),
            ...callsOf(conv).flatMap((call): [string, Fields][] =>
                call.writes === undefined ? [] : [[call.writes, resultFields(this.flow, call.conversation)]],
            ),
        ];
    }

    /** The conversations a participant speaks in, or picks the speaker for. */
    conversationsOf(pid: Id): Id[] {
        return Object.entries(this.flow.conversations)
            .filter(([, conv]) => conv.participants.includes(pid) || coordinatorsOf(conv).has(pid))
            .map(([cid]) => cid);
    }
}

function lastProblem(rest: readonly string[], scope: Scope): string | undefined {
    if (!scope.last) {
        return "no turn has been taken here yet";
    }
    return rest.length === 1 && (rest[0] === "text" || rest[0] === "speaker")
        ? undefined
        : "use {last.text} or {last.speaker}";
}

/**
 * Warn of ``{last.*}`` in the prompt of the participant who opens ``cid``: in
 * reach on its later turns, but on the first no turn has been taken.
 */
function openingWarnings(at: string, text: string, pid: Id, cid: Id): Problem[] {
    return placeholders(text)
        .filter(parts => parts[0] === "last")
        .map(parts => ({
            pointer: at,
            message: `{${parts.join(".")}}: empty on ${pid}'s first turn, which opens conversation ${quoted(cid)}`,
            severity: "warning",
        }));
}

/**
 * For each conversation, the places in the sequence it can run under: a
 * conversation of the sequence at its own, a sub-conversation at every place
 * of every conversation that calls it, however deep.
 */
function places(flow: Flow): Map<Id, Set<number>> {
    const order = sequence(flow.agent);
    const runs = Object.entries(flow.conversations).map(
        ([cid, conv]) => [cid, conv, new Set(order.flatMap((c, i) => (c === cid ? [i] : [])))] as const,
    );
    const found = new Map(runs.map(([cid, , at]) => [cid, at]));
    let changed = true;
    while (changed) {
        changed = false;
        for (const [, conv, mine] of runs) {
            for (const call of callsOf(conv)) {
                const theirs = found.get(call.conversation);
                if (theirs !== undefined && [...mine].some(i => !theirs.has(i))) {
                    mine.forEach(i => theirs.add(i));
                    changed = true;
                }
            }
        }
    }
    return found;
}

/** Every template a conversation holds: pointer, text, whether a turn was taken. */
function conversationTexts(cid: Id, conv: Conversation): [string, string, boolean][] {
    const at = `/conversations/${cid}`;
    const found: [string, string, boolean][] = [[`${at}/start/message`, conv.start.message, false]];
    transitionsOf(conv).forEach((tr, i) => {
        const here = `${at}/routing/transitions/${String(i)}`;
        for (const [ptr, text] of [
            ...leaves(tr.set ?? {}, `${here}/set`),
            ...targetTexts(tr.then, `${here}/then`),
        ]) {
            found.push([ptr, text, true]);
        }
    });
    if (conv.routing?.default !== undefined) {
        for (const [ptr, text] of targetTexts(conv.routing.default, `${at}/routing/default`)) {
            found.push([ptr, text, true]);
        }
    }
    const prompt = conv.result?.summary?.prompt;
    if (prompt !== undefined) {
        found.push([`${at}/result/summary/prompt`, prompt, true]);
    }
    return found;
}

function targetTexts(tgt: Target, at: string): [string, string][] {
    if (tgt.kind === "choose") {
        return tgt.prompt === undefined ? [] : [[`${at}/prompt`, tgt.prompt]];
    }
    if (tgt.kind !== "conversation") {
        return [];
    }
    return [
        ...(tgt.message === undefined ? [] : [[`${at}/message`, tgt.message] as [string, string]]),
        ...(tgt.return_to === undefined ? [] : targetTexts(tgt.return_to, `${at}/return_to`)),
    ];
}

function participantTexts(pid: Id, part: Participant): [string, string][] {
    const at = `/participants/${pid}`;
    if (part.kind === "llm") {
        return leaves(part.prompt, `${at}/prompt`);
    }
    if (part.kind === "human") {
        return part.prompt === undefined ? [] : [[`${at}/prompt`, part.prompt]];
    }
    if (part.kind === "function") {
        return leaves(part.args ?? { text: "{last.text}" }, `${at}/args`);
    }
    return [];
}

function isObject(value: JsonValue | undefined): value is Readonly<Record<string, JsonValue>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
