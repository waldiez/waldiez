/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { exampleText } from "../../testing/flows";
import { askedFor, EXAMPLES, openAddress, openFile, openText } from "./open";

test("the examples are the repository's own, and each is a flow", () => {
    expect(EXAMPLES["Draft review"]).toBe(exampleText("review.waldiez"));
    for (const [name, text] of Object.entries(EXAMPLES)) {
        expect(openText(text, name).ok, name).toBe(true);
    }
});

test("text that is not a flow says what is wrong, and where it came from", () => {
    expect(openText("{}", "empty.waldiez")).toMatchObject({ ok: false, source: "empty.waldiez" });
});

test("a flow not finished yet opens, to go on with; what is no object, or a 0.7 file, does not", () => {
    const doc = { schema: 1, name: "Half done", conversations: {} };
    expect(openText(JSON.stringify(doc), "half.waldiez")).toEqual({ ok: true, doc, source: "half.waldiez" });
    for (const text of ["[1]", "null", "3", "{", '{"type": "flow", "data": {}}']) {
        expect(openText(text, "x").ok, text).toBe(false);
    }
});

test("a file is read by its name", async () => {
    const file = new File([exampleText("review.waldiez")], "review.waldiez");
    expect(await openFile(file)).toMatchObject({ ok: true, source: "review.waldiez" });
});

test("an address is fetched and read", async () => {
    const fetched: string[] = [];
    const answer = async (url: string): Promise<Response> => {
        fetched.push(url);
        return Promise.resolve(new Response(exampleText("support.waldiez")));
    };
    const opened = await openAddress("https://example.test/support.waldiez", answer);
    expect(opened).toMatchObject({ ok: true, source: "https://example.test/support.waldiez" });
    expect(fetched).toEqual(["https://example.test/support.waldiez"]);
});

test.each([
    [
        "a refusal",
        async () => Promise.resolve(new Response("", { status: 404, statusText: "Not Found" })),
        "could not be read: 404 Not Found",
    ],
    [
        "a refusal without words",
        async () => Promise.resolve(new Response("", { status: 500 })),
        "could not be read: 500",
    ],
    [
        "a network failure",
        async () => Promise.reject(new TypeError("Failed to fetch")),
        "could not be read: Failed to fetch",
    ],
    ["anything else thrown", async () => Promise.reject(new Error("odd")), "could not be read: odd"],
])("%s is said", async (_what, answer, message) => {
    expect(await openAddress("https://example.test/x", answer)).toEqual({
        ok: false,
        source: "https://example.test/x",
        problems: [{ pointer: "", message, severity: "error" }],
    });
});

test("a thrown value that is not an error is said as text", async () => {
    // eslint-disable-next-line @typescript-eslint/prefer-promise-reject-errors -- what a careless fetch stand-in might do
    const opened = await openAddress("x", async () => Promise.reject("offline"));
    expect(opened).toMatchObject({ problems: [{ message: "could not be read: offline" }] });
});

test.each([
    ["?flow=https://example.test/a.waldiez", "https://example.test/a.waldiez"],
    ["?flow=", undefined],
    ["", undefined],
    ["?other=1", undefined],
])("%j asks for %j", (search, asked) => {
    expect(askedFor(search)).toBe(asked);
});

test("by default an address is fetched with the page's fetch", async () => {
    const fetch = vi
        .spyOn(globalThis, "fetch")
        .mockResolvedValue(new Response(exampleText("review.waldiez")));
    expect((await openAddress("https://example.test/r.waldiez")).ok).toBe(true);
    expect(fetch).toHaveBeenCalledWith("https://example.test/r.waldiez");
});
