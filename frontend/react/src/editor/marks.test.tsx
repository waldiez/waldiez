/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen, within } from "@testing-library/react";

import { example, put, type Json } from "../../../testing/flows";
import { checkFlow, parseFlow, type JsonObject, type Problem } from "../flow";
import { Inspector } from "./Inspector";
import { ProblemsAtFields } from "./marks";
import type { Selection } from "./selection";

function doc(...edits: [string, Json][]): JsonObject {
    const flow = example("support.waldiez");
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

/** The inspector on ``selection``, told the problems ``flow`` has. */
function show(flow: JsonObject, selection: Selection): readonly Problem[] {
    const parsed = parseFlow(flow);
    const problems = parsed.ok ? checkFlow(parsed.flow) : parsed.problems;
    const nothing = (): undefined => undefined;
    render(
        <ProblemsAtFields value={problems}>
            <Inspector
                doc={flow}
                flow={parsed.ok ? parsed.flow : undefined}
                selection={selection}
                put={nothing}
                settle={nothing}
                settleWith={nothing}
                select={nothing}
                change={nothing}
            />
        </ProblemsAtFields>,
    );
    return problems;
}

const field = (label: string): HTMLElement => {
    const box = within(screen.getByRole("complementary")).getByLabelText(label);
    const at = box.closest(".wz-field");
    if (!(at instanceof HTMLElement)) {
        throw new Error(`no field for ${label}`);
    }
    return at;
};

test("an error is said at its field, the box marked; a warning too, not as wrong", () => {
    show(doc(["participants.triage.model", "missing"], ["participants.triage.prompt", ""]), {
        kind: "participant",
        id: "triage",
    });
    expect(field("Model").className).toBe("wz-field wz-field-bad");
    expect(within(field("Model")).getByText("no model 'missing'").className).toBe("wz-field-error");
    expect(field("Prompt").className).toBe("wz-field wz-field-warned");
    expect(within(field("Prompt")).getByLabelText("Prompt").getAttribute("aria-invalid")).toBeNull();
    expect(field("Description").className).toBe("wz-field");
});

test("a list's problems are said at the list: a handoff to no one, a tool that is not there", () => {
    show(doc(["participants.triage.handoffs.to", ["ghost"]], ["participants.triage.tools", ["nope"]]), {
        kind: "participant",
        id: "triage",
    });
    expect(within(screen.getByRole("complementary")).getByText("no participant 'ghost'")).toBeDefined();
    expect(within(screen.getByRole("complementary")).getByText("no tool 'nope'")).toBeDefined();
});

test("what is said of a thing as a whole is under its heading", () => {
    show(doc(["participants.idle", { kind: "human", name: "idle" }]), { kind: "participant", id: "idle" });
    const said = within(screen.getByRole("complementary")).getByText("takes part in no conversation");
    expect(said.closest(".wz-field")).toBeNull();
});

test("with no problems given, a field says none", () => {
    render(
        <Inspector
            doc={doc(["participants.triage.model", "missing"])}
            flow={undefined}
            selection={{ kind: "participant", id: "triage" }}
            put={() => undefined}
            settle={() => undefined}
            settleWith={() => undefined}
            select={() => undefined}
            change={() => undefined}
        />,
    );
    expect(field("Model").className).toBe("wz-field");
});

test("a box names what is said under it: its problems, then its hint", () => {
    show(doc(["participants.triage.model", "missing"]), { kind: "participant", id: "triage" });
    const said = (label: string): string[] =>
        (within(field(label)).getByLabelText(label).getAttribute("aria-describedby") ?? "")
            .split(" ")
            .filter(Boolean)
            .map(id => document.getElementById(id)?.textContent ?? "nothing there");
    expect(said("Model")).toEqual(["no model 'missing'"]);
    expect(said("Description")).toEqual([]);
});
