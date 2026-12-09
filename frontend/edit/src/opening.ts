/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Opening a flow of the folder: a file written there, read and taken as JSON;
 * a file named but not written yet, started as a new flow; or a new flow,
 * named for what the reader calls it.
 */
import { blankFlow, fileName, type JsonObject } from "@waldiez/react";

import { ApiError, type Api, type FileRead } from "./api";

/** A flow opened: its file's name, whether that is written, and the document, or why there is none. */
export type Opened =
    | { readonly name: string; readonly written: false; readonly doc: JsonObject }
    | { readonly name: string; readonly written: true; readonly doc: JsonObject; readonly version: string }
    | { readonly name: string; readonly written: true; readonly problem: string };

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
    const doc = objectOf(read.text);
    return doc === undefined
        ? { name, written: true, problem: `${name} is not a JSON object, so not a flow to edit` }
        : { name, written: true, doc, version: read.version };
}

/** A new flow called ``called``, in a file named for its id that no file in ``files`` has. */
export function openNew(files: readonly string[], called: string): Opened {
    const doc = blankFlow(called);
    const base = fileName(doc).replace(/\.waldiez$/u, "");
    let name = `${base}.waldiez`;
    for (let n = 2; files.includes(name); n++) {
        name = `${base}-${String(n)}.waldiez`;
    }
    return { name, written: false, doc };
}

/** The text as JSON, when it is an object. */
function objectOf(text: string): JsonObject | undefined {
    let data: unknown;
    try {
        data = JSON.parse(text);
    } catch {
        return undefined;
    }
    return typeof data === "object" && data !== null && !Array.isArray(data)
        ? (data as JsonObject)
        : undefined;
}

/** What went wrong, in words for the reader. */
export function said(error: unknown): string {
    return error instanceof ApiError ? error.message : `something went wrong: ${String(error)}`;
}
