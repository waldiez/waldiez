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
 * | `round_robin` default | a dashed edge from each participant to the next, the last back to the first |
 * | `round_robin` otherwise, `stay`, `initiator` | a chip on the frame, since they are no one place |
 * | `handoffs.to` | dotted edges between participants; `finish` a flag |
 * | `agent.then` | an edge from each conversation of the sequence to the next |
 * | `agent.subscribes`, `schedule`, `publishes` | the binding's nodes and edges (`binding.ts`) |
 */
import type {
    Avatar,
    ChooseBy,
    Condition,
    Conversation,
    Flow,
    From,
    Handoffs,
    Id,
    Participant,
    Target,
} from "../flow";
import { maxTurns, modelFor, own, sequence } from "../flow";
import { bindingOf, type BindingNode } from "./binding";
import { frameFacts, participantFacts } from "./telling";

export type { BindingNode, PublishNode, TriggerNode } from "./binding";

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
    /** What its card says of it beyond name, kind and model (`telling.ts`): tools, options, wait… */
    readonly facts: readonly string[];
    /** Its turn in a conversation that takes turns in order (round robin), from 1. */
    readonly turn?: number;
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
    /** What its header says of it beyond name and turns (`telling.ts`): entry, time limit, result. */
    readonly facts: readonly string[];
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

export type GraphNode = ParticipantNode | FrameNode | StopNode | RouterNode | ChooseNode | BindingNode;
/** A node drawn inside a frame. */
export type FramedNode = Exclude<GraphNode, FrameNode | BindingNode>;

/** Whether ``node`` is drawn inside a frame. */
export function isFramed(node: GraphNode): node is FramedNode {
    return "frame" in node;
}

/** What an edge stands for: `binding` joins the flow agent's binding to wactorz to the sequence. */
export type EdgeKind =
    "start" | "transition" | "default" | "turn" | "candidate" | "return" | "handoff" | "sequence" | "binding";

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
    /** The conversation whose routing (or start, or handoffs) the edge draws; none for the sequence. */
    readonly conversation?: Id;
    /** The id of the transition the edge draws, when it draws one (not the default target). */
    readonly transition?: Id;
    /** The participant whose handoff the edge draws. */
    readonly participant?: Id;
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
    const binding = bindingOf(flow.agent, steps.map(frameId));
    nodes.push(...binding.nodes);
    edges.push(...binding.edges.map(edge => ({ ...edge, kind: "binding" as const })));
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
    const drawing: Drawing = {
        flow,
        cid,
        id: frameId(cid),
        inFrame: new Set(members.map(([pid]) => pid)),
        nodes: [],
        edges: [],
        choices: [],
        chips: [],
    };
    members.forEach(([pid, data], index) => {
        drawParticipant(drawing, pid, data, index);
    });
    const first = at(drawing, conversation.start.speaker);
    if (first !== undefined) {
        drawing.edges.push({
            id: `start:${cid}`,
            kind: "start",
            source: startId(cid),
            target: first,
            label: "start",
            conversation: cid,
        });
    }
    for (const transition of conversation.routing?.transitions ?? []) {
        const { sources, rest } = split(transition.when);
        const from = sources.flatMap(pid => at(drawing, pid) ?? []);
        const leg: Leg = {
            key: `transition:${cid}:${transition.id}`,
            kind: "transition",
            sources: from.length > 0 ? from : [routerId(cid)],
            label: rest === undefined ? undefined : describe(flow, rest),
            priority: transition.priority ?? 0,
            transition: transition.id,
        };
        route(drawing, leg, transition.then);
    }
    const fallback = conversation.routing?.default;
    if (fallback !== undefined) {
        const leg: Leg = {
            key: `default:${cid}`,
            kind: "default",
            sources: [routerId(cid)],
            label: "then",
            priority: 0,
        };
        route(drawing, leg, fallback);
    }
    const { nodes, edges, choices } = drawing;
    return { nodes: [...frameHead(drawing, conversation, members.length), ...nodes, ...choices], edges };
}

/** A conversation being drawn: what it is, and what has been drawn of it so far. */
interface Drawing {
    readonly flow: Flow;
    readonly cid: Id;
    /** The frame's node id. */
    readonly id: string;
    /** The participants drawn in the frame; an edge to anyone else is not drawn. */
    readonly inFrame: ReadonlySet<Id>;
    readonly nodes: GraphNode[];
    readonly edges: GraphEdge[];
    readonly choices: ChooseNode[];
    /** What the frame's header says of routing that has no edge (round robin…). */
    readonly chips: string[];
}

