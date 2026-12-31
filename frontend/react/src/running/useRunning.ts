/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run panel's runs: the link to what runs them, opened at the first run and again after it
 * is lost, and what it has said (`state.ts`). A run started to be stepped is
 * stepped over it too: what it is told has reached it once it says anything
 * next, and has not when the link says an error, or is gone.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { Stepping } from "../canvas";
import type { JsonObject } from "../flow";
import type { RunLink, RunListener } from "./link";
import { asked, heard, lost, NOTHING_RUN, reached, steppable, type RunState, type Where } from "./state";

export interface Running {
    readonly state: RunState;
    readonly start: (doc: JsonObject, input: string, where: Where, step: boolean) => void;
    readonly answer: (id: string, answer: string) => void;
    readonly stop: () => void;
    /** Forgets the runs so far: they are of another flow. One going is stopped. */
    readonly clear: () => void;
    /** Steps the run going, when it was started to be stepped. */
    readonly stepping: Stepping;
}

/**
 * ``open`` opens the link, telling the listener what it says; the same function each render.
 * ``lostWhy`` is said when it is lost.
 */
export function useRunning(open: (listener: RunListener) => RunLink, lostWhy: string): Running {
    const [state, setState] = useState<RunState>(NOTHING_RUN);
    const linkRef = useRef<RunLink>(undefined);
    // Told whether what the run was told last reached it.
    const toldRef = useRef<(reached: boolean) => void>(undefined);
    const settle = useCallback((did: boolean) => {
        toldRef.current?.(did);
        toldRef.current = undefined;
    }, []);
    const link = useCallback((): RunLink => {
        const going = linkRef.current;
        if (going !== undefined) {
            return going;
        }
        const made = open({
            heard: message => {
                if (linkRef.current !== made) {
                    return; // closed: what it said last is of runs forgotten
                }
                const now = Date.now();
                setState(before => heard(before, message, now));
                const did = reached(message);
                if (did !== undefined) {
                    settle(did);
                }
            },
            lost: () => {
                if (linkRef.current !== made) {
                    return;
                }
                linkRef.current = undefined;
                const now = Date.now();
                setState(before => lost(before, now, lostWhy));
                settle(false);
            },
        });
        linkRef.current = made;
        return made;
    }, [open, lostWhy, settle]);
    useEffect(
        () => () => {
            linkRef.current?.close();
        },
        [],
    );
    const start = useCallback(
        (doc: JsonObject, input: string, where: Where, step: boolean) => {
            setState(before => asked(before, where, step));
            link().send({ type: "run", doc, input, where, step });
        },
        [link],
    );
    const answer = useCallback(
        (id: string, given: string) => {
            link().send({ type: "answer", id, answer: given });
        },
        [link],
    );
    const stop = useCallback(() => {
        link().send({ type: "stop" });
    }, [link]);
    const clear = useCallback(() => {
        linkRef.current?.close();
        linkRef.current = undefined;
        settle(false);
        setState(NOTHING_RUN);
    }, [settle]);
    const stepping = useMemo((): Stepping => {
        const tell = (type: "step" | "go" | "pause") => async (): Promise<boolean> =>
            new Promise(resolve => {
                settle(true); // what was told before is moot
                toldRef.current = resolve;
                link().send({ type });
            });
        return {
            can: run => steppable(state, run),
            onStep: tell("step"),
            onGo: tell("go"),
            onPause: tell("pause"),
        };
    }, [link, settle, state]);
    return { state, start, answer, stop, clear, stepping };
}
