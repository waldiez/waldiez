/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * How a run panel reaches what runs its flows (`waldiez/edit/runs.py`'s session, whose messages
 * these are): `waldiez edit`'s socket, or whatever another host has in its place.
 */

/** The panel's end of the link. */
export interface RunLink {
    /** Sends a message; one sent before the link is open goes once it is. */
    readonly send: (message: Readonly<Record<string, unknown>>) => void;
    readonly close: () => void;
}

/** Told what the link says, and when it is gone. */
export interface RunListener {
    readonly heard: (message: unknown) => void;
    readonly lost: () => void;
}
