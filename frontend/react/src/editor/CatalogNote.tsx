/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the host's catalog says of the registered tool or named server a tool
 * names: what it is, what it needs set and whether that is set there, or that
 * the catalog has no such name, so the runner would not find it.
 */
import type { ReactElement } from "react";

import { useCatalog, type CatalogEntry, type CatalogNeed } from "./catalog";

export interface CatalogNoteProps {
    /** Where in the catalog the name is: its registered tools, or its named servers. */
    readonly section: "tools" | "servers";
    readonly name: string | undefined;
}

export function CatalogNote({ section, name }: CatalogNoteProps): ReactElement | null {
    const catalog = useCatalog();
    if (catalog === undefined || name === undefined || name === "") {
        return null;
    }
    const entry = catalog[section].find(e => e.name === name);
    if (entry === undefined) {
        const what = section === "tools" ? "registered tool" : "named server";
        const why = catalog.problem === undefined ? "" : ` (${catalog.problem})`;
        return (
            <p className="wz-catalog wz-catalog-missing">
                No {what} “{name}” in this machine's catalog{why}: a run here would not find it.
            </p>
        );
    }
    return <Known entry={entry} lists={section === "servers"} />;
}

function Known({ entry, lists }: { readonly entry: CatalogEntry; readonly lists: boolean }): ReactElement {
    return (
        <div className={entry.problem === undefined ? "wz-catalog" : "wz-catalog wz-catalog-missing"}>
            {entry.description === undefined ? null : <p>{entry.description}</p>}
            {lists && entry.tools.length > 0 ? <p>Its tools: {entry.tools.join(", ")}.</p> : null}
            {entry.needs.map(need => (
                <p key={need.variables.join(" ")}>{needText(need)}</p>
            ))}
            {entry.problem === undefined ? null : <p>Cannot be used here: {entry.problem}</p>}
        </div>
    );
}

function needText(need: CatalogNeed): string {
    const names = need.variables.join(" or ");
    return need.set ? `Needs ${names}: set here.` : `Needs ${names}: not set here.`;
}
