/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What this panel uses of the wactorz dashboard's panel host, version 1
 * (wactorz `docs/extensions.md`, "A dashboard tab from a package"). The
 * dashboard hands over more; only this much is relied on.
 */

/** Ends what a host call started. */
export type Stop = () => void;

/** The server's answer to a request: its body, or why not, in words fit to show. */
export type Answer<T> =
    { readonly ok: true; readonly value: T } | { readonly ok: false; readonly error: string };

export interface PanelHost {
    readonly apiVersion: number;
    /** Where within the panel the address points: `#/<panel>/a/b` is `["a", "b"]`. */
    route(): string[];
    onRoute(handler: (path: string[]) => void): Stop;
    navigate(path: string[]): void;
    /**
     * JSON from the server, with a timeout; never rejects. Read as unknown: what
     * comes back is checked, not trusted. ``init`` as `fetch` takes it (a POST's
     * method, headers and body).
     */
    request(path: string, init?: RequestInit): Promise<Answer<unknown>>;
    /** Messages on a topic the dashboard relays to this panel. */
    subscribe(filter: string, handler: (topic: string, payload: unknown) => void): Stop;
}

/** The version of the host this panel is written for. */
export const API_VERSION = 1;
