/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page's runs: the run socket, opened at the first run and again after it
 * is lost, and what it has said (`runState`).
 */
import type { JsonObject } from "@waldiez/react";
import { useCallback, useEffect, useRef, useState } from "react";

import type { Api, RunLink } from "./api";
import { asked, heard, lost, NOTHING_RUN, type RunState, type Where } from "./runState";

export interface Running {
    readonly state: RunState;
    readonly start: (doc: JsonObject, input: string, where: Where) => void;
    readonly answer: (id: string, answer: string) => void;
    readonly stop: () => void;
}

export function useRunning(api: Api): Running {
    const [state, setState] = useState<RunState>(NOTHING_RUN);
    const linkRef = useRef<RunLink>(undefined);
    const link = useCallback((): RunLink => {
        const open = linkRef.current;
        if (open !== undefined) {
            return open;
        }
        const made = api.runs({
            heard: message => {
                const now = Date.now();
                setState(before => heard(before, message, now));
            },
            lost: () => {
                linkRef.current = undefined;
                const now = Date.now();
                setState(before => lost(before, now));
            },
        });
        linkRef.current = made;
        return made;
    }, [api]);
    useEffect(
        () => () => {
            linkRef.current?.close();
        },
        [],
    );
    const start = useCallback(
        (doc: JsonObject, input: string, where: Where) => {
            setState(before => asked(before, where));
            link().send({ type: "run", doc, input, where });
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
    return { state, start, answer, stop };
}
