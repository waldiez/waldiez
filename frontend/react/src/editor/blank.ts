/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** A new flow to start from: a person chatting with an assistant, until they say bye. */
import type { JsonObject } from "../flow";
import { idOfName } from "./following";
import { byeRouting } from "./patterns";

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
                start: { speaker: "you", message: "Say what you need (bye to end)." },
                routing: byeRouting("you"),
                max_turns: 20,
                result: { from: "participant", participant: "assistant" },
            },
        },
        // An agent's name is lowercase letters, digits and dashes only.
        agent: { name: id.replaceAll("_", "-"), entry: "chat" },
    };
}
