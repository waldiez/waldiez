/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState, type ReactElement } from "react";
import { follow, NO_RUNS, parseFlow, readEvent, type Flow, type Runs, type RunTimes } from "@waldiez/react";

import { example } from "../../testing/flows";
import type { Answer, PanelHost } from "./host";
import { Running, type Followed, type RunningProps } from "./Running";
import { type Started } from "./started";

/** A dashboard answering by route, which records what was asked. */
class Routed implements PanelHost {
    readonly apiVersion = 1;
    readonly asked: [string, string | undefined][] = [];

    constructor(private readonly answer: (path: string, body: string | undefined) => Answer<unknown>) {}

    route(): string[] {
        return [];
    }
    onRoute(): () => void {
        return () => undefined;
    }
    navigate(): void {
        // the tab's own address is not changed here
    }
    subscribe(): () => void {
        return () => undefined;
    }

    async request(path: string, init?: RequestInit): Promise<Answer<unknown>> {
        const body = typeof init?.body === "string" ? init.body : undefined;
        this.asked.push([path, body]);
        return Promise.resolve(this.answer(path, body));
    }

    paths(): string[] {
        return this.asked.map(([path]) => path);
    }
}

const parsed = parseFlow(example("review.waldiez"));
const FLOW: Flow = parsed.ok ? parsed.flow : (undefined as never);

function runsOf(...payloads: Record<string, unknown>[]): Followed {
    return runOf("r1", new Map(), ...payloads);
}

function runOf(
    run: string,
    times: ReadonlyMap<string, RunTimes>,
    ...payloads: Record<string, unknown>[]
): Followed {
    const runs = payloads.reduce<Runs>((before, payload) => {
        const event = readEvent({ run, conversation: "review", depth: 0, ...payload });
        return event === undefined ? before : follow(before, event);
    }, NO_RUNS);
    return { runs, times };
}

const GOING = runsOf({ event: "speaking", seq: 1, turn: 1, speaker: "writer" });
const ENDED = runsOf(
    { event: "speaking", seq: 1, turn: 1, speaker: "writer" },
    { event: "done", seq: 2, outcome: "success", reason: "approved", output: null },
);
const NOT_OPEN: Answer<unknown> = { ok: true, value: { open: [] } };
const OPEN = {
    ok: true as const,
    value: {
        open: [
            {
                id: "waldiez-r1-2",
                agent_id: "a-1",
                agent: "draft-review",
                text: "Approve?",
                options: ["yes", "no"],
                context: "",
            },
            {
                id: "waldiez-r1-3",
                agent_id: "a-1",
                agent: "draft-review",
                text: "Why?",
                options: [],
                context: "",
            },
        ],
    },
};

/** The view of one agent, with the runs started in it kept as the tab keeps them. */
function Shown(props: Omit<RunningProps, "started" | "onStarted" | "typed" | "onTyped">): ReactElement {
    const [started, setStarted] = useState<Started>(() => new Map());
    return (
        <Running
            {...props}
            started={started}
            onStarted={(run, stepped) => {
                setStarted(before => new Map(before).set(run, { agent: "draft-review", stepped }));
            }}
            typed=""
            onTyped={() => undefined}
        />
    );
}

function show(host: Routed, runs: Followed | undefined): ReturnType<typeof render> {
    return render(
        <Shown
            host={host}
            agent="draft-review"
            flow={FLOW}
            runs={runs}
            colorMode="light"
            askEveryMs={20}
            onEdit={() => undefined}
        />,
    );
}

test("Run starts a run of the agent on what is typed, and says why one is refused", async () => {
    const host = new Routed((_path, body) =>
        body?.includes("draft") === true
            ? { ok: true, value: { run: "r2" } }
            : { ok: false, error: "the input does not fit" },
    );
    const user = userEvent.setup();
    show(host, undefined);
    expect(screen.getByRole("textbox", { name: "Input" }).getAttribute("placeholder")).toBe("takes text");
    await user.type(screen.getByRole("textbox", { name: "Input" }), "hi");
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(host.asked.filter(([path]) => path !== "/api/questions")).toEqual([
        ["/api/waldiez/flows/draft-review/runs", '{"input":{"text":"hi"}}'],
    ]);
    expect((await screen.findByRole("alert")).textContent).toBe("Not run: the input does not fit");
    expect(screen.queryByRole("form", { name: "Approve?" })).toBeNull(); // nothing going: none asked for
    await user.clear(screen.getByRole("textbox", { name: "Input" }));
    await user.type(screen.getByRole("textbox", { name: "Input" }), '{{"text": "a draft"}');
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(host.asked.at(-1)).toEqual([
        "/api/waldiez/flows/draft-review/runs",
        '{"input":{"text":"a draft"}}',
    ]);
    expect(screen.queryByRole("alert")).toBeNull();
});

