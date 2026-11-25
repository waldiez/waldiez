/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the server says runs here (`GET /api/waldiez/flows`, `waldiez/ext`),
 * read as untrusted data: each entry's flow is checked as any file is, and one
 * that is not a flow is kept with what is wrong with it.
 */
import { parseFlow, type Flow, type Problem } from "@waldiez/react";

/** Where the list of flow agents is read from. */
export const FLOWS_ROUTE = "/api/waldiez/flows";

/** One flow agent running here. */
export type Listed =
    | { readonly agent: string; readonly ok: true; readonly flow: Flow }
    | { readonly agent: string; readonly ok: false; readonly problems: readonly Problem[] };

/** The flow agents in the server's answer, by name, in its order. */
export function readListing(value: unknown): Listed[] {
    const flows = isObject(value) ? value["flows"] : undefined;
    if (!Array.isArray(flows)) {
        return [];
    }
    return flows.flatMap((entry: unknown): Listed[] => {
        if (!isObject(entry) || typeof entry["agent"] !== "string" || entry["agent"] === "") {
            return [];
        }
        const agent = entry["agent"];
        const parsed = parseFlow(entry["flow"]);
        return [
            parsed.ok
                ? { agent, ok: true, flow: parsed.flow }
                : { agent, ok: false, problems: parsed.problems },
        ];
    });
}

/** The flow agent an events topic is of (`waldiez/<agent>/turns`), if it is one. */
export function agentOf(topic: string): string | undefined {
    const [root, agent, leaf, ...rest] = topic.split("/");
    return root === "waldiez" && leaf === "turns" && rest.length === 0 && agent !== undefined && agent !== ""
        ? agent
        : undefined;
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
