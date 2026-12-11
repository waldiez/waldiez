/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run laid over a flow's graph: who is speaking, which conversation is on,
 * how far each has got, and how they ended.
 */
import type { Id, Outcome } from "../flow";
import type { Mood } from "../avatars";
import { lastTurn, type Run, type RunOutcome, type Turn } from "../run";
import type { Graph } from "./graph";

/** A frame, as the run has it. */
export interface FrameLive {
    /** The turn it is on in its latest run: the one being made, else the last taken. */
    readonly turns: number;
    /** It is the conversation the latest turn was in. */
    readonly current: boolean;
    readonly ended?: { readonly reason: string; readonly outcome: Outcome };
}

/** The run, as the canvas shows it: a mood per participant node, a state per frame. */
export interface Live {
    readonly moods: ReadonlyMap<string, Mood>;
    readonly frames: ReadonlyMap<string, FrameLive>;
    /** The latest turn, which the speaker's node says. */
    readonly last?: Turn;
}

/** Nothing running: everyone present, no frame reached. */
export const IDLE: Live = { moods: new Map(), frames: new Map() };

/**
 * How ``run`` shows on ``graph``. While a turn is being made its speaker is
 * thinking; between turns the latest speaker is speaking. The rest of that
 * conversation is idle, as are those of a conversation that has ended; those of
 * a conversation not reached yet are waiting. Once the run has ended, every one
 * is idle, or failed when it failed or broke (stopped is not failing).
 */
export function liveOf(graph: Graph, run: Run | undefined): Live {
    if (run === undefined) {
        return IDLE;
    }
    const last = lastTurn(run);
    const active = run.speaking?.conversation ?? last?.conversation;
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
    return { moods, frames, ...(last === undefined ? {} : { last }) };
}

/** How a conversation's frame shows: undefined until the run reaches it. */
function frameOf(conversation: Id, active: Id | undefined, run: Run): FrameLive | undefined {
    const state = run.conversations.get(conversation);
    if (state === undefined) {
        return undefined;
    }
    const making = run.speaking?.conversation === conversation ? run.speaking.turn : undefined;
    return {
        turns: making ?? state.turns,
        current: active === conversation && run.ended === undefined,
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
    if (active !== conversation) {
        return "waiting";
    }
    if (run.speaking !== undefined) {
        return run.speaking.speaker === participant ? "thinking" : "idle";
    }
    return lastTurn(run)?.speaker === participant ? "speaking" : "idle";
}
