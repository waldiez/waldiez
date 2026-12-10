/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Where a run is at, in figures: the turn of the conversation it is in against
 * that conversation's most, what it has cost, and, when its host timed it, how
 * long it has taken (counting on while it goes).
 */
import { useEffect, useState, type ReactElement } from "react";

import { maxTurns, own, type Flow } from "../flow";
import type { Run } from "../run";
import { dollars } from "./RunTimeline";

/** The turn ``run`` is taking (or took last), and the most its conversation takes. */
export function runTurn(flow: Flow, run: Run): { readonly turn: number; readonly max: number } | undefined {
    const at = run.speaking ?? run.turns.at(-1);
    const conversation = at === undefined ? undefined : own(flow.conversations, at.conversation);
    return at === undefined || conversation === undefined
        ? undefined
        : { turn: at.turn, max: maxTurns(conversation) };
}

/** ``ms`` as a clock says it: 0:41, 12:05, 1:02:03. */
export function elapsed(ms: number): string {
    const seconds = Math.max(0, Math.floor(ms / 1000));
    const hours = Math.floor(seconds / 3600);
    const minutes = Math.floor((seconds % 3600) / 60);
    const rest = two(seconds % 60);
    return hours > 0 ? `${String(hours)}:${two(minutes)}:${rest}` : `${String(minutes)}:${rest}`;
}

function two(n: number): string {
    return String(n).padStart(2, "0");
}

/** How often a run going is retimed, in milliseconds. */
export const TICK_MS = 1000;

/** When a run was first heard of and last, in milliseconds since the epoch (`Date.now()`). */
export interface RunTimes {
    readonly began: number;
    /** Unset while it goes. */
    readonly ended?: number;
}

export interface RunFiguresProps {
    readonly flow: Flow;
    readonly run: Run;
    /** Its times, when its host kept them: without them, no "Elapsed". */
    readonly times?: RunTimes | undefined;
}

export function RunFigures({ flow, run, times }: RunFiguresProps): ReactElement {
    const now = useNow(times !== undefined && times.ended === undefined);
    const at = runTurn(flow, run);
    return (
        <dl className="wz-run-figures" aria-label={`Run #${String(run.number)}`}>
            <div>
                <dt>Turn</dt>
                <dd>{at === undefined ? "–" : `${String(at.turn)} / ${String(at.max)}`}</dd>
            </div>
            <div>
                <dt>Cost</dt>
                <dd>{dollars(run.cost)}</dd>
            </div>
            {times === undefined ? null : (
                <div>
                    <dt>Elapsed</dt>
                    <dd>{elapsed((times.ended ?? now) - times.began)}</dd>
                </div>
            )}
        </dl>
    );
}

/** The time now, renewed every `TICK_MS` while ``ticking``. */
function useNow(ticking: boolean): number {
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => {
        if (!ticking) {
            return undefined;
        }
        const timer = setInterval(() => {
            setNow(Date.now());
        }, TICK_MS);
        return () => {
            clearInterval(timer);
        };
    }, [ticking]);
    return now;
}
