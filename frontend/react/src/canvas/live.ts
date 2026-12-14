/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run laid over a flow's graph: who is speaking, which conversation is on,
 * how far each has got, and how they ended.
 */
import type { Id, Outcome } from "../flow";
import type { Mood } from "../avatars";
import { lastTurn, type Run, type RunOutcome, type RunStop, type Turn } from "../run";
import type { Graph, GraphEdge, ParticipantNode } from "./graph";

/** A frame, as the run has it. */
export interface FrameLive {
    /** The turn it is on in its latest run: the one being made, else the last taken. */
    readonly turns: number;
    /** It is the conversation the latest turn was in. */
    readonly current: boolean;
    /** The run is held before it starts, or before it ends. */
    readonly held?: "start" | "end";
    readonly ended?: { readonly reason: string; readonly outcome: Outcome };
}

/** The run, as the canvas shows it: a mood per participant node, a state per frame. */
export interface Live {
    readonly moods: ReadonlyMap<string, Mood>;
    readonly frames: ReadonlyMap<string, FrameLive>;
    /** The latest turn, which the speaker's node says. */
    readonly last?: Turn;
    /** Where the run is held, while it is. */
    readonly stop?: RunStop;
}

/** Nothing running: everyone present, no frame reached. */
export const IDLE: Live = { moods: new Map(), frames: new Map() };

/**
 * How ``run`` shows on ``graph``. While a turn is being made its speaker is
 * thinking; between turns the latest speaker is speaking. The rest of that
 * conversation is idle, as are those of a conversation that has ended; those of
 * a conversation not reached yet are waiting. A held run is in the conversation
 * it is held in. Once the run has ended, every one is idle, or failed when it
 * failed or broke (stopped is not failing).
 */
export function liveOf(graph: Graph, run: Run | undefined): Live {
    if (run === undefined) {
        return IDLE;
    }
    const active = activeOf(run);
    const moods = new Map<string, Mood>();
    const frames = new Map<string, FrameLive>();
    for (const node of graph.nodes) {
        if (node.type === "participant") {
            moods.set(node.id, moodOf(node.conversation, node.participant, active, run));
        } else if (node.type === "frame") {
            const frame = frameOf(node.conversation, active, run);
            if (frame !== undefined) {
                frames.set(node.id, frame);
            }
        }
    }
    const last = lastTurn(run);
    const stop = run.paused?.stop;
    return {
        moods,
        frames,
        ...(last === undefined ? {} : { last }),
        ...(stop === undefined ? {} : { stop }),
    };
}

/** The conversation the run is in: where it is held, or speaking, or spoke last. */
function activeOf(run: Run): Id | undefined {
    return (run.paused?.stop ?? run.speaking ?? lastTurn(run))?.conversation;
}

/** Whether the run is held before ``node``'s turn. */
export function speaksNext(node: ParticipantNode, stop: RunStop | undefined): boolean {
    return (
        stop?.kind === "turn" && stop.conversation === node.conversation && stop.speaker === node.participant
    );
}

/** Whether the run is held before it follows ``edge``: the way on, not what comes after it. */
export function followsNext(edge: GraphEdge, stop: RunStop | undefined): boolean {
    return (
        stop?.kind === "transition" &&
        edge.kind === "transition" &&
        edge.conversation === stop.conversation &&
        edge.transition === stop.transition
    );
}

/** What ``conversation``'s frame is held before, when the run is held there. */
function heldBefore(conversation: Id, stop: RunStop | undefined): FrameLive["held"] {
    return stop?.conversation === conversation && (stop.kind === "start" || stop.kind === "end")
        ? stop.kind
        : undefined;
}

/** How a conversation's frame shows: undefined until the run reaches it. */
function frameOf(conversation: Id, active: Id | undefined, run: Run): FrameLive | undefined {
    const state = run.conversations.get(conversation);
    if (state === undefined) {
        return undefined;
    }
    const making = run.speaking?.conversation === conversation ? run.speaking.turn : undefined;
    const held = heldBefore(conversation, run.paused?.stop);
    return {
        turns: making ?? state.turns,
        current: active === conversation && run.ended === undefined,
        ...(held === undefined ? {} : { held }),
        ...(state.ended === undefined ? {} : { ended: state.ended }),
    };
}

/** The ends a run's participants are drawn failed for: stopping is no one's failure. */
const FAILING: ReadonlySet<RunOutcome> = new Set<RunOutcome>(["failure", "error"]);

function moodOf(conversation: Id, participant: Id, active: Id | undefined, run: Run): Mood {
    if (run.ended !== undefined) {
        // Over: nobody waits.
        return FAILING.has(run.ended.outcome) ? "failed" : "idle";
    }
    if (run.conversations.get(conversation)?.ended !== undefined) {
        return "idle"; // its conversation is over
    }
    return active === conversation ? activeMood(conversation, participant, run) : "waiting";
}

/** How a participant of the conversation the run is in is doing. */
function activeMood(conversation: Id, participant: Id, run: Run): Mood {
    if (run.speaking !== undefined) {
        return run.speaking.speaker === participant ? "thinking" : "idle";
    }
    const last = lastTurn(run);
    return last?.speaker === participant && last.conversation === conversation ? "speaking" : "idle";
}