/** The edges one routing entry draws: what they are keyed by, and where they leave from. */
interface Leg {
    readonly key: string;
    readonly kind: "transition" | "default" | "return";
    readonly sources: readonly string[];
    readonly label: string | undefined;
    readonly priority: number;
    /** The transition it draws, when it is one (or the way back from one). */
    readonly transition?: Id;
}

/** A participant's node id in the frame, or undefined when it is not in it. */
function at(drawing: Drawing, pid: Id): string | undefined {
    return drawing.inFrame.has(pid) ? participantId(drawing.cid, pid) : undefined;
}

function drawParticipant(drawing: Drawing, pid: Id, data: Participant, index: number): void {
    const { flow, cid } = drawing;
    const avatar = own(flow.ui?.participants, pid)?.avatar;
    const handoffs = handoffsOf(data);
    drawing.nodes.push({
        type: "participant",
        id: participantId(cid, pid),
        frame: drawing.id,
        conversation: cid,
        participant: pid,
        data,
        ...(avatar === undefined ? {} : { avatar }),
        canFinish: handoffs?.finish === true,
        ...(data.kind === "llm" ? { model: modelLabel(flow, data.model) } : {}),
        index,
        facts: participantFacts(flow, data),
        ...turnIn(flow, cid, index),
    });
    drawHandoffs(drawing, pid, handoffs?.to ?? []);
}

/** The turn of the participant at ``index``, from 1, when ``cid`` takes turns in order. */
function turnIn(flow: Flow, cid: Id, index: number): { turn?: number } {
    return own(flow.conversations, cid)?.routing?.default?.kind === "round_robin" ? { turn: index + 1 } : {};
}

/** The handoffs a participant may make: only `llm` and `human` ones make any. */
function handoffsOf(data: Participant): Handoffs | undefined {
    return data.kind === "llm" || data.kind === "human" ? data.handoffs : undefined;
}

/** An edge from ``pid`` to each participant it may hand off to in the frame. */
function drawHandoffs(drawing: Drawing, pid: Id, to: readonly Id[]): void {
    const { cid } = drawing;
    for (const other of to) {
        const target = at(drawing, other);
        if (target !== undefined) {
            const source = participantId(cid, pid);
            drawing.edges.push({
                id: `handoff:${cid}:${pid}:${other}`,
                kind: "handoff",
                source,
                target,
                conversation: cid,
                participant: pid,
            });
        }
    }
}

/** The edges of ``leg`` to ``target``, and what they need drawn. */
function route(drawing: Drawing, leg: Leg, target: Target): void {
    switch (target.kind) {
        case "participant":
            connect(drawing, leg, at(drawing, target.participant));
            return;
        case "terminate":
            connect(drawing, leg, endId(drawing.cid), target.outcome === "failure" ? { failure: true } : {});
            return;
        case "choose":
            routeChoice(drawing, leg, target);
            return;
        case "conversation":
            routeCall(drawing, leg, target);
            return;
        case "round_robin":
        case "stay":
        case "initiator":
            routeRelative(drawing, leg, target.kind);
            return;
    }
}

/** Round robin by default is a ring of edges (`takeTurns`); the rest are no one place, so a chip says them. */
function routeRelative(drawing: Drawing, leg: Leg, kind: keyof typeof RELATIVE): void {
    if (kind === "round_robin" && leg.kind === "default" && drawing.inFrame.size > 1) {
        takeTurns(drawing);
        return;
    }
    drawing.chips.push(leg.label === undefined ? RELATIVE[kind] : `${leg.label}: ${RELATIVE[kind]}`);
}

/** An edge from each participant to the next, the last back to the first, as the cards are numbered. */
function takeTurns(drawing: Drawing): void {
    const order = [...drawing.inFrame];
    let from: Id | undefined;
    // The first again at the end: the last speaker's turn passes back to it.
    for (const pid of [...order, ...order.slice(0, 1)]) {
        if (from !== undefined) {
            drawing.edges.push({
                id: `turn:${drawing.cid}:${from}`,
                kind: "turn",
                source: participantId(drawing.cid, from),
                target: participantId(drawing.cid, pid),
                conversation: drawing.cid,
            });
        }
        from = pid;
    }
}

