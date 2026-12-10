/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import type { JsonObject } from "../flow";
import type { Path } from "./doc";
import { AgentFields, FunctionFields } from "./Calling";

const doc: JsonObject = {
    tools: { kb: { kind: "mcp", url: "http://kb" }, odd: 3 },
    participants: {
        lookup: { kind: "function", name: "lookup", tool: "kb", args: { query: "{last.text}" } },
        uptime: { kind: "agent", name: "uptime", actor: "monitor", timeout_s: 30 },
        bare: { kind: "agent", name: "bare" },
    },
};

function spies(): { puts: [Path, unknown][]; put: (path: Path, value: unknown) => void; settle: () => void } {
    const puts: [Path, unknown][] = [];
    return { puts, put: (path, value) => puts.push([path, value]), settle: vi.fn() };
}

test("a function participant picks one of the flow's tools, and its arguments as an object", async () => {
    const { puts, put, settle } = spies();
    render(<FunctionFields doc={doc} id="lookup" put={put} settle={settle} />);
    const calls = screen.getByLabelText<HTMLSelectElement>("Calls");
    expect(calls.value).toBe("kb");
    expect([...calls.options].map(o => o.text)).toEqual(["choose…", "kb · mcp", "odd"]);
    await userEvent.selectOptions(calls, "odd");
    expect(puts.at(-1)).toEqual([["participants", "lookup", "tool"], "odd"]);
    const args = screen.getByLabelText<HTMLTextAreaElement>("With");
    expect(JSON.parse(args.value)).toEqual({ query: "{last.text}" });
    fireEvent.change(args, { target: { value: '{"q": "{input.text}"}' } });
    expect(puts.at(-1)).toEqual([["participants", "lookup", "args"], { q: "{input.text}" }]);
});

test("a flow with no tools offers none", () => {
    const { put, settle } = spies();
    render(
        <FunctionFields
            doc={{ participants: doc["participants"] ?? {} }}
            id="lookup"
            put={put}
            settle={settle}
        />,
    );
    expect(screen.getByLabelText<HTMLSelectElement>("Calls").options).toHaveLength(2); // choose…, kb (not defined)
});

test("an agent participant names its actor and how long it waits", () => {
    const { puts, put, settle } = spies();
    const { unmount } = render(<AgentFields doc={doc} id="uptime" put={put} settle={settle} />);
    expect(screen.getByLabelText<HTMLInputElement>(/Asks the actor/u).value).toBe("monitor");
    fireEvent.change(screen.getByLabelText("Waits (seconds)"), { target: { value: "60" } });
    expect(puts.at(-1)).toEqual([["participants", "uptime", "timeout_s"], 60]);
    unmount();
    render(<AgentFields doc={doc} id="bare" put={put} settle={settle} />);
    expect(screen.getByLabelText<HTMLInputElement>(/Asks the actor/u).value).toBe("");
    expect(screen.getByLabelText<HTMLInputElement>("Waits (seconds)").placeholder).toBe("wactorz's own wait");
});
