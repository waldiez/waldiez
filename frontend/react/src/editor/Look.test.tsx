/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example, put, type Json } from "../../../testing/flows";
import type { JsonObject, JsonValue } from "../flow";
import type { Path } from "./doc";
import { Inspector } from "./Inspector";

function doc(name: string, ...edits: [string, Json][]): JsonObject {
    const flow = example(name);
    for (const [path, value] of edits) {
        put(flow, path, value);
    }
    return flow as JsonObject;
}

function show(flow: JsonObject, id: string): [Path, JsonValue | undefined][] {
    const puts: [Path, JsonValue | undefined][] = [];
    render(
        <Inspector
            settleWith={() => undefined}
            doc={flow}
            flow={undefined}
            selection={{ kind: "participant", id }}
            put={(path, value) => {
                puts.push([path, value]);
            }}
            settle={() => undefined}
            select={() => undefined}
            change={() => undefined}
        />,
    );
    return puts;
}

const choice = (label: string): HTMLSelectElement => screen.getByLabelText(label);
const back = (): HTMLButtonElement => screen.getByRole("button", { name: "Back to its own" });
const portrait = (): HTMLImageElement | null => document.querySelector(".wz-portrait");

test("its character beside its name, and each part unset says what it has of its own", () => {
    show(doc("review.waldiez"), "writer");
    expect(portrait()?.src).toMatch(/^data:image\/svg\+xml,/u);
    const hat = choice("Hat");
    expect(hat.value).toBe("");
    expect(hat.options[0]?.text).toMatch(/^its own \(/u);
    expect([...choice("Holds").options].map(o => o.text)).toContain("nothing");
    expect(back().disabled).toBe(true);
});

test("a part picked is put in the look; a hat of none and antennae as numbers", async () => {
    const puts = show(doc("review.waldiez"), "writer");
    await userEvent.selectOptions(choice("Hat"), "none (a tuft)");
    await userEvent.selectOptions(choice("Antennae"), "two");
    await userEvent.selectOptions(choice("Outfit"), "suit");
    expect(puts).toEqual([
        [["ui", "participants", "writer"], { avatar: { top: "" } }],
        [["ui", "participants", "writer"], { avatar: { ant: 2 } }],
        [["ui", "participants", "writer"], { avatar: { outfit: "suit" } }],
    ]);
});

test("its colour and what else the avatar names stay; a part unset is taken out", async () => {
    const puts = show(
        doc("support.waldiez", [
            "ui.participants.supervisor.avatar",
            { top: "tophat", ant: "left", accent: "#123456" },
        ]),
        "supervisor",
    );
    expect(choice("Hat").value).toBe("=tophat");
    await userEvent.selectOptions(choice("Hat"), "");
    await userEvent.selectOptions(choice("Holds"), "nothing");
    await userEvent.click(back());
    expect(puts).toEqual([
        [
            ["ui", "participants", "supervisor"],
            { color: "#9f5bbf", avatar: { ant: "left", accent: "#123456" } },
        ],
        [
            ["ui", "participants", "supervisor"],
            { color: "#9f5bbf", avatar: { top: "tophat", ant: "left", accent: "#123456", prop: "" } },
        ],
        [["ui", "participants", "supervisor"], { color: "#9f5bbf" }],
    ]);
});

test("back to its own with nothing else in the look removes it", async () => {
    const puts = show(
        doc("review.waldiez", ["ui.participants", { writer: { avatar: { top: "beanie" } } }]),
        "writer",
    );
    await userEvent.click(back());
    expect(puts).toEqual([[["ui", "participants", "writer"], undefined]]);
});

test("an avatar that is not an object, or names a part with a list, is read for its parts", () => {
    show(
        doc("review.waldiez", ["ui.participants", { writer: "x" }], ["participants.writer.name", 3]),
        "writer",
    );
    expect(choice("Hat").value).toBe("");
    expect(portrait()).not.toBeNull();
});

test("a part named with what is not a string or number is left out", () => {
    show(doc("review.waldiez", ["ui.participants", { writer: { avatar: { top: ["tophat"] } } }]), "writer");
    expect(choice("Hat").value).toBe("");
    expect(back().disabled).toBe(true);
});

test("a participant of no kind there is has no character and no picker", () => {
    show(doc("review.waldiez", ["participants.writer.kind", "robot"]), "writer");
    expect(portrait()).toBeNull();
    expect(screen.queryByText("Avatar")).toBeNull();
});

test("its role beside each conversation it takes part in", () => {
    show(doc("review.waldiez"), "writer");
    expect(screen.getByText("starts it, 1st in round robin, its result")).toBeTruthy();
});

test("conversations that are not an object: it takes part in none", () => {
    show(doc("review.waldiez", ["conversations", "x"]), "writer");
    expect(screen.getAllByText("None yet.").length).toBeGreaterThan(0);
});
