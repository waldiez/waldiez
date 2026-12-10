/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a flow is, at a glance, beside its name: the format it is written in,
 * the engine it asks for, the flow agent it becomes, and how many runs that
 * agent takes at once.
 */
import type { ReactElement } from "react";

import type { Flow } from "../flow";

/** The chips' words, with the format's defaults: native wactorz, one run at a time. */
export function flowChips(flow: Flow): string[] {
    return [
        `schema ${String(flow.schema)}`,
        `engine · ${flow.engine ?? "wactorz"}`,
        `agent · ${flow.agent.name}`,
        `concurrency ×${String(flow.agent.concurrency ?? 1)}`,
    ];
}

/** The chips of ``flow``; none while the document is not a flow. */
export function FlowChips({ flow }: { readonly flow: Flow | undefined }): ReactElement | null {
    return flow === undefined ? null : (
        <ul className="wz-flow-chips" aria-label="About this flow">
            {flowChips(flow).map(chip => (
                <li key={chip} className="wz-chip">
                    {chip}
                </li>
            ))}
        </ul>
    );
}
