/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow as a graph to draw: what each node and edge of the canvas stands for.
 *
 * Pure, and the only place that reads a flow's routing for the canvas, so the
 * components only draw what is here. Each conversation is a frame; a
 * participant is drawn once in every frame it takes part in. Ids a file names
 * but does not define are left out rather than drawn: the loader is what says
 * a file is wrong.
 *
 * | Format | Drawn as |
 * | --- | --- |
 * | conversation | a frame, with its start stop, its end stop and its router |
 * | `start` | an edge from the start stop to the first speaker |
 * | transition | an edge from its `from` participants (else the router) to its target |
 * | `terminate` | an edge to the end stop, marked when it is a failure |
 * | `choose` | a router node, with dashed edges to its candidates |
 * | `conversation` target | an edge into the other conversation's frame, and its `return_to` out of it |
 * | `round_robin`, `stay`, `initiator` | a chip on the frame, since they are no one place |
 * | `handoffs.to` | dotted edges between participants; `finish` a flag |
 * | `agent.then` | an edge from each conversation of the sequence to the next |
 */
import type { Avatar, ChooseBy, Condition, Conversation, Flow, From, Id, Participant, Target } from "../flow";
import { maxTurns, modelFor, own, sequence } from "../flow";

/** A participant in one conversation's frame. */
export interface ParticipantNode {
    readonly type: "participant";
    readonly id: string;
    readonly frame: string;
    readonly conversation: Id;
    readonly participant: Id;
    readonly data: Participant;
    readonly avatar?: Avatar;
    readonly canFinish: boolean;
    /** The model it talks to, as its chip says it: `system`, or the flow's id for the model. */
    readonly model?: string;
    /** Its place in the frame, from 0. */
    readonly index: number;
}

/** A conversation's frame. */
export interface FrameNode {
    readonly type: "frame";
    readonly id: string;
    readonly conversation: Id;
    readonly data: Conversation;
    readonly title: string;
    readonly maxTurns: number;
    /** Its place in the agent's sequence, from 1, or undefined for one run only as a sub-conversation. */
    readonly step?: number;
    /** What happens when no transition is taken, or after them, when it is no one node. */
    readonly chips: readonly string[];
    /** How many participants it holds, which sizes it. */
    readonly width: number;
}

/** Where a conversation starts or ends. */
export interface StopNode {
    readonly type: "start" | "end";
    readonly id: string;
    readonly frame: string;
}

/** A frame's router: where transitions without a `from`, and the default, leave from. */
export interface RouterNode {
    readonly type: "router";
    readonly id: string;
    readonly frame: string;
}

/** Someone or something choosing the next speaker. */
export interface ChooseNode {
    readonly type: "choose";
    readonly id: string;
    readonly frame: string;
    readonly by: string;
    readonly prompt?: string;
    /** Its place among its frame's choices, from 0. */
    readonly index: number;
}

export type GraphNode = ParticipantNode | FrameNode | StopNode | RouterNode | ChooseNode;
/** A node drawn inside a frame. */
export type FramedNode = Exclude<GraphNode, FrameNode>;

/** What an edge stands for. */
export type EdgeKind = "start" | "transition" | "default" | "candidate" | "return" | "handoff" | "sequence";

export interface GraphEdge {
    readonly id: string;
    readonly kind: EdgeKind;
    readonly source: string;
    readonly target: string;
    readonly label?: string;
    /** The edge ends the conversation as a failure. */
    readonly failure?: boolean;
    /** The transition's priority, when it has one other than 0. */
    readonly priority?: number;
}

export interface Graph {
    readonly nodes: readonly GraphNode[];
    readonly edges: readonly GraphEdge[];
}

// ── ids ───────────────────────────────────────────────────────────────────────

/** The id of a conversation's frame. */
export function frameId(conversation: Id): string {
    return `frame:${conversation}`;
}

/** The id of a participant's node in one conversation's frame. */
export function participantId(conversation: Id, participant: Id): string {
    return `participant:${conversation}:${participant}`;
}

const startId = (conversation: Id): string => `start:${conversation}`;
const endId = (conversation: Id): string => `end:${conversation}`;
const routerId = (conversation: Id): string => `router:${conversation}`;

// ── the graph ─────────────────────────────────────────────────────────────────

