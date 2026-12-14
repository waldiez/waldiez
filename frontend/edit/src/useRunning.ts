/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page's runs: the run socket, opened at the first run and again after it
 * is lost, and what it has said (`runState`). A run started to be stepped is
 * stepped over it too: what it is told has reached it once it says anything
 * next, and has not when the socket says an error, or is gone.
 */
import type { JsonObject, Stepping } from "@waldiez/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import type { Api, RunLink } from "./api";
import { asked, heard, lost, NOTHING_RUN, reached, steppable, type RunState, type Where } from "./runState";

export interface Running {
    readonly state: RunState;
    readonly start: (doc: JsonObject, input: string, where: Where, step: boolean) => void;
    readonly answer: (id: string, answer: string) => void;
    readonly stop: () => void;
    /** Steps the run going, when it was started to be stepped. */
    readonly stepping: Stepping;
}

export function useRunning(api: Api): Running {
    const [state, setState] = useState<RunState>(NOTHING_RUN);
    const linkRef = useRef<RunLink>(undefined);
    // Told whether what the run was told last reached it.
    const toldRef = useRef<(reached: boolean) => void>(undefined);
    const settle = useCallback((did: boolean) => {
        toldRef.current?.(did);
        toldRef.current = undefined;
    }, []);
    const link = useCallback((): RunLink => {
        const open = linkRef.current;
        if (open !== undefined) {
            return open;
        }
        const made = api.runs({
            heard: message => {
                const now = Date.now();
                setState(before => heard(before, message, now));
                const did = reached(message);
                if (did !== undefined) {
                    settle(did);
                }
            },
            lost: () => {
                linkRef.current = undefined;
                const now = Date.now();
                setState(before => lost(before, now));
                settle(false);
            },
        });
        linkRef.current = made;
        return made;
    }, [api, settle]);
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
    return { state, start, answer, stop, stepping };
}
