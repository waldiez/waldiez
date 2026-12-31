/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { ApiError, type Api } from "./api";
import { openDropped, openFile, openNew, said } from "./opening";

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

test("a dropped file is a copy under its own name, or the next free one, for the folder to take", async () => {
    const api = reading('{"id": "there"}');
    const drop = async (name: string, files: string[] = []): Promise<unknown> =>
        openDropped(api, files, new File(['{"id": "a"}'], name));
    const copy = { written: false, doc: { id: "a" } };
    expect(await drop("a.waldiez")).toEqual({ ...copy, name: "a.waldiez" });
    expect(await drop("a.waldiez", ["a.waldiez"])).toEqual({ ...copy, name: "a-2.waldiez" });
    expect(await drop("a.json")).toEqual({ ...copy, name: "a.waldiez" });
    expect(await drop(".waldiez")).toEqual({ ...copy, name: "flow.waldiez" });
});

test("the folder's own file dropped is that file, not a copy", async () => {
    const same = new File(['{ "id": "a" }'], "a.waldiez");
    expect(await openDropped(reading('{"id": "a"}'), ["a.waldiez"], same)).toEqual({
        name: "a.waldiez",
        written: true,
        doc: { id: "a" },
        version: "v1",
    });
});

test("a dropped file that is no flow, or cannot be read, says so", async () => {
    expect(await openDropped(reading("{}"), [], new File(["[]"], "a.waldiez"))).toBe(
        "a.waldiez is not a JSON object, so not a flow to edit",
    );
    const folder = new File([], "flows");
    vi.spyOn(folder, "text").mockRejectedValue(new Error("a folder"));
    expect(await openDropped(reading("{}"), [], folder)).toBe("flows cannot be read");
});

test("a file with a number that saving would change is not opened", async () => {
    const problem =
        "a.waldiez is not opened: 9007199254740993 is a number too large to be kept as it is here";
    const text = '{"seed": 9007199254740993}';
    expect(await openFile(reading(text), ["a.waldiez"], "a.waldiez")).toMatchObject({ problem });
    expect(await openDropped(reading("{}"), [], new File([text], "a.waldiez"))).toBe(problem);
});

test("what is not the server's refusal is said as something gone wrong", () => {
    expect(said(new Error("boom"))).toBe("something went wrong: Error: boom");
});
