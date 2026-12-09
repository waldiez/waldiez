/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * How to run a flow yourself, as "Run this flow" says it: what to set first and
 * the commands for its file. The CLI's commands are `waldiez edit`, `validate`,
 * `export` and `run` (`waldiez/cli`); what a flow needs is `waldiez.env_needs`,
 * of which the models' part is told here (`modelNeeds`'s keys, by provider).
 */
import { own, PROVIDER_KEYS, providerExtras, usesSystemModel, type Flow } from "../flow";

/** One thing to set before a run: what it is for, and the variables (any one will do). */
export interface Setting {
    readonly says: string;
    readonly variables: readonly string[];
}

/** One way to run or check the flow: what it does, and its command, or why it is not for this flow. */
export interface Way {
    readonly says: string;
    readonly command?: string;
    readonly not?: string;
}

/** ``text`` as one shell word: as it is when it needs no quoting, else in single quotes. */
export function shellWord(text: string): string {
    return /^[\w./-]+$/u.test(text) ? text : `'${text.replaceAll("'", `'"'"'`)}'`;
}

/** The keys to set: one per provider, naming the models that use it, then the system's model. */
export function settings(flow: Flow): Setting[] {
    const byProvider = new Map<string, { models: string[]; variables: readonly string[] }>();
    for (const [mid, model] of Object.entries(flow.models ?? {})) {
        const variables = own(PROVIDER_KEYS, model.provider);
        if (variables === undefined) {
            continue;
        }
        const seen = byProvider.get(model.provider);
        if (seen === undefined) {
            byProvider.set(model.provider, { models: [mid], variables });
        } else {
            seen.models.push(mid);
        }
    }
    const found: Setting[] = [...byProvider].map(([provider, { models, variables }]) => ({
        says: `the ${provider} key, for ${models.length === 1 ? "model" : "models"} ${models.join(", ")}`,
        variables,
    }));
    if (usesSystemModel(flow)) {
        found.push(
            {
                says: "the provider wactorz runs with, for what names no model of its own (or --llm; else anthropic)",
                variables: ["LLM_PROVIDER"],
            },
            { says: "its model (or --model; else wactorz's default for it)", variables: ["LLM_MODEL"] },
            { says: "its key, where the provider's own variable is not set", variables: ["LLM_API_KEY"] },
        );
    }
    return found;
}

/** The ids of the wactorz actors the flow's `agent` participants ask, each once. */
export function actorsAsked(flow: Flow): string[] {
    const actors = Object.values(flow.participants).flatMap(p => (p.kind === "agent" ? [p.actor] : []));
    return [...new Set(actors)];
}

/**
 * The waldiez that reads these flows: 0.8 or later. A bound that names a
 * pre-release lets pip install one (0.8 is one until released); a bare
 * `waldiez` would install the last release, 0.7, which reads none of them.
 */
export const WALDIEZ_SINCE = ">=0.8.0a0";

/** The install command: waldiez (with MCP's client when a tool is an MCP server) and the providers' wactorz extras. */
export function install(flow: Flow | undefined): string {
    const mcp = flow !== undefined && Object.values(flow.tools ?? {}).some(t => t.kind === "mcp");
    const extras = flow === undefined ? [] : providerExtras(flow).map(e => `"wactorz[${e}]"`);
    return ["pip install", `"waldiez${mcp ? "[mcp]" : ""}${WALDIEZ_SINCE}"`, ...extras].join(" ");
}

/** The ways to check and run the flow saved as ``file``, in the order to try them. */
export function ways(file: string, flow: Flow | undefined): Way[] {
    const name = shellWord(file);
    const asked = flow === undefined ? [] : actorsAsked(flow);
    const here: Way =
        asked.length === 0
            ? {
                  says: "Run it once, here, answering for its people at the terminal",
                  command: `waldiez run ${name}`,
              }
            : {
                  says: "Run it once, here",
                  not: `not for this flow: it asks wactorz actors (${asked.join(", ")}), and a run here has none`,
              };
    return [
        { says: "Install waldiez", command: install(flow) },
        { says: "Edit it on your own machine, saving into its folder", command: `waldiez edit ${name}` },
        { says: "Check it as waldiez loads it", command: `waldiez validate ${name}` },
        here,
        {
            says: "Run it on a wactorz started for it, and follow it there",
            command: `waldiez run --wactorz ${name}`,
        },
        {
            says: "Export it as an agent folder for any wactorz or node; it says how to start the folder",
            command: `waldiez export ${name}`,
        },
    ];
}
