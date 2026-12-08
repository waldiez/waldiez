/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the page asks of the server `waldiez edit` started (`waldiez/edit/server.py`):
 * the folder's state, and its flow files read and written, each request with
 * the token the page's address carries.
 */
import type { DataPathPolicy } from "@waldiez/react";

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
}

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
    /** Opens the run socket, telling ``listener`` what it says. */
    readonly runs: (listener: RunListener) => RunLink;
    readonly read: (name: string) => Promise<string>;
    /** Writes ``text`` as the file ``name``; with ``isNew``, only if no file has the name. */
    readonly write: (name: string, text: string, isNew: boolean) => Promise<void>;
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
    const ask = async (path: string, init: RequestInit = {}): Promise<Response> => {
        let response: Response;
        try {
            response = await fetchFn(path, { ...init, headers: { [TOKEN_HEADER]: token } });
        } catch {
            throw new ApiError("the server cannot be reached: is waldiez edit still running?");
        }
        if (!response.ok) {
            const said = await response.text();
            throw new ApiError(said === "" ? `the server answered ${String(response.status)}` : said);
        }
        return response;
    };
    const file = (name: string): string => `./api/files/${encodeURIComponent(name)}`;
    return {
        state: async () => (await (await ask("./api/state")).json()) as FolderState,
        tools: async () => (await (await ask("./api/tools")).json()) as unknown,
        read: async name => (await ask(file(name))).text(),
        write: async (name, text, isNew) => {
            await ask(`${file(name)}${isNew ? "?new=1" : ""}`, { method: "PUT", body: text });
        },
        runs: listener => openRuns(runsAddress(base, token), socket, listener),
    };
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
