/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run's turns in order, newest last, with a polite announcement of each new
 * one for a screen reader.
 */
import type { ReactElement, ReactNode } from "react";

import { avatarUrl, lookFor } from "../avatars";
import { own, type Flow, type JsonValue } from "../flow";
import type { Run, RunOutcome, Turn } from "../run";

export interface RunTimelineProps {
    readonly flow: Flow;
    readonly run: Run;
    /** Over its turns: where it is held, and what it waits on a person for. */
    readonly children?: ReactNode;
}

/** How a run that has ended is labelled. */
export const OUTCOME_LABELS: Readonly<Record<RunOutcome, string>> = {
    success: "done",
    failure: "failed",
    error: "broke",
    stopped: "stopped",
};

/**
 * Endings that are successes to the runner (nothing failed) but that nobody
 * chose: said in words, as a warning, not as "done".
 */
const UNCHOSEN_ENDINGS: Readonly<Record<string, string>> = {
    no_route: "ended: nobody was chosen to speak next",
    max_turns: "ended: it reached its most turns",
};

/** How a run's end is said, and the class that colours it. */
export function ending(
    outcome: RunOutcome,
    reason: string,
): { readonly words: string; readonly tone: string } {
    const unchosen = outcome === "success" ? UNCHOSEN_ENDINGS[reason] : undefined;
    if (unchosen !== undefined) {
        return { words: unchosen, tone: "unchosen" };
    }
    const label = OUTCOME_LABELS[outcome];
    // A reason that only repeats the label ("stopped: stopped") is said once.
    return { words: reason === label ? label : `${label}: ${reason}`, tone: outcome };
}

/** How many levels of sub-conversation a turn is indented by, at most. */
export const MAX_INDENT = 6;

/** The indent of a turn at ``depth``, in pixels: one step a level, up to `MAX_INDENT`. */
function indent(depth: number): number {
    return Math.min(depth, MAX_INDENT) * 16;
}

/** Dollars, as a timeline shows a cost. */
export function dollars(amount: number): string {
    return `$${amount > 0 && amount < 0.01 ? amount.toFixed(4) : amount.toFixed(2)}`;
}

export function RunTimeline({ flow, run, children }: RunTimelineProps): ReactElement {
    const last = run.turns.at(-1);
    return (
        <section className="wz-timeline" aria-label="Turns">
            <header className="wz-timeline-head">
                <span>{run.turns.length === 1 ? "1 turn" : `${String(run.turns.length)} turns`}</span>
                <span>{dollars(run.cost)}</span>
                {run.ended === undefined ? (
                    <span className="wz-running">{run.paused === undefined ? "running" : "paused"}</span>
                ) : (
                    <Ending outcome={run.ended.outcome} reason={run.ended.reason} />
                )}
            </header>
            {children}
            {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- it scrolls, with nothing in it to focus: the keyboard scrolls it once on it */}
            <ol className="wz-turns" tabIndex={0}>
                {run.turns.map(turn => (
                    <TurnItem key={turn.seq} flow={flow} turn={turn} />
                ))}
            </ol>
            {run.ended === undefined || run.ended.output === null ? null : (
                <Output output={run.ended.output} />
            )}
            <p className="wz-announce" aria-live="polite">
                {last === undefined ? "" : `${speakerName(flow, last)} spoke, turn ${String(last.turn)}`}
            </p>
        </section>
    );
}

/** What a run gave back: text as it is, anything else as JSON. */
function Output({ output }: { readonly output: JsonValue }): ReactElement {
    return (
        <section className="wz-output" aria-label="Output">
            <h4>Output</h4>
            <pre>{typeof output === "string" ? output : JSON.stringify(output, null, 2)}</pre>
        </section>
    );
}

function Ending({
    outcome,
    reason,
}: {
    readonly outcome: RunOutcome;
    readonly reason: string;
}): ReactElement {
    const { words, tone } = ending(outcome, reason);
    return <span className={`wz-ended wz-ended-${tone}`}>{words}</span>;
}

function TurnItem({ flow, turn }: { readonly flow: Flow; readonly turn: Turn }): ReactElement {
    const participant = own(flow.participants, turn.speaker);
    const name = speakerName(flow, turn);
    const avatar = own(flow.ui?.participants, turn.speaker)?.avatar;
    const character = {
        name,
        kind: participant?.kind ?? "llm",
        ...(avatar === undefined ? {} : { avatar }),
    } as const;
    return (
        <li className="wz-turn" style={{ marginInlineStart: `${String(indent(turn.depth))}px` }}>
            <img
                className="wz-turn-avatar"
                src={avatarUrl(lookFor(character, "idle"), "head")}
                alt=""
                width={28}
                height={28}
            />
            <div className="wz-turn-body">
                <div className="wz-turn-meta">
                    <span className="wz-turn-speaker">{name}</span>
                    <span>
                        {own(flow.conversations, turn.conversation)?.name ?? turn.conversation} · turn{" "}
                        {turn.turn}
                    </span>
                    {turn.cost_usd === 0 ? null : <span>{dollars(turn.cost_usd)}</span>}
                </div>
                <p className="wz-turn-text">{turn.text}</p>
            </div>
        </li>
    );
}

function speakerName(flow: Flow, turn: Turn): string {
    return own(flow.participants, turn.speaker)?.name ?? turn.speaker;
}
