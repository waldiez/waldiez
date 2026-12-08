/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** A new flow to start from: a person chatting with an assistant, taking turns. */
import type { JsonObject } from "../flow";
import { idOfName } from "./following";

/** A new flow named ``name``: its id and agent's name follow the name ("flow" when it gives none). */
export function blankFlow(name: string): JsonObject {
    const made = idOfName(name);
    const id = made === "" ? "flow" : made;
    return {
        schema: 1,
        id,
        name: name.trim() === "" ? "New flow" : name.trim(),
        models: { default: { provider: "system" } },
        participants: {
            you: { kind: "human", name: "you" },
            assistant: { kind: "llm", name: "assistant", prompt: "You are a helpful assistant." },
        },
        conversations: {
            chat: {
                participants: ["you", "assistant"],
                start: { speaker: "you", message: "Say what you need." },
                routing: { default: { kind: "round_robin" } },
                max_turns: 10,
            },
        },
        // An agent's name is lowercase letters, digits and dashes only.
        agent: { name: id.replaceAll("_", "-"), entry: "chat" },
    };
}
