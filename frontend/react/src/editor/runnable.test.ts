/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { Problem } from "../flow";
import { runMark } from "./runnable";

const refused: Problem[] = [
    { pointer: "/tools/kb/url", message: "an MCP server by url is export only", severity: "error" },
    { pointer: "/models/fast", message: "not in the model allowlist", severity: "error" },
];

test("a model or tool the flow runner refuses is export only, by what it says; any other, taken", () => {
    const by = "a flow runner's default settings";
    expect(runMark("tools", "kb", refused, by)).toEqual({
        runs: false,
        words: "export only",
        why: "An MCP server by url is export only.",
    });
    expect(runMark("models", "fast", refused, by)?.runs).toBe(false);
    // Not one whose id only begins the same.
    expect(runMark("tools", "k", refused, by)).toEqual({
        runs: true,
        words: "flow runner ✓",
        why: "The flow runner takes it, by a flow runner's default settings.",
    });
    expect(runMark("models", "kb", refused, by)?.runs).toBe(true);
});

test("a flow that does not load is not judged: no mark", () => {
    expect(runMark("tools", "kb", undefined, "x")).toBeUndefined();
});
