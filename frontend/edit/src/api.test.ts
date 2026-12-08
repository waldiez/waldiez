/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { ApiError, connect, TOKEN_HEADER, tokenOf } from "./api";

test.each([
    ["?token=abc", "abc"],
    ["?token=", undefined],
    ["", undefined],
])("the token of %j is %j", (search, token) => {
    expect(tokenOf(search)).toBe(token);
});

function recording(answers: Response[]): { fetchFn: typeof fetch; asked: [string, RequestInit][] } {
    const asked: [string, RequestInit][] = [];
    const fetchFn = (async (input: string, init: RequestInit = {}) => {
        asked.push([input, init]);
        return Promise.resolve(answers.shift() ?? new Response("", { status: 500 }));
    }) as typeof fetch;
    return { fetchFn, asked };
}

test("each request carries the token; files are named in the path, new ones asked as new", async () => {
    const state = { folder: "f", files: [], opened: null, policy: null, policy_problems: [] };
    const { fetchFn, asked } = recording([
        Response.json(state),
        new Response("{}"),
        new Response(null, { status: 204 }),
        new Response(null, { status: 204 }),
    ]);
    const api = connect("t", fetchFn);
    expect(await api.state()).toEqual(state);
    expect(await api.read("my flow.waldiez")).toBe("{}");
    await api.write("a.waldiez", "{}", false);
    await api.write("b.waldiez", "[]", true);
    expect(asked.map(([path, init]) => [path, init.method ?? "GET", init.body ?? null])).toEqual([
        ["./api/state", "GET", null],
        ["./api/files/my%20flow.waldiez", "GET", null],
        ["./api/files/a.waldiez", "PUT", "{}"],
        ["./api/files/b.waldiez?new=1", "PUT", "[]"],
    ]);
    expect(asked.every(([, init]) => (init.headers as Record<string, string>)[TOKEN_HEADER] === "t")).toBe(
        true,
    );
});

test("a refusal is said in the server's words, or by its status when it says none", async () => {
    const { fetchFn } = recording([
        new Response("'a.waldiez' is already in this folder", { status: 409 }),
        new Response("", { status: 500 }),
    ]);
    const api = connect("t", fetchFn);
    await expect(api.write("a.waldiez", "{}", true)).rejects.toEqual(
        new ApiError("'a.waldiez' is already in this folder"),
    );
    await expect(api.read("a.waldiez")).rejects.toEqual(new ApiError("the server answered 500"));
});

test("a server that cannot be reached is said so", async () => {
    const api = connect("t", async () => Promise.reject(new TypeError("Failed to fetch")));
    await expect(api.state()).rejects.toThrow("the server cannot be reached: is waldiez edit still running?");
});
