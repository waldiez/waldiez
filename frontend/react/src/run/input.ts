/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run's input as a person types it: nothing, a JSON object, or text, read
 * as `waldiez run -i` and a flow agent read it (`flow_input`).
 */
import type { Flow, JsonObject, JsonValue } from "../flow";

/** The input in ``text``: ``{}`` for nothing, a JSON object as it is, anything else as ``{"text": ...}``. */
export function givenInput(text: string): JsonObject {
    if (text.trim() === "") {
        return {};
    }
    let parsed: JsonValue;
    try {
        parsed = JSON.parse(text) as JsonValue;
    } catch {
        return { text };
    }
    return isObject(parsed) ? parsed : { text };
}

function isObject(value: JsonValue): value is JsonObject {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** What to type: the properties the flow's input schema requires, or that any input does. */
export function inputHint(flow: Flow): string {
    const names = flow.agent.input_schema?.["required"];
    const takes = Array.isArray(names) ? names.filter((n): n is string => typeof n === "string") : [];
    return takes.length === 0 ? "text, a JSON object, or nothing" : `takes ${takes.join(", ")}`;
}