test("while a run goes, its questions are read again and answered here", async () => {
    let answering: Answer<unknown> = { ok: false, error: "already answered" };
    let open: Answer<unknown> = OPEN;
    const host = new Routed(path => (path === "/api/questions" ? open : answering));
    const user = userEvent.setup();
    const { rerender } = show(host, GOING);
    const picking = await screen.findByRole("form", { name: "Approve?" });
    await user.click(within(picking).getByRole("button", { name: "no" }));
    expect(await screen.findByText("Not answered: already answered")).toBeDefined();
    answering = { ok: true, value: {} };
    const words = screen.getByRole("form", { name: "Why?" });
    await user.type(within(words).getByLabelText("Your answer"), "too long");
    await user.click(within(words).getByRole("button", { name: "Answer" }));
    expect(host.asked).toContainEqual(["/api/questions/a-1/waldiez-r1-2/answer", '{"option":"no"}']);
    expect(host.asked).toContainEqual(["/api/questions/a-1/waldiez-r1-3/answer", '{"text":"too long"}']);
    await waitFor(() => {
        expect(host.paths().filter(p => p === "/api/questions").length).toBeGreaterThan(2);
    });
    rerender(
        <Shown
            host={host}
            agent="draft-review"
            flow={FLOW}
            runs={ENDED}
            colorMode="light"
            askEveryMs={20}
            idleAskEveryMs={30}
            onEdit={() => undefined}
        />,
    );
    // Ended, still read (more slowly): what is no longer open goes.
    open = { ok: true, value: { open: [] } };
    await waitFor(() => {
        expect(screen.queryByRole("form")).toBeNull();
    });
});

test("a question takes one answer while it is on its way, and what went wrong before is cleared", async () => {
    let settle: (answer: Answer<unknown>) => void = () => undefined;
    const host = new Routed(() => OPEN);
    const ask = host.request.bind(host);
    host.request = async (path, init) => {
        const answer = await ask(path, init);
        return path === "/api/questions" ? answer : new Promise(resolve => (settle = resolve));
    };
    const user = userEvent.setup();
    show(host, GOING);
    const asking = await screen.findByRole("form", { name: "Approve?" });
    const yes = within(asking).getByRole<HTMLButtonElement>("button", { name: "yes" });
    act(() => {
        yes.click();
        within(asking).getByRole("button", { name: "no" }).click();
    });
    await waitFor(() => {
        expect(yes.disabled).toBe(true);
    });
    expect(host.paths().filter(path => path.endsWith("/answer"))).toHaveLength(1);
    act(() => {
        settle({ ok: false, error: "too late" });
    });
    expect(await screen.findByText("Not answered: too late")).toBeDefined();
    await waitFor(() => {
        expect(yes.disabled).toBe(false);
    });
    await user.click(yes);
    expect(screen.queryByText("Not answered: too late")).toBeNull();
});

test("a run not seen here that waits on a person is found and answered all the same", async () => {
    const host = new Routed(path => (path === "/api/questions" ? OPEN : { ok: true, value: {} }));
    show(host, undefined);
    expect(await screen.findByRole("form", { name: "Approve?" })).toBeDefined();
});

test("questions that cannot be read leave none shown", async () => {
    const host = new Routed(() => ({ ok: false, error: "the broker is down" }));
    show(host, GOING);
    await waitFor(() => {
        expect(host.paths()).toContain("/api/questions");
    });
    expect(screen.queryByRole("form")).toBeNull();
});

test("a run heard nothing from for a while counts as going no more: its questions are read slowly", async () => {
    vi.useFakeTimers();
    const passing = async (ms: number): Promise<void> =>
        act(async () => {
            await vi.advanceTimersByTimeAsync(ms);
        });
    try {
        const host = new Routed(() => ({ ok: true, value: { open: [] } }));
        render(
            <Shown
                host={host}
                agent="draft-review"
                flow={FLOW}
                runs={GOING}
                colorMode="light"
                askEveryMs={10}
                idleAskEveryMs={60_000}
                quietAfterMs={300}
                onEdit={() => undefined}
            />,
        );
        await passing(100); // going: read again well before the slow pace would
        expect(host.paths().length).toBeGreaterThan(1);
        await passing(200); // fallen quiet
        const fallen = host.paths().length;
        await passing(1000);
        expect(host.paths()).toHaveLength(fallen);
    } finally {
        vi.useRealTimers();
    }
});

