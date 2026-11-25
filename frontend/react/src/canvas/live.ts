/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run laid over a flow's graph: who is speaking, which conversation is on,
 * how far each has got, and how they ended.
 */
import type { Id, Outcome } from "../flow";
import type { Mood } from "../avatars";
import { lastTurn, type Run, type Turn } from "../run";
import type { Graph } from "./graph";

/** A frame, as the run has it. */
export interface FrameLive {
    /** Turns taken in its latest run. */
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
 * How ``run`` shows on ``graph``. The latest speaker is speaking and the rest of
 * its conversation idle; the participants of every other conversation are
 * waiting; when the run has ended in failure, every one is failed.
 */
export function liveOf(graph: Graph, run: Run | undefined): Live {
    if (run === undefined) {
        return IDLE;
    }
    const last = lastTurn(run);
    const failed = run.ended?.outcome === "failure";
    const moods = new Map<string, Mood>();
    const frames = new Map<string, FrameLive>();
    for (const node of graph.nodes) {
        if (node.type === "participant") {
            moods.set(node.id, failed ? "failed" : moodOf(node.conversation, node.participant, last, run));
        } else if (node.type === "frame") {
            const state = run.conversations.get(node.conversation);
            if (state !== undefined) {
                const current = last?.conversation === node.conversation && run.ended === undefined;
                frames.set(node.id, {
                    turns: state.turns,
                    current,
                    ...(state.ended === undefined ? {} : { ended: state.ended }),
                });
            }
        }
    }
    return { moods, frames, ...(last === undefined ? {} : { last }) };
}

function moodOf(conversation: Id, participant: Id, last: Turn | undefined, run: Run): Mood {
    if (last?.conversation !== conversation || run.conversations.get(conversation)?.ended !== undefined) {
        return "waiting";
    }
    return last.speaker === participant ? "speaking" : "idle";
}
