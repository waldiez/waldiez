/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the canvas's edges mean: a small key in a corner of the canvas, folded
 * until opened. Each sample is drawn with the class its kind of edge has, so
 * the key and the edges keep one look.
 */
import { Panel } from "@xyflow/react";
import type { ReactElement } from "react";

/** Each kind of line, the classes its edges have, and what it means. */
export const LEGEND: readonly (readonly [classes: string, words: string])[] = [
    ["wz-edge-transition", "a routing rule, or what comes next by default"],
    ["wz-edge-turn", "round robin: who speaks next, unless a rule says otherwise"],
    ["wz-edge-handoff", "a handoff the speaker may choose"],
    ["wz-edge-return", "a candidate to choose, or the way back from a sub-conversation"],
    ["wz-edge-transition wz-edge-failure", "ends the conversation as a failure"],
    ["wz-edge-binding", "wactorz: what starts a run, and where it publishes"],
];

export function Legend(): ReactElement {
    return (
        <Panel position="top-right" className="wz-legend">
            <details>
                <summary>Edges</summary>
                <ul>
                    {LEGEND.map(([classes, words]) => (
                        <li key={words}>
                            <svg className={`wz-edge ${classes}`} width="32" height="8" aria-hidden="true">
                                <path className="react-flow__edge-path" d="M1 4 H31" />
                            </svg>
                            {words}
                        </li>
                    ))}
                </ul>
            </details>
        </Panel>
    );
}
