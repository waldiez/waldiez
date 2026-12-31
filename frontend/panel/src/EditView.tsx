/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The editor in the tab: a new flow, a file from this computer (chosen, or
 * dropped on the page), or a copy of
 * a flow running here, judged by this wactorz's flow runner settings and tool
 * catalog. The tab keeps no files: Download keeps the flow, Export gives
 * the folder wactorz starts (`waldiez/ext/exporting.py`), and Run says how
 * to run it ("Run this flow"), since a flow is run here only once deployed.
 */
import {
    blankFlow,
    downloadExport,
    Editor,
    NumberError,
    readCatalog,
    readJson,
    useFileDrop,
    type ColorScheme,
    type DataPathPolicy,
    type EditorHost,
    type JsonObject,
    type ToolCatalog,
} from "@waldiez/react";
import { useEffect, useId, useState, type ReactElement } from "react";

import type { PanelHost } from "./host";
import type { Edited } from "./useEdited";

/** Where the tab reads how the flow runner here is set (`waldiez/ext`). */
export const POLICY_ROUTE = "/api/waldiez/policy";
/** Where the tab reads the tools this wactorz offers. */
export const TOOLS_ROUTE = "/api/waldiez/tools";
/** Where the tab has a flow exported. */
export const EXPORT_ROUTE = "/api/waldiez/export";

export interface EditViewProps {
    readonly host: PanelHost;
    readonly edited: Edited;
    /** Opens ``doc`` in a fresh editor. */
    readonly onOpen: (doc: JsonObject) => void;
    /** Told the document as it changes, so it is kept while the tab shows something else. */
    readonly onChange: (doc: JsonObject) => void;
    /** Told the document each time it is downloaded. */
    readonly onDownload: (doc: JsonObject) => void;
    readonly colorMode: ColorScheme;
}

export function EditView({
    host,
    edited,
    onOpen,
    onChange,
    onDownload,
    colorMode,
}: EditViewProps): ReactElement {
    const fileId = useId();
    const [trouble, setTrouble] = useState<string>();
    const [exported, setExported] = useState("");
    const { judging, unreadable } = useJudgedHere(host);
    const onExport = (doc: JsonObject): void => {
        setExported("Exporting…");
        const body = JSON.stringify(doc);
        const headers = { "Content-Type": "application/json" };
        void host.request(EXPORT_ROUTE, { method: "POST", headers, body }).then(answer => {
            setExported(answer.ok ? downloadExport(answer.value) : `Not exported: ${answer.error}`);
        });
    };
    const editorHost: EditorHost = { ...judging, onDownload, onExport };
    const open = async (file: File): Promise<void> => {
        const read = docOf(file.name, await file.text());
        if (typeof read === "string") {
            setTrouble(read);
        } else {
            setTrouble(undefined);
            setExported("");
            onOpen(read);
        }
    };
    const dragging = useFileDrop(file => void open(file));
    return (
        <div className="wz-panel-editing" data-dragging={dragging}>
            <div className="wz-panel-start">
                <button
                    type="button"
                    onClick={() => {
                        setTrouble(undefined);
                        setExported("");
                        onOpen(blankFlow("New flow"));
                    }}
                >
                    New
                </button>
                <input
                    id={fileId}
                    className="wz-panel-file"
                    type="file"
                    accept=".waldiez,.json,application/json"
                    onChange={event => {
                        const file = event.target.files?.[0];
                        event.target.value = ""; // the same file again is opened again
                        if (file !== undefined) {
                            void open(file);
                        }
                    }}
                />
                <label htmlFor={fileId} className="wz-panel-file-label">
                    Open a file…
                </label>
                <span className="wz-panel-hint">
                    Kept in this browser tab, not on wactorz: Download keeps it.
                </span>
                {unreadable === undefined ? null : (
                    <span className="wz-panel-trouble">
                        This wactorz's WALDIEZ_* settings cannot be read ({unreadable}), so a flow runner's
                        defaults judge the flow.
                    </span>
                )}
                <span className="wz-panel-hint" role="status">
                    {exported}
                </span>
                {trouble === undefined ? null : (
                    <span className="wz-panel-trouble" role="alert">
                        {trouble}
                    </span>
                )}
            </div>
            <div className="wz-panel-stage">
                <Editor
                    key={edited.openings}
                    doc={edited.doc}
                    host={editorHost}
                    colorMode={colorMode}
                    onChange={onChange}
                />
            </div>
        </div>
    );
}

/** The editor's host here: this wactorz's flow runner settings and tool catalog, once read; or why its settings cannot be. */
function useJudgedHere(host: PanelHost): { readonly judging: EditorHost; readonly unreadable?: string } {
    const [policy, setPolicy] = useState<DataPathPolicy>();
    const [unreadable, setUnreadable] = useState<string>();
    const [catalog, setCatalog] = useState<ToolCatalog>();
    useEffect(() => {
        let wanted = true;
        void host.request(POLICY_ROUTE).then(answer => {
            const read = answer.ok ? policyOf(answer.value) : undefined;
            if (wanted && read !== undefined) {
                setPolicy(read.policy);
                setUnreadable(read.problems);
            }
        });
        void host.request(TOOLS_ROUTE).then(answer => {
            const read = answer.ok ? readCatalog(answer.value) : undefined;
            if (wanted && read !== undefined) {
                setCatalog(read);
            }
        });
        return () => {
            wanted = false;
        };
    }, [host]);
    const judging = {
        ...(policy === undefined ? {} : { policy }),
        ...(catalog === undefined ? {} : { catalog }),
    };
    return unreadable === undefined ? { judging } : { judging, unreadable };
}

/** The route's answer: the policy (its `as_json`), or the problems that keep it from being read. */
function policyOf(
    value: unknown,
): { readonly policy: DataPathPolicy | undefined; readonly problems: string | undefined } | undefined {
    if (!isObject(value)) {
        return undefined;
    }
    const { policy, policy_problems: problems } = value;
    const said = Array.isArray(problems) ? problems.filter((p): p is string => typeof p === "string") : [];
    return {
        policy: isObject(policy) ? (policy as unknown as DataPathPolicy) : undefined,
        problems: said.length === 0 ? undefined : said.join("; "),
    };
}

/** The flow document in a file's text, or why it is not one. */
export function docOf(name: string, text: string): JsonObject | string {
    let parsed: unknown;
    try {
        parsed = readJson(text);
    } catch (error: unknown) {
        return error instanceof NumberError
            ? `${name} is not opened: ${error.message}`
            : `${name} is not JSON, so not a flow to edit`;
    }
    return isObject(parsed) ? (parsed as JsonObject) : `${name} is not a JSON object, so not a flow to edit`;
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
