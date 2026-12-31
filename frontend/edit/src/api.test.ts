/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { defined } from "../../testing/flows";
import { ANY_VERSION, ApiError, connect, runsAddress, TOKEN_HEADER, tokenOf } from "./api";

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

test("each request carries the token; files are named in the path, new ones asked as new, others over a version", async () => {
    const state = { folder: "f", files: [], opened: null, policy: null, policy_problems: [] };
    const tagged = (status: number, tag?: string): Response =>
        new Response(status === 204 ? null : "{}", {
            status,
            headers: tag === undefined ? {} : { ETag: tag },
        });
    const { fetchFn, asked } = recording([
        Response.json(state),
        tagged(200, '"v1"'),
        tagged(204, '"v2"'),
        tagged(204, '"v3"'),
        tagged(204),
    ]);
    const api = connect("t", fetchFn);
    expect(await api.state()).toEqual(state);
    expect(await api.read("my flow.waldiez")).toEqual({ text: "{}", version: "v1" });
    expect(await api.write("a.waldiez", "{}", "v1")).toBe("v2");
    expect(await api.write("b.waldiez", "[]", null)).toBe("v3");
    expect(await api.write("a.waldiez", "{}", ANY_VERSION)).toBe("");
    expect(
        asked.map(([path, init]) => [
            path,
            init.method ?? "GET",
            init.body ?? null,
            (init.headers as Record<string, string>)["If-Match"] ?? null,
        ]),
    ).toEqual([
        ["./api/state", "GET", null, null],
        ["./api/files/my%20flow.waldiez", "GET", null, null],
        ["./api/files/a.waldiez", "PUT", "{}", '"v1"'],
        ["./api/files/b.waldiez?new=1", "PUT", "[]", null],
        ["./api/files/a.waldiez", "PUT", "{}", "*"],
    ]);
    expect(asked.every(([, init]) => (init.headers as Record<string, string>)[TOKEN_HEADER] === "t")).toBe(
        true,
    );
});

test("a flow is exported as the document it is, not as a file", async () => {
    const { fetchFn, asked } = recording([Response.json({ file: "a.zip" })]);
    expect(await connect("t", fetchFn).exported({ id: "a" })).toEqual({ file: "a.zip" });
    expect(asked.map(([path, init]) => [path, init.method, init.body])).toEqual([
        ["./api/export", "POST", '{"id":"a"}'],
    ]);
});

test("a refusal is said in the server's words, or by its status when it says none", async () => {
    const { fetchFn } = recording([
        new Response("'a.waldiez' is already in this folder", { status: 409 }),
        new Response("", { status: 500 }),
        new Response("a.waldiez was changed outside this page", { status: 412 }),
    ]);
    const api = connect("t", fetchFn);
    await expect(api.write("a.waldiez", "{}", null)).rejects.toEqual(
        new ApiError("'a.waldiez' is already in this folder", "taken"),
    );
    await expect(api.read("a.waldiez")).rejects.toEqual(new ApiError("the server answered 500"));
    const changed = await api.write("a.waldiez", "{}", "v1").catch((error: unknown) => error);
    expect(changed).toEqual(new ApiError("a.waldiez was changed outside this page", "changed"));
    expect((changed as ApiError).why).toBe("changed");
});

test("a server that cannot be reached is said so", async () => {
    const api = connect("t", async () => Promise.reject(new TypeError("Failed to fetch")));
    await expect(api.state()).rejects.toThrow("the server cannot be reached: is waldiez edit still running?");
});

/** A WebSocket that a test opens, speaks through and closes. */
class FakeSocket extends EventTarget {
    readyState: number = WebSocket.CONNECTING;
    readonly sent: string[] = [];
    closed = false;

    constructor(readonly url: string) {
        super();
    }

    send(text: string): void {
        this.sent.push(text);
    }

    close(): void {
        this.closed = true;
    }

    open(): void {
        this.readyState = WebSocket.OPEN;
        this.dispatchEvent(new Event("open"));
    }

    say(data: unknown): void {
        this.dispatchEvent(new MessageEvent("message", { data }));
    }
}

test("the run socket is this server's, with the token in its address", () => {
    expect(runsAddress("http://127.0.0.1:8000/?token=x", "a b")).toBe(
        "ws://127.0.0.1:8000/api/run?token=a+b",
    );
    expect(runsAddress("https://example.test/edit/", "t")).toBe("wss://example.test/edit/api/run?token=t");
});

test("the run socket sends once open, tells what it hears, and when it is gone", () => {
    let made: FakeSocket | undefined;
    const api = connect(
        "t",
        fetch,
        url => {
            made = new FakeSocket(url);
            return made as unknown as WebSocket;
        },
        "http://127.0.0.1:1/",
    );
    const heard: unknown[] = [];
    let gone = 0;
    const link = api.runs({
        heard: message => heard.push(message),
        lost: () => {
            gone += 1;
        },
    });
    const socket = defined(made);
    expect(socket.url).toBe("ws://127.0.0.1:1/api/run?token=t");
    link.send({ type: "run" });
    expect(socket.sent).toEqual([]);
    socket.open();
    link.send({ type: "stop" });
    expect(socket.sent).toEqual(['{"type":"run"}', '{"type":"stop"}']);
    socket.say('{"type":"asked","id":"q"}');
    socket.say("not json");
    socket.say(new Blob(["binary"]));
    expect(heard).toEqual([
        { type: "asked", id: "q" },
        { type: "error", message: "the server said something that is not JSON" },
    ]);
    socket.dispatchEvent(new Event("close"));
    expect(gone).toBe(1);
    link.close();
    expect(socket.closed).toBe(true);
});

test("the run socket is the browser's own unless a test says otherwise", () => {
    const made: string[] = [];
    class Browsers extends FakeSocket {
        static readonly OPEN = WebSocket.OPEN;

        constructor(url: string) {
            super(url);
            made.push(url);
        }
    }
    vi.stubGlobal("WebSocket", Browsers);
    try {
        connect("t", fetch, undefined, "http://127.0.0.1:2/").runs({
            heard: () => undefined,
            lost: () => undefined,
        });
    } finally {
        vi.unstubAllGlobals();
    }
    expect(made).toEqual(["ws://127.0.0.1:2/api/run?token=t"]);
});
