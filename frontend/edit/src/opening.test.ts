/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { ApiError, type Api } from "./api";
import { openFile, openNew, said } from "./opening";

function reading(text: string | Error): Api {
    return {
        state: async () => Promise.reject(new Error("not asked")),
        tools: async () => Promise.reject(new Error("not asked")),
        read: async () =>
            text instanceof Error ? Promise.reject(text) : Promise.resolve({ text, version: "v1" }),
        write: async () => Promise.resolve("v2"),
        exported: async () => Promise.reject(new Error("not asked")),
        runs: () => {
            throw new Error("not asked");
        },
    };
}

test("a written file is read as a document", async () => {
    expect(await openFile(reading('{"id": "a"}'), ["a.waldiez"], "a.waldiez")).toEqual({
        name: "a.waldiez",
        written: true,
        doc: { id: "a" },
        version: "v1",
    });
});

test.each(["[1]", "not json", "null"])("a file whose text is %s is said not to be a flow", async text => {
    expect(await openFile(reading(text), ["a.waldiez"], "a.waldiez")).toEqual({
        name: "a.waldiez",
        written: true,
        problem: "a.waldiez is not a JSON object, so not a flow to edit",
    });
});

test("a file that cannot be read says why", async () => {
    expect(
        await openFile(reading(new ApiError("there is no 'a.waldiez'")), ["a.waldiez"], "a.waldiez"),
    ).toEqual({
        name: "a.waldiez",
        written: true,
        problem: "there is no 'a.waldiez'",
    });
});

test("a file named but not written starts as a new flow named for it", async () => {
    const opened = await openFile(reading("{}"), [], "Team chat.waldiez");
    expect(opened.written).toBe(false);
    expect("doc" in opened && opened.doc["name"]).toBe("Team chat");
});

test("a new flow's file is named for its id, and never as another file", () => {
    expect(openNew([], "Team chat").name).toBe("team-chat.waldiez");
    expect(openNew(["team-chat.waldiez", "team-chat-2.waldiez"], "Team chat").name).toBe(
        "team-chat-3.waldiez",
    );
});

test("what is not the server's refusal is said as something gone wrong", () => {
    expect(said(new Error("boom"))).toBe("something went wrong: Error: boom");
});
