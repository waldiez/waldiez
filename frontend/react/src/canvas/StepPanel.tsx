/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A stepped run, over its turns: where it is held and what comes next, what its
 * conversation holds, and the buttons that let it go on. A run someone else
 * steps (no host here can) shows where it is held, without the buttons.
 *
 * The buttons stay where they are while the run goes, off rather than gone:
 * stepping by keyboard would lose its place at every step. A pause is answered
 * once: what follows "Go on" can take a while (a summary, a model choosing who
 * speaks), and a second "Step" arriving late would skip a stop.
 */
import { useState, type ReactElement } from "react";

import { own, type Flow, type Id } from "../flow";
import type { Paused, Run, RunStop } from "../run";

/** Which runs a host can step, and how. Each is told of a run, and says whether that reached it. */
export interface Stepping {
    /** Whether the run is this host's to step: one started to be. */
    readonly can: (run: string) => boolean;
    /** Lets a held run go on to its next stop. */
    readonly onStep: (run: string) => Promise<boolean>;
    /** Lets a held run go on to its end. */
    readonly onGo: (run: string) => Promise<boolean>;
    /** Holds a run that goes at its next stop. */
    readonly onPause: (run: string) => Promise<boolean>;
}

export interface StepPanelProps {
    readonly flow: Flow;
    readonly run: Run;
    readonly stepping: Stepping | undefined;
}

export function StepPanel({ flow, run, stepping }: StepPanelProps): ReactElement | null {
    const { paused } = run;
    const { waiting, ask } = useAsk(run);
    const steppable = run.ended === undefined && stepping?.can(run.id) === true ? stepping : undefined;
    if (steppable === undefined && paused === undefined) {
        return null;
    }
    return (
        <section className="wz-stepping" aria-label="Stepping">
            <p role="status">{statusOf(flow, paused, waiting)}</p>
            {paused === undefined ? null : <Held flow={flow} paused={paused} />}
            {steppable === undefined ? null : (
                <StepButtons stepping={steppable} held={paused !== undefined} waiting={waiting} ask={ask} />
            )}
        </section>
    );
}

/** Tells a host something of a run: one of `Stepping`'s. */
type Tell = (run: string) => Promise<boolean>;

/** Asks the host for something once while ``run`` stands as it does: held at one pause, or going since it. */
function useAsk(run: Run): { readonly waiting: boolean; readonly ask: (tell: Tell) => void } {
    const standing = `${run.paused === undefined ? "going" : "held"} ${String(run.pauses ?? 0)}`;
    const [asked, setAsked] = useState<string | undefined>(undefined);
    const ask = (tell: Tell): void => {
        setAsked(standing);
        void tell(run.id).then(reached => {
            if (!reached) {
                // It can be asked again, unless the run has moved on and was asked since.
                setAsked(latest => (latest === standing ? undefined : latest));
            }
        });
    };
    return { waiting: asked === standing, ask };
}

function StepButtons({
    stepping,
    held,
    waiting,
    ask,
}: {
    readonly stepping: Stepping;
    readonly held: boolean;
    readonly waiting: boolean;
    readonly ask: (tell: Tell) => void;
}): ReactElement {
    const offers = [
        { label: "Step", tell: stepping.onStep, off: !held },
        { label: "Go on", tell: stepping.onGo, off: !held },
        { label: "Pause", tell: stepping.onPause, off: held },
    ];
    return (
        <div className="wz-stepping-buttons">
            {offers.map(({ label, tell, off }) => (
                <StepButton
                    key={label}
                    off={off || waiting}
                    onPress={() => {
                        ask(tell);
                    }}
                >
                    {label}
                </StepButton>
            ))}
        </div>
    );
}

/** A button that keeps the keyboard's focus while it is off, which a disabled one loses. */
function StepButton({
    off,
    onPress,
    children,
}: {
    readonly off: boolean;
    readonly onPress: () => void;
    readonly children: string;
}): ReactElement {
    return (
        <button type="button" aria-disabled={off} onClick={off ? undefined : onPress}>
            {children}
        </button>
    );
}

/** Why the run came to where it is held, and what the conversation there holds. */
function Held({ flow, paused }: { readonly flow: Flow; readonly paused: Paused }): ReactElement {
    const why = whyOf(paused.stop);
    // The one it is held in is the innermost open.
    const context = paused.open.at(-1)?.context ?? {};
    return (
        <>
            {why === undefined ? null : <p className="wz-stepping-why">{why}</p>}
            {Object.keys(context).length === 0 ? null : (
                <details>
                    <summary>Context of {conversationName(flow, paused.stop.conversation)}</summary>
                    <pre>{JSON.stringify(context, null, 2)}</pre>
                </details>
            )}
        </>
    );
}

/** Where the run is, in words. */
function statusOf(flow: Flow, paused: Paused | undefined, waiting: boolean): string {
    if (paused === undefined) {
        return waiting ? "Pausing at the next stop" : "Going on";
    }
    return `Paused. Next: ${nextOf(flow, paused.stop)}`;
}

/** What happens once a run held at ``stop`` goes on. */
function nextOf(flow: Flow, stop: RunStop): string {
    const conversation = conversationName(flow, stop.conversation);
    const speaker = own(flow.participants, stop.speaker)?.name ?? stop.speaker;
    switch (stop.kind) {
        case "start":
            return `${conversation} starts`;
        case "turn":
            return `${speaker} takes turn ${String(stop.turn + 1)} of ${conversation}`;
        case "transition":
            return `transition ${stop.transition} is taken, after ${speaker} spoke`;
        case "end":
            return `${conversation} ends (${stop.why})`;
    }
}

/** What the engine calls the ways a speaker is chosen that name nothing of the flow's. */
const CHOSEN: Readonly<Record<string, string>> = {
    start: "the conversation starts with them",
    default: "the routing's default",
};

/** What chose who speaks next; nothing at another stop, which says it in its own words. */
function whyOf(stop: RunStop): string | undefined {
    return stop.kind === "turn" ? `Why: ${own(CHOSEN, stop.why) ?? stop.why}` : undefined;
}

function conversationName(flow: Flow, conversation: Id): string {
    return own(flow.conversations, conversation)?.name ?? conversation;
}
