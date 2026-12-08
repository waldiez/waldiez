/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** The document as a file: its name, and the reader's download of it. */
import type { JsonObject } from "../flow";

/** The file a document is saved as: named for the flow's id, else `flow.waldiez`. */
export function fileName(doc: JsonObject): string {
    const id = doc["id"];
    return `${typeof id === "string" && id !== "" ? id : "flow"}.waldiez`;
}

/** Saves ``doc`` as the reader's download, as `fileName` names it. */
export function download(doc: JsonObject): void {
    const blob = new Blob([`${JSON.stringify(doc, null, 2)}\n`], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = fileName(doc);
    link.click();
    URL.revokeObjectURL(url);
}
