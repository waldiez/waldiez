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

export interface Api {
    readonly state: () => Promise<FolderState>;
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

/** The server's API, asked with ``token``; ``fetchFn`` is the page's `fetch` unless a test says otherwise. */
export function connect(token: string, fetchFn: typeof fetch = fetch): Api {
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
        read: async name => (await ask(file(name))).text(),
        write: async (name, text, isNew) => {
            await ask(`${file(name)}${isNew ? "?new=1" : ""}`, { method: "PUT", body: text });
        },
    };
}
