/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow and its runs, ready to embed: the canvas, the run it follows, the
 * turns of that run, and a picker when there are several.
 *
 * It styles itself (its stylesheet goes in the page once, however many views
 * there are), so an embedder imports nothing but the component, and it works
 * on pages whose content policy allows no stylesheet from elsewhere.
 */
import { ReactFlowProvider } from "@xyflow/react";
import canvasStyles from "@xyflow/react/dist/style.css?inline";
import { useState, type ReactElement } from "react";

import type { Flow, Problem } from "../flow";
import { NO_RUNS, type Runs } from "../run";
import { FlowCanvas, type ColorScheme } from "./FlowCanvas";
import { ProblemList } from "./ProblemList";
import { RunPicker } from "./RunPicker";
import { RunTimeline } from "./RunTimeline";
import ownStyles from "./waldiez.css?inline";

/** Everything the view needs drawn, once per page. */
const STYLES = `${canvasStyles}\n${ownStyles}`;

/** A flow with nothing said about it. */
const NO_PROBLEMS: readonly Problem[] = [];

export interface FlowViewProps {
    readonly flow: Flow;
    /** Its runs, as `follow` builds them from the flow agent's events. */
    readonly runs?: Runs;
    /** Light, dark, or the reader's system setting (the default). */
    readonly colorMode?: ColorScheme;
    /** What is wrong with the flow, or worth saying (`checkFlow`), listed under the canvas. */
    readonly problems?: readonly Problem[];
}

export function FlowView({
    flow,
    runs = NO_RUNS,
    colorMode = "system",
    problems = NO_PROBLEMS,
}: FlowViewProps): ReactElement {
    // The run the reader picked; while none is, the view follows the newest.
    const [picked, setPicked] = useState<string | undefined>(undefined);
    const followed = picked !== undefined && runs.byId.has(picked) ? picked : runs.order.at(-1);
    const run = followed === undefined ? undefined : runs.byId.get(followed);
    return (
        <div className="waldiez" data-color-mode={colorMode}>
            <style href="waldiez-react" precedence="default">
                {STYLES}
            </style>
            <header className="wz-bar">
                <h2 className="wz-title">{flow.name}</h2>
                {flow.description === undefined ? null : <p className="wz-description">{flow.description}</p>}
                {runs.order.length > 1 ? (
                    <RunPicker runs={runs} selected={picked} onSelect={setPicked} />
                ) : null}
            </header>
            <div className="wz-body">
                <div className="wz-stage">
                    <ReactFlowProvider>
                        <FlowCanvas flow={flow} run={run} colorMode={colorMode} />
                    </ReactFlowProvider>
                </div>
                {run === undefined ? null : <RunTimeline flow={flow} run={run} />}
            </div>
            <ProblemList problems={problems} />
        </div>
    );
}
