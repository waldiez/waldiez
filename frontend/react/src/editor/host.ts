/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the page an editor is on does for it. The editor designs and checks a
 * flow; its host runs it, and knows where: so the host's policy judges what a
 * flow runner would refuse of it (`useJudging`).
 */
import { useMemo } from "react";

import {
    DEFAULT_POLICY,
    refusals,
    type DataPathPolicy,
    type Flow,
    type JsonObject,
    type Problem,
} from "../flow";
import type { ToolCatalog } from "./catalog";
import type { EditorState } from "./store";

/** A history of the document that is the host's, as VS Code's is for a file it holds. */
export interface HostHistory {
    /** Takes back the last step: the document before it comes back as the editor's ``doc``. */
    readonly undo: () => void;
    readonly redo: () => void;
}

export interface EditorHost {
    /**
     * How the flow runner the flow is for is set (its deployment's `WALDIEZ_*`
     * settings), when the host knows; else a flow runner's defaults judge it.
     * Null when the flow is for no flow runner, as where a host runs its export:
     * nothing is said of what one would refuse.
     */
    readonly policy?: DataPathPolicy | null;
    /**
     * Runs the flow as it is now, the host's way: the document, and the flow it
     * loads as (Run waits until it does). Without it, Run says how to run the
     * flow yourself, with the commands for its file.
     */
    readonly onRun?: (doc: JsonObject, flow: Flow) => void;
    /**
     * The tools the runner offers (its registered tools and named servers),
     * when the host knows: the tool inspector offers their names and says what
     * each needs, or that a name is not there.
     */
    readonly catalog?: ToolCatalog;
    /**
     * Exports the flow as it is now: the folder wactorz starts as an agent, saved
     * as the reader's download (`downloadExport`). Export waits until the flow
     * loads; without it, there is no Export.
     */
    readonly onExport?: (doc: JsonObject) => void;
    /**
     * Undo and redo, when the host keeps the document's history: the editor's buttons and keys
     * ask it, and no listener of the page's hears those keys (in a text field they are still the
     * field's). Without it, the editor keeps its own.
     */
    readonly history?: HostHistory;
    /** The host saves the document in its file itself, as VS Code does: there is no Download. */
    readonly savesFile?: boolean;
    /** Told the document each time Download saves it as a file. */
    readonly onDownload?: (doc: JsonObject) => void;
}

/** A flow judged as its host would have it: the flow when it loads, and what a flow runner refuses of it. */
export interface Judging {
    /** The flow, when the document loads: the one drawn while the file has errors is an older one. */
    readonly loaded: Flow | undefined;
    /** What a flow runner refuses of the loaded flow, by the host's policy or the defaults; unset when it is for none. */
    readonly refused: Problem[] | undefined;
    /** Whose settings judged it, as the problem list and "Run this flow" say. */
    readonly judgedBy: string;
}

/** The editor's flow judged by ``host``'s policy, or by a flow runner's defaults where it gives none. */
export function useJudging(
    state: Pick<EditorState, "flow" | "problems">,
    host: EditorHost | undefined,
): Judging {
    const policy = host?.policy === undefined ? DEFAULT_POLICY : host.policy;
    const { flow, problems } = state;
    const loaded = problems.some(p => p.severity === "error") ? undefined : flow;
    const refused = useMemo(
        () => (loaded === undefined || policy === null ? undefined : refusals(loaded, policy)),
        [loaded, policy],
    );
    const judgedBy =
        host?.policy === undefined ? "a flow runner's default settings" : "this deployment's settings";
    return { loaded, refused, judgedBy };
}
