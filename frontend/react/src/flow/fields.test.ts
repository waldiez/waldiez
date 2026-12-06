/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { resultFields } from "./fields";
import type { Flow } from "./types";

// What the schema refuses is still read safely: a result that names no participant.
test("a participant result that names no one has no fields", () => {
    const flow: Flow = {
        schema: 1,
        id: "f",
        name: "f",
        participants: { a: { kind: "llm", name: "a", prompt: "-", response_schema: { type: "object" } } },
        conversations: {
            c: {
                participants: ["a"],
                start: { speaker: "a", message: "-" },
                result: { from: "participant" },
            },
        },
        agent: { name: "f", entry: "c" },
    };
    expect(resultFields(flow, "c")).toEqual(new Set());
});
