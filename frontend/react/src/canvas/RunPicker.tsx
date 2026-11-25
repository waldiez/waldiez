/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** Which of a flow's runs to follow, when it runs several at once. */
import { useId, type ReactElement } from "react";

import type { Runs } from "../run";

export interface RunPickerProps {
    readonly runs: Runs;
    /** The run followed, or undefined to follow the newest. */
    readonly selected: string | undefined;
    readonly onSelect: (run: string | undefined) => void;
}

/** The value of the choice that follows whichever run is newest. */
const NEWEST = "";

export function RunPicker({ runs, selected, onSelect }: RunPickerProps): ReactElement {
    const id = useId();
    return (
        <div className="wz-picker">
            <label htmlFor={id}>Run</label>
            <select
                id={id}
                value={selected ?? NEWEST}
                onChange={event => {
                    onSelect(event.target.value === NEWEST ? undefined : event.target.value);
                }}
            >
                <option value={NEWEST}>the newest</option>
                {[...runs.order].reverse().map((run, i) => {
                    const ended = runs.byId.get(run)?.ended;
                    const state =
                        ended === undefined ? "running" : ended.outcome === "failure" ? "failed" : "done";
                    return (
                        <option key={run} value={run}>
                            {`#${String(runs.order.length - i)} (${run.slice(0, 6)}), ${state}`}
                        </option>
                    );
                })}
            </select>
        </div>
    );
}