/** The graph of ``flow``. */
export function flowGraph(flow: Flow): Graph {
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];
    for (const [cid, conversation] of drawOrder(flow)) {
        const drawn = frame(flow, cid, conversation);
        nodes.push(...drawn.nodes);
        edges.push(...drawn.edges);
    }
    const steps = sequence(flow.agent).filter(cid => own(flow.conversations, cid) !== undefined);
    let before: Id | undefined;
    for (const cid of steps) {
        if (before !== undefined) {
            const id = `sequence:${before}:${cid}`;
            edges.push({
                id,
                kind: "sequence",
                source: frameId(before),
                target: frameId(cid),
                label: "then",
            });
        }
        before = cid;
    }
    return { nodes, edges };
}

/** The agent's sequence first, in order, then the conversations run only from others. */
function drawOrder(flow: Flow): (readonly [Id, Conversation])[] {
    const order = [...new Set([...sequence(flow.agent), ...Object.keys(flow.conversations)])];
    return order.flatMap(cid => {
        const conversation = own(flow.conversations, cid);
        return conversation === undefined ? [] : [[cid, conversation] as const];
    });
}

/** One conversation: its frame, what is in it, and every edge that leaves from it. */
function frame(flow: Flow, cid: Id, conversation: Conversation): Graph {
    const members = conversation.participants.flatMap(pid => {
        const data = own(flow.participants, pid);
        return data === undefined ? [] : [[pid, data] as const];
    });
    const inFrame = new Set(members.map(([pid]) => pid));
    const steps = sequence(flow.agent);
    const step = steps.indexOf(cid);
    const chips: string[] = [];
    const nodes: GraphNode[] = [];
    const edges: GraphEdge[] = [];
    const choices: ChooseNode[] = [];
    const id = frameId(cid);
    const at = (pid: Id): string | undefined => (inFrame.has(pid) ? participantId(cid, pid) : undefined);

    members.forEach(([pid, data], index) => {
        const avatar = own(flow.ui?.nodes, pid)?.avatar;
        const handoffs = data.kind === "llm" || data.kind === "human" ? data.handoffs : undefined;
        nodes.push({
            type: "participant",
            id: participantId(cid, pid),
            frame: id,
            conversation: cid,
            participant: pid,
            data,
            ...(avatar === undefined ? {} : { avatar }),
            canFinish: handoffs?.finish === true,
            ...(data.kind === "llm" ? { model: modelLabel(flow, data.model) } : {}),
            index,
        });
        for (const to of handoffs?.to ?? []) {
            const target = at(to);
            if (target !== undefined) {
                edges.push({
                    id: `handoff:${cid}:${pid}:${to}`,
                    kind: "handoff",
                    source: participantId(cid, pid),
                    target,
                });
            }
        }
    });

    const first = at(conversation.start.speaker);
    if (first !== undefined) {
        edges.push({
            id: `start:${cid}`,
            kind: "start",
            source: startId(cid),
            target: first,
            label: "start",
        });
    }

    /** The edges from ``sources`` to ``target``, and what they need drawn. */
    const route = (
        key: string,
        kind: "transition" | "default" | "return",
        sources: readonly string[],
        target: Target,
        label: string | undefined,
        priority: number,
    ): void => {
        const extra = {
            ...(label === undefined ? {} : { label }),
            ...(priority === 0 ? {} : { priority }),
        };
        const to = (dest: string, more: Partial<GraphEdge> = {}): void => {
            for (const source of sources) {
                edges.push({ id: `${key}:${source}`, kind, source, target: dest, ...extra, ...more });
            }
        };
        switch (target.kind) {
            case "participant": {
                const dest = at(target.participant);
                if (dest !== undefined) {
                    to(dest);
                }
                return;
            }
            case "terminate":
                to(endId(cid), target.outcome === "failure" ? { failure: true } : {});
                return;
            case "choose": {
                const choice: ChooseNode = {
                    type: "choose",
                    id: `choose:${key}`,
                    frame: id,
                    by: describeBy(flow, target.by),
                    ...(target.prompt === undefined ? {} : { prompt: target.prompt }),
                    index: choices.length,
                };
                choices.push(choice);
                to(choice.id);
                for (const candidate of target.among) {
                    const dest = at(candidate);
                    if (dest !== undefined) {
                        edges.push({
                            id: `${choice.id}:${candidate}`,
                            kind: "candidate",
                            source: choice.id,
                            target: dest,
                        });
                    }
                }
                return;
            }
            case "conversation": {
                if (own(flow.conversations, target.conversation) === undefined) {
                    return;
                }
                to(frameId(target.conversation));
                if (target.return_to !== undefined) {
                    const back = `${key}:return`;
                    route(back, "return", [frameId(target.conversation)], target.return_to, "back", 0);
                }
                return;
            }
            case "round_robin":
            case "stay":
            case "initiator":
                chips.push(
                    label === undefined ? RELATIVE[target.kind] : `${label}: ${RELATIVE[target.kind]}`,
                );
                return;
        }
    };

    (conversation.routing?.transitions ?? []).forEach(transition => {
        const { sources, rest } = split(transition.when);
        const from = sources.flatMap(pid => at(pid) ?? []);
        const label = rest === undefined ? undefined : describe(flow, rest);
        const key = `transition:${cid}:${transition.id}`;
        route(
            key,
            "transition",
            from.length > 0 ? from : [routerId(cid)],
            transition.then,
            label,
            transition.priority ?? 0,
        );
    });
    const fallback = conversation.routing?.default;
    if (fallback !== undefined) {
        route(`default:${cid}`, "default", [routerId(cid)], fallback, "then", 0);
    }

    const head: GraphNode[] = [
        {
            type: "frame",
            id,
            conversation: cid,
            data: conversation,
            title: conversation.name ?? cid,
            maxTurns: maxTurns(conversation),
            ...(step === -1 ? {} : { step: step + 1 }),
            chips,
            width: members.length,
        },
        { type: "start", id: startId(cid), frame: id },
    ];
    // The router and the end stop are drawn only when an edge leaves from or reaches them.
    if (edges.some(e => e.source === routerId(cid))) {
        head.push({ type: "router", id: routerId(cid), frame: id });
    }
    if (edges.some(e => e.target === endId(cid))) {
        head.push({ type: "end", id: endId(cid), frame: id });
    }
    return { nodes: [...head, ...nodes, ...choices], edges };
}