/** An edge of ``leg`` from each of its sources to ``target``, when it is drawn. */
function connect(
    drawing: Drawing,
    leg: Leg,
    target: string | undefined,
    more: Partial<GraphEdge> = {},
): void {
    if (target === undefined) {
        return;
    }
    const extra = {
        ...(leg.label === undefined ? {} : { label: leg.label }),
        ...(leg.priority === 0 ? {} : { priority: leg.priority }),
        ...ownerOf(drawing, leg),
    };
    for (const source of leg.sources) {
        drawing.edges.push({ id: `${leg.key}:${source}`, kind: leg.kind, source, target, ...extra, ...more });
    }
}

/** What an edge of ``leg`` draws: the routing of this conversation, and which transition of it. */
function ownerOf(drawing: Drawing, leg: Leg): Pick<GraphEdge, "conversation" | "transition"> {
    return {
        conversation: drawing.cid,
        ...(leg.transition === undefined ? {} : { transition: leg.transition }),
    };
}

/** A choice: its node, the edges to it, and one to each candidate in the frame. */
function routeChoice(drawing: Drawing, leg: Leg, target: Extract<Target, { kind: "choose" }>): void {
    const choice: ChooseNode = {
        type: "choose",
        id: `choose:${leg.key}`,
        frame: drawing.id,
        by: describeBy(drawing.flow, target.by),
        ...(target.prompt === undefined ? {} : { prompt: target.prompt }),
        index: drawing.choices.length,
    };
    drawing.choices.push(choice);
    connect(drawing, leg, choice.id);
    for (const candidate of target.among) {
        const dest = at(drawing, candidate);
        if (dest !== undefined) {
            drawing.edges.push({
                id: `${choice.id}:${candidate}`,
                kind: "candidate",
                source: choice.id,
                target: dest,
                ...ownerOf(drawing, leg),
            });
        }
    }
}

/** A sub-conversation: an edge to its frame, and the way back when there is one. */
function routeCall(drawing: Drawing, leg: Leg, target: Extract<Target, { kind: "conversation" }>): void {
    if (own(drawing.flow.conversations, target.conversation) === undefined) {
        return;
    }
    const called = frameId(target.conversation);
    connect(drawing, leg, called);
    if (target.return_to !== undefined) {
        const back: Leg = {
            key: `${leg.key}:return`,
            kind: "return",
            sources: [called],
            label: "back",
            priority: 0,
            ...(leg.transition === undefined ? {} : { transition: leg.transition }),
        };
        route(drawing, back, target.return_to);
    }
}

/** The frame itself and its stops: the router and the end only when an edge needs them. */
function frameHead(drawing: Drawing, conversation: Conversation, width: number): GraphNode[] {
    const { cid, id, edges, flow } = drawing;
    const step = sequence(flow.agent).indexOf(cid);
    const head: GraphNode[] = [
        {
            type: "frame",
            id,
            conversation: cid,
            data: conversation,
            title: conversation.name ?? cid,
            maxTurns: maxTurns(conversation),
            ...(step === -1 ? {} : { step: step + 1 }),
            chips: drawing.chips,
            width,
            facts: frameFacts(flow, cid, conversation, step !== -1),
        },
        { type: "start", id: startId(cid), frame: id },
    ];
    if (edges.some(e => e.source === routerId(cid))) {
        head.push({ type: "router", id: routerId(cid), frame: id });
    }
    if (edges.some(e => e.target === endId(cid))) {
        head.push({ type: "end", id: endId(cid), frame: id });
    }
    return head;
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
        case "text_equals":
            return `says just “${condition.text}”`;
        case "all":
            return describeGroup(flow, condition.of, " and ");
        case "any":
            return describeGroup(flow, condition.of, " or ");
        case "not":
            return `not ${describe(flow, condition.condition)}`;
    }
}

/** The parts of an `all` or an `any`, joined; in brackets when there are several. */
function describeGroup(flow: Flow, parts: readonly Condition[], joiner: string): string {
    const joined = parts.map(part => describe(flow, part)).join(joiner);
    return parts.length > 1 ? `(${joined})` : joined;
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
