/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { deletion, selectionKey, typing } from "./keys";

const press = (key: string, more: Partial<Record<"ctrlKey" | "metaKey" | "altKey", boolean>> = {}) => ({
    key,
    ctrlKey: false,
    metaKey: false,
    altKey: false,
    target: document.body,
    ...more,
});

test.each([
    ["Escape", {}, "flow"],
    ["Delete", {}, "delete"],
    ["Backspace", {}, "delete"],
    ["Delete", { ctrlKey: true }, undefined],
    ["Delete", { metaKey: true }, undefined],
    ["Escape", { altKey: true }, undefined],
    ["a", {}, undefined],
] as const)("%s (%j) asks %s", (key, more, asked) => {
    expect(selectionKey(press(key, more))).toBe(asked);
});

test("fields and editable text take the keys", () => {
    for (const tag of ["input", "textarea", "select"]) {
        expect(typing(document.createElement(tag))).toBe(true);
    }
    const editable = document.createElement("div");
    Object.defineProperty(editable, "isContentEditable", { value: true });
    expect(typing(editable)).toBe(true);
    expect(typing(document.createElement("button"))).toBe(false);
    expect(typing(null)).toBe(false);
});

test("what Delete deletes", () => {
    const doc = {
        participants: { p: {} },
        conversations: { c: { participants: [] } },
        models: { m: {} },
        tools: { t: {} },
        agent: { entry: { conversation: "c" } },
    };
    expect(
        Object.keys(deletion({ kind: "participant", id: "p" })?.(doc).doc["participants"] as object),
    ).toEqual([]);
    expect(deletion({ kind: "conversation", id: "c" })?.(doc).doc["conversations"]).toEqual({});
    expect(deletion({ kind: "model", id: "m" })?.(doc).doc["models"]).toEqual({});
    expect(deletion({ kind: "tool", id: "t" })?.(doc).doc["tools"]).toEqual({});
    expect(deletion({ kind: "flow" })).toBeUndefined();
    expect(deletion({ kind: "transition", conversation: "c", index: 0 })).toBeUndefined();
});
