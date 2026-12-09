/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { StrictMode } from "react";

import { example } from "../../testing/flows";
import { docOf, POLICY_ROUTE, TOOLS_ROUTE } from "./EditView";
import { FLOWS_ROUTE } from "./flows";
import type { Answer, PanelHost } from "./host";
import { EDIT, PanelApp } from "./PanelApp";

const POLICY = {
    actor_allowlist: null,
    model_allowlist: null,
    max_turns: 25,
    max_depth: 3,
    max_run_turns: 250,
    max_concurrency: 4,
    min_schedule_s: 300,
};
const CATALOG = {
    tools: [{ name: "web.search", description: "Searches the web.", tools: [], needs: [], problem: null }],
    servers: [],
    problem: null,
};

/** A dashboard answering by route, with an address a test moves. */
class Dashboard implements PanelHost {
    readonly apiVersion = 1;
    path: string[];
    readonly asked: string[] = [];
    private readonly routeHandlers = new Set<(path: string[]) => void>();

    constructor(
        private readonly answers: Readonly<Record<string, Answer<unknown>>>,
        path: string[] = [],
    ) {
        this.path = path;
    }

    route(): string[] {
        return this.path;
    }
    onRoute(handler: (path: string[]) => void): () => void {
        this.routeHandlers.add(handler);
        return () => this.routeHandlers.delete(handler);
    }
    navigate(path: string[]): void {
        this.path = path;
        for (const handler of this.routeHandlers) {
            handler(path);
        }
    }
    subscribe(): () => void {
        return () => undefined;
    }
    async request(path: string): Promise<Answer<unknown>> {
        this.asked.push(path);
        return Promise.resolve(this.answers[path] ?? { ok: false, error: "not here" });
    }
}

const LISTED: Answer<unknown> = {
    ok: true,
    value: { flows: [{ agent: "desk", flow: example("support.waldiez") }] },
};
const HERE: Readonly<Record<string, Answer<unknown>>> = {
    [FLOWS_ROUTE]: LISTED,
    [POLICY_ROUTE]: { ok: true, value: { policy: POLICY } },
    [TOOLS_ROUTE]: { ok: true, value: CATALOG },
};

const flowName = (): HTMLInputElement => screen.getByRole("textbox", { name: "Name" });

test("Edit a copy opens the running flow in the editor, kept while the tab shows another", async () => {
    const host = new Dashboard(HERE);
    const user = userEvent.setup();
    render(<PanelApp host={host} />);
    await user.click(await screen.findByRole("button", { name: "Edit a copy" }));
    expect(host.path).toEqual([EDIT]);
    expect(screen.getByRole("button", { name: "Edit a flow" }).getAttribute("aria-current")).toBe("page");
    expect(await screen.findByText(/judged by this deployment's settings/)).toBeDefined();
    expect(host.asked).toEqual(expect.arrayContaining([POLICY_ROUTE, TOOLS_ROUTE]));
    await user.clear(flowName());
    await user.type(flowName(), "Support desk, again");
    act(() => {
        host.navigate(["desk"]);
    });
    expect(screen.getByRole("button", { name: "Run" })).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Edit a flow" }));
    expect(flowName().value).toBe("Support desk, again");
    // Run here says how to run it: a flow is run on this wactorz once deployed.
    await user.click(within(screen.getByRole("toolbar")).getByRole("button", { name: "Run" }));
    expect(screen.getByRole("dialog", { name: /Run this flow/ })).toBeDefined();
});

test("New starts again, and a file from this computer opens when it is a flow's", async () => {
    const host = new Dashboard(HERE, [EDIT]);
    const user = userEvent.setup();
    render(
        <StrictMode>
            <PanelApp host={host} />
        </StrictMode>,
    );
    expect((await screen.findByRole("textbox", { name: "Name" })).getAttribute("value")).toBe("New flow");
    const file = screen.getByLabelText("Open a file…");
    await user.upload(file, new File([JSON.stringify(example("support.waldiez"))], "support.waldiez"));
    expect(await screen.findByDisplayValue("Support desk")).toBeDefined();
    await user.upload(file, new File(["not json"], "notes.waldiez"));
    expect((await screen.findByRole("alert")).textContent).toBe(
        "notes.waldiez is not JSON, so not a flow to edit",
    );
    expect(screen.getByDisplayValue("Support desk")).toBeDefined();
    fireEvent.change(file, { target: { files: [] } }); // the chooser closed with none chosen
    expect(screen.getByDisplayValue("Support desk")).toBeDefined();
    await user.click(screen.getByRole("button", { name: "New" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(flowName().value).toBe("New flow");
});

test("settings that cannot be read are said; with none read, a flow runner's defaults judge", async () => {
    const unread = new Dashboard(
        {
            ...HERE,
            [POLICY_ROUTE]: {
                ok: true,
                value: { policy: null, policy_problems: ["WALDIEZ_MAX_TURNS: not a number", 3] },
            },
        },
        [EDIT],
    );
    const { unmount } = render(<PanelApp host={unread} />);
    expect(
        await screen.findByText(
            "This wactorz's WALDIEZ_* settings cannot be read (WALDIEZ_MAX_TURNS: not a number), so a flow" +
                " runner's defaults judge the flow.",
        ),
    ).toBeDefined();
    unmount();
    const bare = new Dashboard({ [FLOWS_ROUTE]: LISTED, [POLICY_ROUTE]: { ok: true, value: "?" } });
    const user = userEvent.setup();
    render(<PanelApp host={bare} />);
    await user.click(await screen.findByRole("button", { name: "Edit a copy" }));
    expect(await screen.findByText(/judged by a flow runner's default settings/)).toBeDefined();
});

test("with no flow running, the tab says how to make one; with nothing to judge by, it edits all the same", async () => {
    const host = new Dashboard({ [FLOWS_ROUTE]: { ok: true, value: { flows: [] } } });
    const user = userEvent.setup();
    render(<PanelApp host={host} />);
    expect(await screen.findByText(/No flow is running here.*Edit a flow to make one\./)).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Edit a flow" }));
    expect(await screen.findByDisplayValue("New flow")).toBeDefined();
    expect(host.asked).toEqual([FLOWS_ROUTE, POLICY_ROUTE, TOOLS_ROUTE]);
});

test.each([
    ["[1]", "a.waldiez is not a JSON object, so not a flow to edit"],
    ["{", "a.waldiez is not JSON, so not a flow to edit"],
])("%s is no flow to open", (text, said) => {
    expect(docOf("a.waldiez", text)).toBe(said);
    expect(docOf("a.waldiez", "{}")).toEqual({});
});
