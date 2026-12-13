/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the page asks of the server `waldiez edit` started (`waldiez/edit/server.py`):
 * the folder's state, and its flow files read and written, each request with
 * the token the page's address carries.
 */
import type { DataPathPolicy, JsonObject } from "@waldiez/react";

/** The folder, as the server says it. */
export interface FolderState {
    /** The folder's name. */
    readonly folder: string;
    /** Its flow files, by name. */
    readonly files: readonly string[];
    /** The file to open first, which may not be written yet; null: none. */
    readonly opened: string | null;
    /** How a flow runner here judges flows (`WALDIEZ_*`); null when they cannot be read. */
    readonly policy: DataPathPolicy | null;
    /** Why the settings cannot be read, each naming its variable. */
    readonly policy_problems: readonly string[];
}

/** A request the server refused, or could not be reached for: said for the reader. */
export class ApiError extends Error {
    override readonly name = "ApiError";

    /** ``changed``: a save refused because the file changed since the version it was made over. */
    constructor(
        message: string,
        readonly changed = false,
    ) {
        super(message);
    }
}

/** A file's text, and its version: what a save over it names. */
export interface FileRead {
    readonly text: string;
    readonly version: string;
}

/** The version a save over whatever the file now is names. */
export const ANY_VERSION = "*";

/** The page's end of the run socket (`waldiez/edit/runs.py`). */
export interface RunLink {
    /** Sends a message; one sent before the socket is open goes once it is. */
    readonly send: (message: Readonly<Record<string, unknown>>) => void;
    readonly close: () => void;
}

/** Told what the run socket says, and when it is gone. */
export interface RunListener {
    readonly heard: (message: unknown) => void;
    readonly lost: () => void;
}

export interface Api {
    readonly state: () => Promise<FolderState>;
    /** This machine's tool catalog, as the server sends it (`waldiez/tools/catalog.py`). */
    readonly tools: () => Promise<unknown>;
    /** The folder `waldiez export` makes of ``doc``, zipped, as the server sends it (`downloadExport` saves it). */
    readonly exported: (doc: JsonObject) => Promise<unknown>;
    /** Opens the run socket, telling ``listener`` what it says. */
    readonly runs: (listener: RunListener) => RunLink;
    readonly read: (name: string) => Promise<FileRead>;
    /**
     * Writes ``text`` as the file ``name`` over the version ``over`` (`ANY_VERSION`:
     * whatever is there), or with null only if no file has the name; resolves to
     * the version written. A file changed since is refused (`ApiError.changed`).
     */
    readonly write: (name: string, text: string, over: string | null) => Promise<string>;
}

/** The header the token goes back in (`TOKEN_HEADER`). */
export const TOKEN_HEADER = "X-Waldiez-Token";

/** The token the page's address carries, if any. */
export function tokenOf(search: string): string | undefined {
    const token = new URLSearchParams(search).get("token");
    return token === null || token === "" ? undefined : token;
}

/** Makes a WebSocket to an address: the browser's, unless a test says otherwise. */
export type SocketMaker = (url: string) => WebSocket;

/**
 * The server's API, asked with ``token``. ``fetchFn``, ``socket`` and ``base``
 * (the page's address) are the browser's unless a test says otherwise.
 */
export function connect(
    token: string,
    fetchFn: typeof fetch = fetch,
    socket: SocketMaker = url => new WebSocket(url),
    base: string = window.location.href,
): Api {
    const ask = async (
        path: string,
        init: RequestInit = {},
        headers: Readonly<Record<string, string>> = {},
    ): Promise<Response> => {
        let response: Response;
        try {
            response = await fetchFn(path, { ...init, headers: { ...headers, [TOKEN_HEADER]: token } });
        } catch {
            throw new ApiError("the server cannot be reached: is waldiez edit still running?");
        }
        if (!response.ok) {
            const said = await response.text();
            throw new ApiError(
                said === "" ? `the server answered ${String(response.status)}` : said,
                response.status === PRECONDITION_FAILED,
            );
        }
        return response;
    };
    const file = (name: string): string => `./api/files/${encodeURIComponent(name)}`;
    return {
        state: async () => (await (await ask("./api/state")).json()) as FolderState,
        tools: async () => (await (await ask("./api/tools")).json()) as unknown,
        exported: async doc =>
            (await (
                await ask("./api/export", { method: "POST", body: JSON.stringify(doc) })
            ).json()) as unknown,
        read: async name => {
            const response = await ask(file(name));
            return { text: await response.text(), version: versionOf(response) };
        },
        write: async (name, text, over) => {
            const headers: Record<string, string> = over === null ? {} : { "If-Match": quoted(over) };
            const path = `${file(name)}${over === null ? "?new=1" : ""}`;
            return versionOf(await ask(path, { method: "PUT", body: text }, headers));
        },
        runs: listener => openRuns(runsAddress(base, token), socket, listener),
    };
}

/** The status a save over a version the file no longer is gets. */
const PRECONDITION_FAILED = 412;

/** The version a response names in its ``ETag``, unquoted; empty when it names none. */
function versionOf(response: Response): string {
    return (response.headers.get("ETag") ?? "").replace(/^"|"$/gu, "");
}

/** A version as ``If-Match`` names it: quoted, but for `ANY_VERSION`. */
function quoted(version: string): string {
    return version === ANY_VERSION ? version : `"${version}"`;
}

/** The run socket's address: this page's server, ``ws:`` for ``http:``; a WebSocket takes no header, so the token is in it. */
export function runsAddress(base: string, token: string): string {
    const url = new URL("./api/run", base);
    url.protocol = url.protocol === "https:" ? "wss:" : "ws:";
    url.search = new URLSearchParams({ token }).toString();
    return url.toString();
}

function openRuns(url: string, socket: SocketMaker, listener: RunListener): RunLink {
    const ws = socket(url);
    const queued: string[] = [];
    ws.addEventListener("open", () => {
        for (const text of queued.splice(0)) {
            ws.send(text);
        }
    });
    ws.addEventListener("message", (event: MessageEvent<unknown>) => {
        if (typeof event.data !== "string") {
            return;
        }
        let message: unknown;
        try {
            message = JSON.parse(event.data);
        } catch {
            return; // the server sends JSON only: anything else is not from it
        }
        listener.heard(message);
    });
    ws.addEventListener("close", () => {
        listener.lost();
    });
    return {
        send: message => {
            const text = JSON.stringify(message);
            if (ws.readyState === WebSocket.OPEN) {
                ws.send(text);
            } else {
                queued.push(text);
            }
        },
        close: () => {
            ws.close();
        },
    };
}
