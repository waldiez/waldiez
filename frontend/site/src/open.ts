/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Opening a flow: from a file the reader picks or drops, from an address, or
 * from the examples the page ships. Whatever it comes from, it is read as a
 * file would be, and either is a flow or says what is wrong with it.
 */
import { checkFlow, parseFlowText, readJson, type Flow, type JsonObject, type Problem } from "@waldiez/react";

import incident from "../../../tests/flows/incident.waldiez?raw";
import review from "../../../tests/flows/review.waldiez?raw";
import support from "../../../tests/flows/support.waldiez?raw";

/** What opening gave: a flow, or what is wrong with what was opened. */
export type Opened =
    | {
          readonly ok: true;
          readonly flow: Flow;
          /** The flow as the file has it, to edit. */
          readonly doc: JsonObject;
          readonly source: string;
          /** What the loader's checks say about it, which a drawing can show beside it. */
          readonly problems: readonly Problem[];
      }
    | { readonly ok: false; readonly source: string; readonly problems: readonly Problem[] };

/** The example flows, by the name the page offers them under. */
export const EXAMPLES: Readonly<Record<string, string>> = {
    "Draft review": review,
    "Support desk": support,
    "Incident response": incident,
};

/** The text of ``source``, read as a flow. */
export function openText(text: string, source: string): Opened {
    const parsed = parseFlowText(text);
    return parsed.ok
        ? {
              ok: true,
              flow: parsed.flow,
              // A flow is a JSON object: read again as one, the editor's to change.
              doc: readJson(text) as JsonObject,
              source,
              problems: checkFlow(parsed.flow),
          }
        : { ok: false, source, problems: parsed.problems };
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
