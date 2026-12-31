/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What the page says below its bar: a file changed outside it, changes about to be lost, settings not read. */
import type { ReactElement } from "react";

/** What became of the open flow's file outside the page. */
export type Outside = "changed" | "deleted";

export function ChangedOutside({
    name,
    outside,
    onOverwrite,
    onReopen,
}: {
    readonly name: string;
    readonly outside: Outside;
    readonly onOverwrite: () => void;
    readonly onReopen: () => void;
}): ReactElement {
    if (outside === "deleted") {
        return (
            <div className="wz-edit-leaving" role="alert">
                <span>{name} was deleted outside this page since it was opened.</span>
                <button type="button" onClick={onOverwrite}>
                    Write it again
                </button>
            </div>
        );
    }
    return (
        <div className="wz-edit-leaving" role="alert">
            <span>
                {name} was changed outside this page since it was opened. Download keeps a copy of yours.
            </span>
            <button type="button" onClick={onOverwrite}>
                Save over it
            </button>
            <button type="button" onClick={onReopen}>
                Open it as it is now
            </button>
        </div>
    );
}

export function Leaving({
    name,
    unsaved,
    going,
    onLeave,
    onStay,
}: {
    readonly name: string | undefined;
    readonly unsaved: boolean;
    /** Whether a run of it is going, which stops when it is left. */
    readonly going: boolean;
    readonly onLeave: () => void;
    readonly onStay: () => void;
}): ReactElement {
    return (
        <div className="wz-edit-leaving" role="alert">
            <span>
                {unsaved ? <>{name} has changes not saved.</> : null}
                {going ? " Its run is still going, and stops if you leave." : null}
            </span>
            <button type="button" onClick={onLeave}>
                {unsaved ? "Discard them" : "Stop the run"}
            </button>
            <button type="button" onClick={onStay}>
                {unsaved ? "Keep editing" : "Stay"}
            </button>
        </div>
    );
}

/** Why this machine's settings were not read, when they were not: the defaults judge instead. */
export function PolicyNote({ problems }: { readonly problems: readonly string[] }): ReactElement | null {
    if (problems.length === 0) {
        return null;
    }
    const why = problems.join("; ");
    return (
        <p className="wz-edit-note">
            {`This machine's WALDIEZ_* settings cannot be read (${why}), so a flow runner's defaults judge the flow.`}
        </p>
    );
}
