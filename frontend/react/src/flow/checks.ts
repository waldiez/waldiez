/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The checks a JSON Schema cannot make: that a flow's parts refer to each
 * other. A port of the Python loader's `waldiez/flow/checks.py`, with its
 * messages, in its order, so the editor says what the loader would. The two
 * run the same cases (`tests/checks/cases.json`), so they cannot drift.
 *
 * A flow is checked after its shape (`parseFlow`): every problem is collected,
 * each at the JSON pointer of where it is, errors and warnings alike.
 */
import { schemaProblem, valueProblems } from "./jsonschema";
import { Reach } from "./names";
import { quoted, type Problem } from "./problems";
import { own, sequence } from "./rules";
import { scheduleProblems } from "./schedule";
import { refProblems, slowParts } from "./schemas";
import { bare } from "./text";
import { topicProblems } from "./topics";
import type {
    AllAny,
    Condition,
    Conversation,
    Flow,
    Id,
    JsonObject,
    LlmParticipant,
    Not,
    Participant,
    Target,
} from "./types";
import { callsOf, schemasOf, transitionsOf } from "./walk";

/** The conditions that look at one turn, not at other conditions. */
type Leaf = Exclude<Condition, AllAny | Not>;

/** Every problem in ``flow`` that its shape does not say, errors and warnings. */
export function checkFlow(flow: Flow): Problem[] {
    return new Checker(flow).run();
}

class Checker {
    private readonly problems: Problem[] = [];
    private readonly reach: Reach;

    constructor(private readonly flow: Flow) {
        this.reach = new Reach(flow);
    }

    run(): Problem[] {
        for (const [pid, part] of Object.entries(this.flow.participants)) {
            this.checkParticipant(pid, part);
        }
        for (const [cid, conv] of Object.entries(this.flow.conversations)) {
            this.checkConversation(cid, conv);
        }
        this.checkCycles();
        this.checkSequence();
        this.checkModels();
        this.checkSchedule();
        this.problems.push(...topicProblems(this.flow.agent));
        this.checkSchemas();
        this.problems.push(...this.reach.templateProblems());
        this.checkUnused();
        return this.problems;
    }

    private error(pointer: string, message: string): void {
        this.problems.push({ pointer, message, severity: "error" });
    }

    private warn(pointer: string, message: string): void {
        this.problems.push({ pointer, message, severity: "warning" });
    }

    // ── references ───────────────────────────────────────────────────────────

    /** An error at ``at`` unless ``ref`` (when given) is a key of ``among``. */
    private need(at: string, ref: Id | undefined, among: object | undefined, what: string): void {
        if (ref !== undefined && (among === undefined || !Object.hasOwn(among, ref))) {
            this.error(at, `no ${what} ${quoted(ref)}`);
        }
    }

    /** An error at ``at`` unless ``pid`` (when given) is in the conversation. */
    private member(at: string, pid: Id | undefined, members: ReadonlySet<Id>): void {
        if (pid !== undefined && !members.has(pid)) {
            this.error(at, `${quoted(pid)} is not a participant of this conversation`);
        }
    }

    private checkParticipant(pid: Id, part: Participant): void {
        const at = `/participants/${pid}`;
        if (part.kind === "llm") {
            this.checkLlm(at, part);
        } else if (part.kind === "function") {
            this.checkFunction(at, part.tool);
        }
        if ((part.kind === "llm" || part.kind === "human") && part.handoffs !== undefined) {
            (part.handoffs.to ?? []).forEach((to, i) => {
                const here = `${at}/handoffs/to/${String(i)}`;
                if (to === pid) {
                    this.error(here, "a participant cannot hand off to itself");
                } else {
                    this.need(here, to, this.flow.participants, "participant");
                    this.warnApart(here, pid, to);
                }
            });
        }
    }

    /** A warning for a handoff to one who is in none of the conversations ``pid`` takes part in. */
    private warnApart(at: string, pid: Id, to: Id): void {
        const shared = Object.values(this.flow.conversations)
            .map(conv => conv.participants)
            .filter(members => members.includes(pid));
        const there = Object.hasOwn(this.flow.participants, to);
        if (there && shared.length > 0 && !shared.some(members => members.includes(to))) {
            this.warn(at, `never offered: ${quoted(to)} is in no conversation with ${quoted(pid)}`);
        }
    }

    private checkLlm(at: string, part: LlmParticipant): void {
        const prompt = typeof part.prompt === "string" ? part.prompt : part.prompt.join("");
        if (prompt.trim() === "") {
            this.warn(`${at}/prompt`, "an empty prompt: the model is told nothing of its part");
        }
        this.need(`${at}/model`, part.model, this.flow.models, "model");
        (part.tools ?? []).forEach((tool, i) => {
            this.need(`${at}/tools/${String(i)}`, tool, this.flow.tools, "tool");
        });
        if (part.response_schema !== undefined && part.handoffs !== undefined) {
            // A turn that hands off or finishes need not reply, so it may have no object.
            this.error(
                `${at}/handoffs`,
                "a participant with a response_schema does not hand off or finish;" +
                    " route on its reply with transitions (context_equals) instead",
            );
        }
    }

