/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";

import { example, put, type Json } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { CatalogAtFields, readCatalog, type ToolCatalog } from "./catalog";
import { Inspector } from "./Inspector";
import type { Selection } from "./selection";

/** As `waldiez/tools/catalog.py` sends it. */
const SENT = {
    tools: [
        {
            name: "web.search",
            description: "Searches the web.",
            tools: [{ name: "search", description: "", parameters: {} }, { nameless: true }],
            needs: [
                { variables: ["TAVILY_API_KEY"], set: false },
                { variables: ["A", "B", 3], set: true },
                { no: 1 },
            ],
            problem: null,
        },
        { name: "broken", description: null, tools: [], needs: [], problem: "it cannot be imported" },
        { description: "no name" },
        "not an entry",
    ],
    servers: [
        {
            name: "kb",
            description: null,
            tools: [{ name: "lookup" }, { name: "cite" }],
            needs: [],
            problem: null,
        },
    ],
    problem: null,
};

const CATALOG = readCatalog(SENT);

test("a catalog is read as its runner sends it, what is not an entry left out", () => {
    expect(CATALOG).toEqual({
        tools: [
            {
                name: "web.search",
                description: "Searches the web.",
                tools: ["search"],
                needs: [
                    { variables: ["TAVILY_API_KEY"], set: false },
                    { variables: ["A", "B"], set: true },
                ],
            },
            { name: "broken", tools: [], needs: [], problem: "it cannot be imported" },
        ],
        servers: [{ name: "kb", tools: ["lookup", "cite"], needs: [] }],
    });
    expect(
        readCatalog({ tools: [{ name: "t", tools: "x", needs: "y" }], servers: [], problem: "unreadable" }),
    ).toEqual({
        tools: [{ name: "t", tools: [], needs: [] }],
        servers: [],
        problem: "unreadable",
    });
});

test.each([null, [], { tools: [] }, { servers: [] }, "catalog"])("%j is no catalog", json => {
    expect(readCatalog(json)).toBeUndefined();
});

function inspect(edit: (flow: Json) => void, selection: Selection, catalog: ToolCatalog | undefined): void {
    const flow = example("support.waldiez");
    edit(flow);
    render(
        <CatalogAtFields value={catalog}>
            <Inspector
                settleWith={() => undefined}
                doc={flow as JsonObject}
                flow={undefined}
                selection={selection}
                put={() => undefined}
                settle={() => undefined}
                select={() => undefined}
                change={() => undefined}
            />
        </CatalogAtFields>,
    );
}

const registered = (name: string) => (flow: Json) => {
    put(flow, "tools.web", { kind: "registered", name });
};
const served = (server: string) => (flow: Json) => {
    put(flow, "tools.kb", { kind: "mcp", server });
};
const WEB: Selection = { kind: "tool", id: "web" };
const KB: Selection = { kind: "tool", id: "kb" };

test("a registered tool's name is offered from the catalog, and what it needs said", () => {
    inspect(registered("web.search"), WEB, CATALOG);
    const name = screen.getByRole("combobox", { name: "Name" });
    const offered = document.getElementById(name.getAttribute("list") ?? "");
    expect([...(offered?.querySelectorAll("option") ?? [])].map(o => o.value)).toEqual([
        "web.search",
        "broken",
    ]);
    expect(screen.getByText("Searches the web.")).toBeDefined();
    expect(screen.getByText("Needs TAVILY_API_KEY: not set here.")).toBeDefined();
    expect(screen.getByText("Needs A or B: set here.")).toBeDefined();
});

test("a registered tool the catalog cannot use, or does not have, is said", () => {
    inspect(registered("broken"), WEB, CATALOG);
    expect(screen.getByText("Cannot be used here: it cannot be imported")).toBeDefined();
});

test("a name the catalog does not have is said, with why the catalog may lack it", () => {
    inspect(registered("web.serch"), WEB, CATALOG);
    expect(
        screen.getByText(
            "No registered tool “web.serch” in this machine's catalog: a run here would not find it.",
        ),
    ).toBeDefined();
});

test("a server the catalog does not name is said, with the server file's problem", () => {
    inspect(served("wiki"), KB, { tools: [], servers: [], problem: "servers.json is not JSON" });
    expect(
        screen.getByText(
            "No named server “wiki” in this machine's catalog (servers.json is not JSON): a run here would not find it.",
        ),
    ).toBeDefined();
});

test("a named server's tools are listed from the catalog", () => {
    inspect(served("kb"), KB, CATALOG);
    expect(screen.getByText("Its tools: lookup, cite.")).toBeDefined();
    expect(screen.getByRole("combobox", { name: "Server name" })).toBeDefined();
});

test("without a catalog, or a name, nothing is offered or said", () => {
    inspect(registered(""), WEB, CATALOG);
    expect(screen.queryByText(/catalog:/)).toBeNull();
    expect(screen.getByRole("combobox", { name: "Name" })).toBeDefined();
});

test("without a catalog the name is typed with nothing offered", () => {
    inspect(registered("web.search"), WEB, undefined);
    expect(screen.getByRole("textbox", { name: "Name" }).getAttribute("list")).toBeNull();
    expect(screen.queryByText("Searches the web.")).toBeNull();
});