test("a run started here is stopped here while it goes, and a stop refused says why", async () => {
    let stopping: Answer<unknown> = { ok: false, error: "it has ended" };
    const host = new Routed(path =>
        path.endsWith("/stop")
            ? stopping
            : path.endsWith("/runs")
              ? { ok: true, value: { run: "r2" } }
              : NOT_OPEN,
    );
    const user = userEvent.setup();
    const speaking = { event: "speaking", seq: 1, turn: 1, speaker: "writer" };
    const going = runOf("r2", new Map([["r2", { began: Date.now() - 41_000 }]]), speaking);
    const { rerender } = show(host, going);
    expect(screen.getByText("0:41")).toBeDefined(); // the tab's clock, through to the bar
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull(); // not started here
    await user.click(screen.getByRole("button", { name: "Run" }));
    await user.click(await screen.findByRole("button", { name: "Stop run" }));
    expect(host.asked).toContainEqual(["/api/waldiez/flows/draft-review/runs/r2/stop", "{}"]);
    expect((await screen.findByRole("alert")).textContent).toBe("Not stopped: it has ended");
    stopping = { ok: true, value: { run: "r2" } };
    await user.click(screen.getByRole("button", { name: "Stop run" }));
    await waitFor(() => {
        expect(screen.queryByRole("alert")).toBeNull();
    });
    const done = { event: "done", seq: 2, outcome: "stopped", reason: "stopped", output: null };
    await act(async () => {
        rerender(
            <Shown
                host={host}
                agent="draft-review"
                flow={FLOW}
                runs={runOf("r2", new Map(), speaking, done)}
                colorMode="light"
                askEveryMs={20}
                onEdit={() => undefined}
            />,
        );
        await Promise.resolve(); // the questions, read again now that it is over
    });
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull(); // ended
});

test("a start answered with no run id leaves nothing to stop", async () => {
    const host = new Routed(path => (path.endsWith("/runs") ? { ok: true, value: {} } : NOT_OPEN));
    const user = userEvent.setup();
    show(host, runOf("r2", new Map(), { event: "speaking", seq: 1, turn: 1, speaker: "writer" }));
    await user.click(screen.getByRole("button", { name: "Run" }));
    await waitFor(() => {
        expect(host.paths()).toContain("/api/waldiez/flows/draft-review/runs");
    });
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull();
});

test("a question of a run seen to end is not shown, though wactorz still has it open", async () => {
    const host = new Routed(() => OPEN);
    show(host, ENDED);
    await waitFor(() => {
        expect(host.paths()).toContain("/api/questions");
    });
    expect(screen.queryByRole("form", { name: "Approve?" })).toBeNull();
});

test("Step through starts a debug run, stepped and stopped on its own routes", async () => {
    let telling: Answer<unknown> = { ok: true, value: {} };
    const debug = "/api/waldiez/flows/draft-review/debug";
    const host = new Routed(path =>
        path === debug
            ? { ok: true, value: { run: "r2", paused: null } }
            : path === "/api/questions"
              ? NOT_OPEN
              : telling,
    );
    const user = userEvent.setup();
    const at = { conversation: "review", depth: 0, turn: 0, speaker: "writer", why: "start" };
    const paused = (kind: string, seq: number): Record<string, unknown> => ({
        event: "paused",
        seq,
        stop: { kind, ...at, transition: null },
        open: [],
        spent_usd: 0,
    });
    const events = [paused("start", 1)];
    const view = (): ReactElement => (
        <Shown
            host={host}
            agent="draft-review"
            flow={FLOW}
            runs={runOf("r2", new Map(), ...events)}
            colorMode="light"
            onEdit={() => undefined}
        />
    );
    const { rerender } = render(view());
    const panel = screen.getByRole("region", { name: "Stepping" });
    expect(within(panel).queryByRole("button")).toBeNull(); // not started here
    await user.type(screen.getByRole("textbox", { name: "Input" }), "hi");
    await user.click(screen.getByRole("button", { name: "Step through" }));
    expect(host.asked).toContainEqual([debug, '{"input":{"text":"hi"}}']);
    const press = async (name: string): Promise<void> =>
        user.click(await within(panel).findByRole("button", { name }));
    telling = { ok: false, error: "busy" };
    await press("Step");
    expect((await screen.findByRole("alert")).textContent).toBe("Not stepped: busy");
    telling = { ok: true, value: {} };
    await press("Step"); // not told before: it can be again
    expect(screen.queryByRole("alert")).toBeNull();
    events.push(paused("turn", 2));
    rerender(view());
    await press("Go on");
    events.push({ event: "speaking", seq: 3, turn: 1, speaker: "writer" });
    rerender(view());
    await press("Pause");
    await user.click(screen.getByRole("button", { name: "Stop run" }));
    expect(host.paths().filter(path => path.startsWith(`${debug}/`))).toEqual(
        ["step", "step", "go", "pause", "stop"].map(action => `${debug}/r2/${action}`),
    );
});
