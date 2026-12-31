/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** Which of a flow's runs to follow, when it runs several at once. */
import { useId, type ReactElement } from "react";

import type { Runs } from "../run";
import { OUTCOME_LABELS } from "./RunTimeline";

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
                {[...runs.byId.values()].reverse().map(run => {
                    const state = run.ended === undefined ? "running" : OUTCOME_LABELS[run.ended.outcome];
                    return (
                        <option key={run.id} value={run.id}>
                            {`#${String(run.number)} (${run.id.slice(0, 6)}), ${state}`}
                        </option>
                    );
                })}
            </select>
            {runs.unfollowed.size === 0 ? null : (
                <span className="wz-picker-more">{`and ${String(runs.unfollowed.size)} more going, not shown`}</span>
            )}
        </div>
    );
}
