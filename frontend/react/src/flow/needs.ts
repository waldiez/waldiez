/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a flow needs from where it runs that the flow itself can tell: its
 * models' keys (a port of `waldiez.flow.needs.model_needs`), whether a run can
 * call the system's model (`uses_system_model`), and the wactorz extras its
 * models' providers are installed with (`waldiez.export.texts.provider_extras`).
 *
 * A tool's needs are not here: they are declared in its code, which only the
 * machine it runs on has (`waldiez export` lists them in `.env.example`).
 */
import { modelFor, own } from "./rules";
import { targetsOf } from "./walk";
import type { Flow, Id } from "./types";

/** The variables each provider's key is read from, as wactorz reads them. */
export const PROVIDER_KEYS: Readonly<Record<string, readonly string[]>> = {
    anthropic: ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"],
    openai: ["OPENAI_API_KEY"],
    gemini: ["GEMINI_API_KEY", "GOOGLE_API_KEY"],
    nim: ["NIM_API_KEY", "NVIDIA_API_KEY"],
};

/** The wactorz extra that installs each provider's client. */
export const PROVIDER_EXTRAS: Readonly<Record<string, string>> = {
    anthropic: "anthropic",
    openai: "openai",
    nim: "openai",
    gemini: "google",
};

/** One variable to set (any one of `variables`), what in the flow needs it, and the provider it is for. */
export interface Need {
    readonly pointer: string;
    readonly variables: readonly string[];
    readonly provider: string;
}

/** The keys of the providers the flow's models use, in the order the models are. */
export function modelNeeds(flow: Flow): Need[] {
    return Object.entries(flow.models ?? {}).flatMap(([mid, model]) => {
        const variables = own(PROVIDER_KEYS, model.provider);
        return variables === undefined
            ? []
            : [{ pointer: `/models/${mid}/provider`, variables, provider: model.provider }];
    });
}

/** A need as the Python side prints it: `<pointer>: <variable> or <variable>`. */
export function needText(need: Need): string {
    return `${need.pointer}: ${need.variables.join(" or ")}`;
}

/** Every model reference a run can follow (`Flow.model_refs`; undefined: the default). */
export function modelRefs(flow: Flow): (Id | undefined)[] {
    const refs: (Id | undefined)[] = Object.values(flow.participants).flatMap(p =>
        p.kind === "llm" ? [p.model] : [],
    );
    for (const conv of Object.values(flow.conversations)) {
        for (const [, tgt] of targetsOf(conv)) {
            if (tgt.kind === "choose" && "model" in tgt.by) {
                refs.push(tgt.by.model);
            }
        }
        const summary = conv.result?.summary;
        if (summary !== undefined) {
            refs.push(summary.model);
        }
    }
    return refs;
}

/**
 * Whether a run can call the system's model: when something names a model of
 * provider `system`, or names none and the flow has no `default` model.
 */
export function usesSystemModel(flow: Flow): boolean {
    return modelRefs(flow).some(ref => {
        const found = modelFor(flow, ref);
        return found === undefined || found[1].provider === "system";
    });
}

/** The wactorz extras the flow's models need installed, sorted, each once. */
export function providerExtras(flow: Flow): string[] {
    const extras = Object.values(flow.models ?? {}).flatMap(model => {
        const extra = own(PROVIDER_EXTRAS, model.provider);
        return extra === undefined ? [] : [extra];
    });
    return [...new Set(extras)].sort();
}

/** The ids of the wactorz actors the flow's `agent` participants ask, each once. */
export function actorsAsked(flow: Flow): string[] {
    const actors = Object.values(flow.participants).flatMap(p => (p.kind === "agent" ? [p.actor] : []));
    return [...new Set(actors)];
}
