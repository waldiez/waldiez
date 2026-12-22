/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Run, and "Run this flow" for a host that runs none: the file to download, what to set
 * first, and the commands for the file, each with a button that copies it.
 * Escape or Close shuts it.
 */
import { useEffect, useId, useRef, useState, type ReactElement } from "react";

import { actorsAsked, type Flow, type JsonObject, type Problem } from "../flow";
import { download, fileName } from "./download";
import type { EditorHost } from "./host";
import { settings, ways, type Way } from "./running";

export interface RunButtonProps extends Omit<RunThisFlowProps, "onClose" | "refused"> {
    /** What a flow runner would refuse of the flow, when it loads. */
    readonly refused: readonly Problem[] | undefined;
    /** The host, whose run Run is; with none, or one that runs nothing, Run opens "Run this flow". */
    readonly host: EditorHost | undefined;
}

/** Run: the host's, given a flow that loads; else "Run this flow", whatever the document is. */
export function RunButton({ host, refused, ...shown }: RunButtonProps): ReactElement {
    const [explaining, setExplaining] = useState(false);
    const whyId = useId();
    const onRun = host?.onRun;
    const { doc, flow } = shown;
    // The host's run takes a flow that loads; with no host run, the button explains instead.
    const act = runAction(onRun, doc, flow, () => {
        setExplaining(true);
    });
    return (
        <>
            <button
                type="button"
                disabled={act === undefined}
                aria-describedby={act === undefined ? whyId : undefined}
                onClick={act}
            >
                Run
            </button>
            {act === undefined && (
                <span id={whyId} className="wz-run-why">
                    Fix the errors under Problems to run it
                </span>
            )}
            {explaining && (
                <RunThisFlow
                    {...shown}
                    refused={refused?.length}
                    onClose={() => {
                        setExplaining(false);
                    }}
                />
            )}
        </>
    );
}

/** What Run does: the host's run of a flow that loads (none while it does not), or ``explain`` with no host run. */
function runAction(
    onRun: EditorHost["onRun"],
    doc: JsonObject,
    flow: Flow | undefined,
    explain: () => void,
): (() => void) | undefined {
    if (onRun === undefined) {
        return explain;
    }
    if (flow === undefined) {
        return undefined;
    }
    return () => {
        onRun(doc, flow);
    };
}

export interface RunThisFlowProps {
    /** The document as it is now: the file the commands name. */
    readonly doc: JsonObject;
    /** The flow, when the document loads as one; else the commands are said without what it needs. */
    readonly flow: Flow | undefined;
    /** What a flow runner would refuse of it, when it loads; and by whose settings. */
    readonly refused: number | undefined;
    readonly judgedBy: string;
    readonly onClose: () => void;
}

export function RunThisFlow({ doc, flow, refused, judgedBy, onClose }: RunThisFlowProps): ReactElement {
    const dialogRef = useRef<HTMLDialogElement>(null);
    const titleId = useId();
    useEffect(() => {
        dialogRef.current?.showModal();
    }, []);
    const file = fileName(doc);
    return (
        <dialog ref={dialogRef} className="wz-run" aria-labelledby={titleId} onClose={onClose}>
            <h2 id={titleId}>Run this flow</h2>
            <p>
                This page designs and checks flows, and runs none. Download the file, then run it where
                waldiez is installed.
            </p>
            <p>
                <button
                    type="button"
                    onClick={() => {
                        download(doc);
                    }}
                >
                    Download {file}
                </button>
            </p>
            {flow === undefined ? (
                <p className="wz-run-warn">
                    It has problems to fix first, listed under Problems: none of these runs it as it is.
                </p>
            ) : (
                <Needs flow={flow} />
            )}
            <h3>Commands</h3>
            <ol className="wz-run-ways">
                {ways(file, flow).map(way => (
                    <WayItem key={way.says} way={way} />
                ))}
            </ol>
            {refused !== undefined && (
                <p>
                    A flow runner on a running wactorz takes a flow as data.{" "}
                    {refused === 0
                        ? `By ${judgedBy}, it would take this one.`
                        : `By ${judgedBy}, it would refuse this one: ${refused === 1 ? "one reason" : `${refused} reasons`}, listed under Problems.`}
                </p>
            )}
            <p className="wz-run-close">
                <button
                    type="button"
                    onClick={() => {
                        dialogRef.current?.close();
                    }}
                >
                    Close
                </button>
            </p>
        </dialog>
    );
}

function Needs({ flow }: { readonly flow: Flow }): ReactElement {
    const keys = settings(flow);
    const actors = actorsAsked(flow);
    const tools = Object.keys(flow.tools ?? {}).length > 0;
    return (
        <>
            <h3>What it needs first</h3>
            {keys.length === 0 && actors.length === 0 && !tools ? (
                <p>Nothing: no keys to set, and no actors to ask.</p>
            ) : (
                <ul className="wz-run-needs">
                    {keys.map(setting => (
                        <li key={setting.says}>
                            {setting.variables.map((v, i) => (
                                <span key={v}>
                                    {i > 0 && " or "}
                                    <code>{v}</code>
                                </span>
                            ))}
                            : {setting.says}
                        </li>
                    ))}
                    {actors.length > 0 && (
                        <li>
                            the wactorz {actors.length === 1 ? "actor" : "actors"} it asks, running:{" "}
                            {actors.map((actor, i) => (
                                <span key={actor}>
                                    {i > 0 && ", "}
                                    <code>{actor}</code>
                                </span>
                            ))}
                        </li>
                    )}
                    {tools && (
                        <li>
                            what its tools read, which their code declares: the export lists it in its
                            folder&apos;s <code>.env.example</code>
                        </li>
                    )}
                </ul>
            )}
        </>
    );
}

function WayItem({ way }: { readonly way: Way }): ReactElement {
    return (
        <li>
            <p>{way.says}</p>
            {way.command === undefined ? (
                <p className="wz-run-not">{way.not}</p>
            ) : (
                <Command line={way.command} />
            )}
        </li>
    );
}

/** What a copy button says: ready, done, or that the page may not copy (then the reader selects the line). */
type Copying = "Copy" | "Copied" | "Select it to copy";

function Command({ line }: { readonly line: string }): ReactElement {
    const [copying, setCopying] = useState<Copying>("Copy");
    return (
        <div className="wz-run-command">
            <code>{line}</code>
            <button
                type="button"
                aria-label={`Copy ${line}`}
                onClick={() => {
                    // A page served over plain http has no clipboard: reaching for it throws, and is said as a refusal.
                    Promise.resolve()
                        .then(async () => navigator.clipboard.writeText(line))
                        .then(
                            () => {
                                setCopying("Copied");
                            },
                            () => {
                                setCopying("Select it to copy");
                            },
                        );
                }}
            >
                {copying}
            </button>
        </div>
    );
}
