/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The flow's models as a choice names them. Not naming a model runs the one
 * with id `default` when the flow has one, else the system's (`modelFor`), as
 * naming `default` does: one choice, kept unset.
 */
import type { Id, JsonObject } from "../flow";
import { getIn, isObject } from "./doc";

const SYSTEM = "system (what wactorz runs on)";

function text(doc: JsonObject, mid: Id, key: string): string | undefined {
    const value = getIn(doc, ["models", mid, key]);
    return typeof value === "string" ? value : undefined;
}

/** A model as the choice names it: its id, and what it is. */
export function modelWords(doc: JsonObject, mid: Id): string {
    const provider = text(doc, mid, "provider");
    if (provider === "system") {
        return `${mid} · ${SYSTEM}`;
    }
    const name = text(doc, mid, "model");
    return name === undefined ? mid : `${mid} · ${provider ?? "?"} ${name}`;
}

/** The models to choose from, `default` left out: it is the unset choice. */
export function modelOptions(doc: JsonObject): readonly (readonly [Id, string])[] {
    const models = getIn(doc, ["models"]);
    return (isObject(models) ? Object.keys(models) : [])
        .filter(mid => mid !== "default")
        .map(mid => [mid, modelWords(doc, mid)] as const);
}

/** The words for not naming a model. */
export function defaultModelWords(doc: JsonObject): string {
    const models = getIn(doc, ["models"]);
    return isObject(models) && Object.hasOwn(models, "default") ? modelWords(doc, "default") : SYSTEM;
}

/** A model reference as the choice shows it: `default` is the unset choice. */
export function chosenModel(ref: string | undefined): string | undefined {
    return ref === "default" ? undefined : ref;
}
