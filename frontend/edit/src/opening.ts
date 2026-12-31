/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Opening a flow of the folder: a file written there, read and taken as JSON;
 * a file named but not written yet, started as a new flow; a new flow, named
 * for what the reader calls it; or a file from elsewhere, dropped on the page.
 */
import { blankFlow, fileName, NumberError, readJson, type JsonObject } from "@waldiez/react";

import { ApiError, type Api, type FileRead } from "./api";

/** A flow opened: its file's name, whether that is written, and the document, or why there is none. */
export type Opened =
    | { readonly name: string; readonly written: false; readonly doc: JsonObject }
    | { readonly name: string; readonly written: true; readonly doc: JsonObject; readonly version: string }
    | { readonly name: string; readonly written: true; readonly problem: string };

/** The flow on show, and how many openings there have been: each starts the editor afresh. */
export type Shown = Opened & { readonly openings: number };

/** The file ``name`` of the folder whose files are ``files``: read if written, else a new flow named for it. */
export async function openFile(api: Api, files: readonly string[], name: string): Promise<Opened> {
    if (!files.includes(name)) {
        return { name, written: false, doc: blankFlow(name.replace(/\.waldiez$/u, "")) };
    }
    let read: FileRead;
    try {
        read = await api.read(name);
    } catch (error: unknown) {
        return { name, written: true, problem: said(error) };
    }
    const doc = objectOf(name, read.text);
    return typeof doc === "string"
        ? { name, written: true, problem: doc }
        : { name, written: true, doc, version: read.version };
}

/** A new flow called ``called``, in a file named for its id that no file in ``files`` has. */
export function openNew(files: readonly string[], called: string): Opened {
    const doc = blankFlow(called);
    return { name: freeName(files, fileName(doc)), written: false, doc };
}

/**
 * The file ``file``, dropped on the page: a copy of it, not in the folder until
 * saved, under its own name or the next free one; or the folder's own file, when
 * that is what was dropped (the same name, the same flow). A string says why it is neither.
 */
export async function openDropped(api: Api, files: readonly string[], file: File): Promise<Opened | string> {
    let text: string;
    try {
        text = await file.text();
    } catch {
        return `${file.name} cannot be read`; // a folder, or a file gone since
    }
    const doc = objectOf(file.name, text);
    if (typeof doc === "string") {
        return doc;
    }
    if (files.includes(file.name)) {
        const there = await openFile(api, files, file.name);
        if ("version" in there && JSON.stringify(there.doc) === JSON.stringify(doc)) {
            return there;
        }
    }
    // The folder takes no hidden file, and only .waldiez ones.
    const base = file.name.replace(/\.(waldiez|json)$/u, "").replace(/^\.+/u, "");
    return { name: freeName(files, `${base === "" ? "flow" : base}.waldiez`), written: false, doc };
}

/** ``wanted``, a file's name, or with the first number after it that makes one ``files`` does not have. */
export function freeName(files: readonly string[], wanted: string): string {
    const base = wanted.replace(/\.waldiez$/u, "");
    let name = wanted;
    for (let n = 2; files.includes(name); n++) {
        name = `${base}-${String(n)}.waldiez`;
    }
    return name;
}

/** The text of the file ``name`` as JSON, or why it is no object to edit (one that saving would change included). */
function objectOf(name: string, text: string): JsonObject | string {
    const notAFlow = `${name} is not a JSON object, so not a flow to edit`;
    let data: unknown;
    try {
        data = readJson(text);
    } catch (error: unknown) {
        return error instanceof NumberError ? `${name} is not opened: ${error.message}` : notAFlow;
    }
    return typeof data === "object" && data !== null && !Array.isArray(data)
        ? (data as JsonObject)
        : notAFlow;
}

/** What went wrong, in words for the reader. */
export function said(error: unknown): string {
    return error instanceof ApiError ? error.message : `something went wrong: ${String(error)}`;
}