    private checkFunction(at: string, toolId: Id): void {
        this.need(`${at}/tool`, toolId, this.flow.tools, "tool");
        const tool = own(this.flow.tools, toolId);
        if (tool?.kind === "mcp" && tool.include?.length !== 1) {
            this.error(
                `${at}/tool`,
                `${quoted(toolId)} is an MCP server: a function participant calls one tool,` +
                    " so its include names exactly one",
            );
        }
    }

    private checkConversation(cid: Id, conv: Conversation): void {
        const at = `/conversations/${cid}`;
        const members = new Set(conv.participants);
        conv.participants.forEach((pid, i) => {
            this.need(`${at}/participants/${String(i)}`, pid, this.flow.participants, "participant");
        });
        this.member(`${at}/start/speaker`, conv.start.speaker, members);
        const seen = new Set<Id>();
        transitionsOf(conv).forEach((tr, i) => {
            const here = `${at}/routing/transitions/${String(i)}`;
            if (seen.has(tr.id)) {
                this.error(`${here}/id`, `transition id ${quoted(tr.id)} is used twice`);
            }
            seen.add(tr.id);
            this.checkCondition(`${here}/when`, tr.when, conv, members);
            this.checkTarget(`${here}/then`, tr.then, members);
        });
        if (conv.routing?.default !== undefined) {
            this.checkTarget(`${at}/routing/default`, conv.routing.default, members);
        }
        if (conv.result?.from === "participant") {
            this.member(`${at}/result/participant`, conv.result.participant, members);
        }
        this.need(`${at}/result/summary/model`, conv.result?.summary?.model, this.flow.models, "model");
    }

    private checkCondition(at: string, cond: Condition, conv: Conversation, members: ReadonlySet<Id>): void {
        if ("of" in cond) {
            cond.of.forEach((sub, i) => {
                this.checkCondition(`${at}/of/${String(i)}`, sub, conv, members);
            });
        } else if (cond.kind === "not") {
            this.checkCondition(`${at}/condition`, cond.condition, conv, members);
        } else {
            this.checkLeaf(at, cond, conv, members);
        }
    }

    /** A condition that looks at one turn, not at other conditions. */
    private checkLeaf(at: string, cond: Leaf, conv: Conversation, members: ReadonlySet<Id>): void {
        switch (cond.kind) {
            case "from":
                this.member(`${at}/participant`, cond.participant, members);
                break;
            case "tool_called":
                this.need(`${at}/tool`, cond.tool, this.flow.tools, "tool");
                break;
            case "context_equals": {
                const message = this.reach.contextProblem(conv, cond.key.split("."));
                if (message !== undefined) {
                    this.error(`${at}/key`, `context ${quoted(cond.key)}: ${message}`);
                }
                break;
            }
            case "text_equals":
                if (bare(cond.text) === "") {
                    this.error(
                        `${at}/text`,
                        "only whitespace and punctuation, which text_equals leaves out: it would" +
                            " hold only on a turn that says nothing",
                    );
                }
                break;
            case "always":
            case "text_contains":
                break;
        }
    }

    private checkTarget(at: string, tgt: Target, members: ReadonlySet<Id>): void {
        if (tgt.kind === "participant") {
            this.member(`${at}/participant`, tgt.participant, members);
        } else if (tgt.kind === "choose") {
            tgt.among.forEach((pid, i) => {
                this.member(`${at}/among/${String(i)}`, pid, members);
            });
            if ("model" in tgt.by) {
                this.need(`${at}/by/model`, tgt.by.model, this.flow.models, "model");
            } else if ("participant" in tgt.by) {
                this.need(`${at}/by/participant`, tgt.by.participant, this.flow.participants, "participant");
            }
        } else if (tgt.kind === "conversation") {
            this.need(`${at}/conversation`, tgt.conversation, this.flow.conversations, "conversation");
            if (tgt.return_to !== undefined) {
                this.checkTarget(`${at}/return_to`, tgt.return_to, members);
            }
        }
    }

    private checkCycles(): void {
        // A call to a conversation that is not there calls nothing on (said where it is named).
        const calls = new Map(
            Object.entries(this.flow.conversations).map(([cid, conv]) => [
                cid,
                [...new Set(callsOf(conv).map(c => c.conversation))].sort(),
            ]),
        );
        const done = new Set<Id>();
        for (const cid of calls.keys()) {
            if (done.has(cid)) {
                continue;
            }
            // Each conversation is explored once, so each cycle is found once.
            for (const [caller, cycle] of cycles(cid, calls, [cid], done)) {
                this.error(
                    `/conversations/${caller}/routing`,
                    `sub-conversations call each other in a cycle: ${cycle.join(" → ")}`,
                );
            }
        }
    }

