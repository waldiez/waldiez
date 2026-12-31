/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Opening a flow: from a file the reader picks or drops, from an address, or
 * from the examples the page ships. Whatever it comes from, it is read as a
 * file would be, and either is a flow or says what is wrong with it.
 */
import { parseFlowText, readJson, type JsonObject, type Problem } from "@waldiez/react";

import incident from "../../../tests/flows/incident.waldiez?raw";
import review from "../../../tests/flows/review.waldiez?raw";
import support from "../../../tests/flows/support.waldiez?raw";

/** What opening gave: a flow, or what is wrong with what was opened. */
export type Opened =
    | {
          readonly ok: true;
          /** The flow as the file has it, finished or not, to edit. */
          readonly doc: JsonObject;
          readonly source: string;
      }
    | { readonly ok: false; readonly source: string; readonly problems: readonly Problem[] };

/** The example flows, by the name the page offers them under. */
export const EXAMPLES: Readonly<Record<string, string>> = {
    "Draft review": review,
    "Support desk": support,
    "Incident response": incident,
};

/**
 * The text of ``source``, to edit. A flow not finished yet opens too, as the page lets one be
 * downloaded: the editor says what is wrong with it, where. Text that is not a JSON object,
 * or is a 0.7 file, says why it is not opened.
 */
export function openText(text: string, source: string): Opened {
    const parsed = parseFlowText(text);
    if (parsed.ok) {
        return { ok: true, doc: readJson(text) as JsonObject, source };
    }
    const doc = objectIn(text);
    return doc !== undefined && "schema" in doc
        ? { ok: true, doc, source }
        : { ok: false, source, problems: parsed.problems };
}

/** The JSON object ``text`` holds, if it holds one. */
function objectIn(text: string): JsonObject | undefined {
    try {
        const read = readJson(text);
        return typeof read === "object" && read !== null && !Array.isArray(read)
            ? (read as JsonObject)
            : undefined;
    } catch {
        return undefined; // the problems say why
    }
}

/** A file the reader picked or dropped. */
export async function openFile(file: Blob & { readonly name: string }): Promise<Opened> {
    return openText(await file.text(), file.name);
}

/** The flow at ``address``. */
export async function openAddress(
    address: string,
    fetchText: (url: string) => Promise<Response> = async url => fetch(url),
): Promise<Opened> {
    let response: Response;
    try {
        response = await fetchText(address);
    } catch (error: unknown) {
        return refused(
            address,
            `could not be read: ${error instanceof Error ? error.message : String(error)}`,
        );
    }
    if (!response.ok) {
        return refused(
            address,
            `could not be read: ${String(response.status)} ${response.statusText}`.trimEnd(),
        );
    }
    return openText(await response.text(), address);
}

/** The address a page's location asks to open (`?flow=…`), if any. */
export function askedFor(search: string): string | undefined {
    const asked = new URLSearchParams(search).get("flow");
    return asked === null || asked === "" ? undefined : asked;
}

function refused(source: string, message: string): Opened {
    return { ok: false, source, problems: [{ pointer: "", message, severity: "error" }] };
}
