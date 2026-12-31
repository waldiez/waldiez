/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act } from "@testing-library/react";
import type { RunLink, RunListener } from "@waldiez/react";

import { ANY_VERSION, ApiError, type Api, type FileRead, type FolderState } from "../edit/src/api";

/** A folder held in memory, as the server would answer for it. */
export class Memory implements Api {
    readonly written = new Map<string, string>();
    /** Each file's version: a new one at each write. */
    readonly versions = new Map<string, string>();
    private writes = 0;
    refuseWrites: string | undefined;
    /** What the page sent over the run socket, and the socket's listener, once it is opened. */
    readonly sent: Readonly<Record<string, unknown>>[] = [];
    listener: RunListener | undefined;
    sockets = 0;
    closed = 0;

    constructor(
        files: Record<string, string>,
        private readonly extra: Partial<FolderState> = {},
    ) {
        for (const [name, text] of Object.entries(files)) {
            this.put(name, text);
        }
    }

    /** What the server says the tool catalog is. */
    catalog: unknown = { tools: [], servers: [], problem: null };

    readonly tools = async (): Promise<unknown> => Promise.resolve(this.catalog);

    /** The documents exported, and why an export is refused, when it is. */
    readonly exports: unknown[] = [];
    refuseExport: string | undefined;

    readonly exported = async (doc: unknown): Promise<unknown> => {
        this.exports.push(doc);
        return this.refuseExport === undefined
            ? Promise.resolve({ file: "draft-review.zip", zip: btoa("PK"), warnings: [] })
            : Promise.reject(new ApiError(this.refuseExport));
    };

    /** Whether the folder cannot be read now. */
    unreadable = false;

    readonly state = async (): Promise<FolderState> =>
        this.unreadable
            ? Promise.reject(new ApiError("the server cannot be reached"))
            : Promise.resolve({
                  folder: "flows",
                  files: [...this.written.keys()].sort(),
                  opened: null,
                  policy: null,
                  policy_problems: [],
                  ...this.extra,
              });

    readonly read = async (name: string): Promise<FileRead> =>
        Promise.resolve({ text: this.written.get(name) ?? "", version: this.versions.get(name) ?? "" });

    /** The file ``name`` written, here or elsewhere: its version is new. */
    put(name: string, text: string): string {
        this.writes += 1;
        const version = `v${String(this.writes)}`;
        this.written.set(name, text);
        this.versions.set(name, version);
        return version;
    }

    readonly runs = (listener: RunListener): RunLink => {
        this.listener = listener;
        this.sockets += 1;
        return {
            send: message => {
                this.sent.push(message);
            },
            close: () => {
                this.closed += 1;
            },
        };
    };

    /** The server says ``message`` over the run socket. */
    say(message: unknown): void {
        act(() => {
            this.listener?.heard(message);
        });
    }

    /** The file ``name`` deleted elsewhere. */
    remove(name: string): void {
        this.written.delete(name);
        this.versions.delete(name);
    }

    /** What each write waits for before it is made. */
    held: Promise<void> = Promise.resolve();

    readonly write = async (name: string, text: string, over: string | null): Promise<string> => {
        await this.held;
        if (this.refuseWrites !== undefined) {
            return Promise.reject(new ApiError(this.refuseWrites));
        }
        if (over === null && this.written.has(name)) {
            return Promise.reject(new ApiError(`'${name}' is already in this folder`, "taken"));
        }
        if (over !== null && over !== ANY_VERSION && this.versions.get(name) !== over) {
            return Promise.reject(
                new ApiError(`${name} was changed outside this page since it was opened`, "changed"),
            );
        }
        return Promise.resolve(this.put(name, text));
    };
}
