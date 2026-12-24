/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** The document as a file, or its exported folder: each saved as the reader's download. */
import type { JsonObject } from "../flow";
import { VERSION } from "../version";

/** The file a document is saved as: named for the flow's id, else `flow.waldiez`. */
export function fileName(doc: JsonObject): string {
    const id = doc["id"];
    return `${typeof id === "string" && id !== "" ? id : "flow"}.waldiez`;
}

/**
 * ``doc`` as the text of its file, saying which waldiez wrote it (`version`, beside `schema`).
 * The document itself is not changed: a save is not a step to undo.
 */
export function fileText(doc: JsonObject): string {
    const written = { schema: doc["schema"], version: "", ...doc };
    written.version = VERSION;
    return `${JSON.stringify(written, null, 2)}\n`;
}

/** Saves ``doc`` as the reader's download, as `fileName` names it. */
export function download(doc: JsonObject): void {
    saveAs(new Blob([fileText(doc)], { type: "application/json" }), fileName(doc));
}

/**
 * Saves the folder a server exported a flow to (`waldiez.export.Zipped.to_json`)
 * as the reader's download; what to say of it, the exporter's warnings included.
 */
export function downloadExport(answer: unknown): string {
    const exported = exportedOf(answer);
    if (exported === undefined) {
        return "Not exported: the server's answer is not a folder";
    }
    const { file, bytes, warnings } = exported;
    saveAs(new Blob([bytes], { type: "application/zip" }), file);
    return [`Exported as ${file}`, ...warnings].join("; ");
}

interface Exported {
    readonly file: string;
    readonly bytes: Uint8Array<ArrayBuffer>;
    readonly warnings: readonly string[];
}

function exportedOf(answer: unknown): Exported | undefined {
    if (typeof answer !== "object" || answer === null) {
        return undefined;
    }
    const { file, zip, warnings } = answer as Readonly<Record<string, unknown>>;
    if (typeof file !== "string" || typeof zip !== "string") {
        return undefined;
    }
    const said = Array.isArray(warnings) ? warnings.filter(w => typeof w === "string") : [];
    return { file, bytes: Uint8Array.from(atob(zip), char => char.charCodeAt(0)), warnings: said };
}

function saveAs(blob: Blob, name: string): void {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
}
