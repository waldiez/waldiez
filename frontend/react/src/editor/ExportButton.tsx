/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { ReactElement } from "react";

import type { Flow, JsonObject } from "../flow";
import type { EditorHost } from "./host";

export interface ExportButtonProps {
    readonly doc: JsonObject;
    /** The flow, when the document loads: only then is it exported. */
    readonly flow: Flow | undefined;
    readonly host: EditorHost | undefined;
}

/** Export: the host's, given a flow that loads; nothing with a host that has none. */
export function ExportButton({ doc, flow, host }: ExportButtonProps): ReactElement | null {
    const onExport = host?.onExport;
    if (onExport === undefined) {
        return null;
    }
    return (
        <button
            type="button"
            title="The folder wactorz starts as an agent, zipped"
            disabled={flow === undefined}
            onClick={() => {
                onExport(doc);
            }}
        >
            Export
        </button>
    );
}