    private checkSequence(): void {
        const seen = new Set<Id>();
        sequence(this.flow.agent).forEach((cid, i) => {
            const at = i === 0 ? "/agent/entry" : `/agent/then/${String(i - 1)}`;
            if (seen.has(cid)) {
                this.error(at, `${quoted(cid)} is already in the sequence; each conversation runs once`);
            } else {
                this.need(at, cid, this.flow.conversations, "conversation");
                const calling = Object.entries(this.flow.conversations)
                    .filter(([, conv]) => callsOf(conv).some(call => call.conversation === cid))
                    .map(([caller]) => quoted(caller));
                if (calling.length > 0) {
                    this.warn(at, `runs twice: called by ${calling.join(", ")}, and in the sequence`);
                }
            }
            seen.add(cid);
        });
    }

    // ── models, the schedule and embedded schemas ────────────────────────────

    private checkModels(): void {
        for (const [mid, model] of Object.entries(this.flow.models ?? {})) {
            if (model.provider === "system" && model.model !== undefined) {
                this.warn(
                    `/models/${mid}/model`,
                    "ignored: the system provider runs whatever model wactorz is configured with",
                );
            }
        }
    }

    /** The schedule itself, and the input each of its runs is given. */
    private checkSchedule(): void {
        const agent = this.flow.agent;
        if (agent.schedule === undefined) {
            if (agent.schedule_input !== undefined) {
                this.warn("/agent/schedule_input", "ignored: the agent has no schedule");
            }
            return;
        }
        this.problems.push(...scheduleProblems("/agent/schedule", agent.schedule));
        // A schema that is not one is said where it is (`checkSchemas`).
        if (agent.input_schema === undefined || !isSound(agent.input_schema)) {
            return;
        }
        const given = agent.schedule_input ?? {};
        const at = agent.schedule_input === undefined ? "/agent/schedule" : "/agent/schedule_input";
        if (slowParts(agent.input_schema).next().done !== true) {
            // A flow is checked as it is opened, whoever wrote it: that may not go on for ever.
            this.warn(
                at,
                "not checked against input_schema, which can take time without bound to match:" +
                    " a run whose input breaks it is refused as it starts",
            );
            return;
        }
        const errors = valueProblems(agent.input_schema, given);
        if (errors.length > 0) {
            this.error(at, `a scheduled run's input breaks input_schema: ${errors.join("; ")}`);
        }
    }

    private checkSchemas(): void {
        for (const [at, schema] of schemasOf(this.flow)) {
            const problem = schemaProblem(schema);
            if (problem !== undefined) {
                this.error(at, `not a valid JSON Schema: ${problem}`);
                continue;
            }
            for (const [where, why] of refProblems(schema)) {
                this.error(at + where, why);
            }
        }
    }

    // ── what is never used ───────────────────────────────────────────────────

    private checkUnused(): void {
        const reachable = new Set(sequence(this.flow.agent));
        const frontier = [...reachable];
        for (let cid = frontier.pop(); cid !== undefined; cid = frontier.pop()) {
            const conv = own(this.flow.conversations, cid);
            for (const call of conv === undefined ? [] : callsOf(conv)) {
                if (!reachable.has(call.conversation)) {
                    reachable.add(call.conversation);
                    frontier.push(call.conversation);
                }
            }
        }
        for (const cid of Object.keys(this.flow.conversations)) {
            if (!reachable.has(cid)) {
                this.warn(`/conversations/${cid}`, "never runs: not in the sequence nor called");
            }
        }
        for (const pid of Object.keys(this.flow.participants)) {
            if (this.reach.conversationsOf(pid).length === 0) {
                this.warn(`/participants/${pid}`, "takes part in no conversation");
            }
        }
    }
}

/**
 * Each cycle reachable from ``cid`` along ``trail``: the conversation whose call
 * closes it, and the ids around it.
 */
function* cycles(
    cid: Id,
    calls: ReadonlyMap<Id, readonly Id[]>,
    trail: readonly Id[],
    done: Set<Id>,
): Generator<[Id, Id[]]> {
    for (const callee of calls.get(cid) ?? []) {
        if (trail.includes(callee)) {
            yield [cid, [...trail.slice(trail.indexOf(callee)), callee]];
        } else if (!done.has(callee)) {
            yield* cycles(callee, calls, [...trail, callee], done);
        }
    }
    done.add(cid);
}

/** Whether a value can be matched against `schema`: a valid one, which refers to nothing else. */
function isSound(schema: JsonObject): boolean {
    return schemaProblem(schema) === undefined && refProblems(schema).length === 0;
}
