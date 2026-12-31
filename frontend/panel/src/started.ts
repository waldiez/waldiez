/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The runs this tab started, which it can stop, and step when they were started
 * to be stepped. Those are debug runs, with routes of their own
 * (`waldiez/ext/debug.py`), their stop included. Which they are is kept by the
 * tab, not by the view of one agent: a run held while the reader looks at
 * another agent, or edits a flow, is still theirs to let go on.
 */
import type { Stepping, Stopping } from "@waldiez/react";
import { useMemo } from "react";

import { actionRoute, posted } from "./asking";
import type { PanelHost } from "./host";

/** The runs started here, by id: the agent of each, and whether it was started to be stepped. */
export type Started = ReadonlyMap<string, { readonly agent: string; readonly stepped: boolean }>;

/** What a run started here can be told from its view, each refusal told to ``onTrouble`` (undefined: none). */
export function useStarted(
    host: PanelHost,
    agent: string,
    started: Started,
    onTrouble: (trouble: string | undefined) => void,
): { readonly stop: Stopping; readonly stepping: Stepping } {
    return useMemo(() => {
        const tell = async (run: string, action: string, refused: string): Promise<boolean> => {
            onTrouble(undefined);
            const route = actionRoute(agent, run, started.get(run)?.stepped === true, action);
            const answer = await host.request(route, posted("{}"));
            if (!answer.ok) {
                onTrouble(`${refused}: ${answer.error}`);
            }
            return answer.ok;
        };
        return {
            stop: {
                can: run => started.has(run),
                onStop: run => void tell(run, "stop", "Not stopped"),
            },
            stepping: {
                can: run => started.get(run)?.stepped === true,
                onStep: async run => tell(run, "step", "Not stepped"),
                onGo: async run => tell(run, "go", "Still paused"),
                onPause: async run => tell(run, "pause", "Not paused"),
            },
        };
    }, [host, agent, started, onTrouble]);
}