// ── describing routing ────────────────────────────────────────────────────────

const RELATIVE: Readonly<Record<"round_robin" | "stay" | "initiator", string>> = {
    round_robin: "round robin",
    stay: "same speaker",
    initiator: "first speaker",
};

/**
 * The participants a condition is about (the edges leave from them), and the
 * rest of it (what the edge is labelled with). `from` names one; `any` of
 * `from`s names several; in an `all`, the one part that names participants
 * does, and the other parts are the rest.
 */
export function split(condition: Condition): { sources: readonly Id[]; rest?: Condition } {
    const named = sourcesOf(condition);
    if (named !== undefined) {
        return { sources: named };
    }
    if (condition.kind === "all") {
        const parts = condition.of.map(part => ({ part, sources: sourcesOf(part) }));
        const index = parts.findIndex(p => p.sources !== undefined);
        const sources = parts[index]?.sources;
        if (sources !== undefined) {
            const others = condition.of.filter((_, i) => i !== index);
            const [only, ...more] = others;
            if (only === undefined) {
                return { sources };
            }
            return { sources, rest: more.length === 0 ? only : { kind: "all", of: others } };
        }
    }
    return { sources: [], rest: condition };
}

/** The participants of a `from`, or of an `any` made only of `from`s. */
function sourcesOf(condition: Condition): readonly Id[] | undefined {
    if (condition.kind === "from") {
        return [condition.participant];
    }
    const of: readonly Condition[] = condition.kind === "any" ? condition.of : [];
    if (of.length > 0 && of.every(isFrom)) {
        return of.map(part => part.participant);
    }
    return undefined;
}

function isFrom(condition: Condition): condition is From {
    return condition.kind === "from";
}

/** A condition in a few words, for an edge's label. */
export function describe(flow: Flow, condition: Condition): string {
    switch (condition.kind) {
        case "always":
            return "always";
        case "from":
            return `after ${nameOf(flow, condition.participant)}`;
        case "tool_called":
            return `called ${condition.tool}`;
        case "context_equals":
            return `${condition.key} = ${JSON.stringify(condition.value)}`;
        case "text_contains":
            return `says “${condition.text}”`;
        case "all":
        case "any": {
            const joined = condition.of
                .map(part => describe(flow, part))
                .join(condition.kind === "all" ? " and " : " or ");
            return condition.of.length > 1 ? `(${joined})` : joined;
        }
        case "not":
            return `not ${describe(flow, condition.condition)}`;
    }
}

/** Who chooses, in a few words. */
function describeBy(flow: Flow, by: ChooseBy): string {
    if ("model" in by) {
        return `model ${by.model}`;
    }
    if ("participant" in by) {
        return nameOf(flow, by.participant);
    }
    return "random";
}

/** How a participant's model is named on its chip. */
function modelLabel(flow: Flow, ref: Id | undefined): string {
    const found = modelFor(flow, ref);
    if (found === undefined) {
        return ref ?? "system";
    }
    const [id, model] = found;
    return model.provider === "system" ? "system" : id;
}

function nameOf(flow: Flow, pid: Id): string {
    return own(flow.participants, pid)?.name ?? pid;
}
