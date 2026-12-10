/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen } from "@testing-library/react";

import { example } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { setIn } from "./doc";
import { leavingFrom, LeavingFields } from "./Leaving";

const review = (): JsonObject => example("review.waldiez") as JsonObject;

const from = (participant: string): JsonObject => ({ kind: "from", participant });
const says = (text: string): JsonObject => ({ kind: "text_contains", text });

function routed(transitions: readonly JsonObject[]): JsonObject {
    return setIn(review(), ["conversations", "review", "routing", "transitions"], transitions);
}

test("the review's critic has its approval; the writer has none", () => {
    expect(leavingFrom(review(), "critic")).toEqual([
        {
            conversation: "review",
            index: 0,
            id: "approved",
            priority: 10,
            says: "ends: approved, when says “APPROVED”",
        },
    ]);
    expect(leavingFrom(review(), "writer")).toEqual([]);
});

test("a transition leaves from whoever its `from`, its `any` of `from`s, or its `all`'s such part names", () => {
    const doc = routed([
        { id: "plain", when: from("writer"), then: { kind: "stay" } },
        {
            id: "either",
            when: { kind: "any", of: [from("critic"), from("writer")] },
            then: { kind: "round_robin" },
        },
        {
            id: "both",
            priority: 5,
            when: { kind: "all", of: [says("x"), from("writer"), says("y")] },
            then: { kind: "stay" },
        },
        { id: "mixed", when: { kind: "any", of: [from("writer"), says("z")] }, then: { kind: "stay" } },
        { id: "none", when: { kind: "all", of: [says("x")] }, then: { kind: "stay" } },
        { id: "other", when: { kind: "all", of: [from("critic"), says("x")] }, then: { kind: "stay" } },
        { id: "", when: from("writer") },
    ]);
    expect(leavingFrom(doc, "writer").map(l => [l.id, l.priority, l.says])).toEqual([
        ["both", 5, "same speaker, when says “x” and says “y”"],
        ["plain", 0, "same speaker"],
        ["either", 0, "next in turn"],
        ["(no id)", 0, "?"],
    ]);
});

test("a `from` mid-edit, with no one named, leaves from no one", () => {
    const doc = routed([
        { id: "a", when: { kind: "from" } },
        { id: "b", when: { kind: "any", of: [{ kind: "from" }] } },
    ]);
    expect(leavingFrom(doc, "writer")).toEqual([]);
    expect(leavingFrom({}, "writer")).toEqual([]);
});

test("each line opens its transition; with none, it says what follows instead", () => {
    const select = vi.fn();
    const { unmount } = render(<LeavingFields doc={review()} id="critic" select={select} />);
    expect(screen.getByText("Routing from critic")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Transition approved in review" }));
    expect(select).toHaveBeenCalledWith({ kind: "transition", conversation: "review", index: 0 });
    expect(screen.getByText("p10")).toBeDefined();
    unmount();
    render(<LeavingFields doc={review()} id="writer" select={select} />);
    expect(screen.getByText(/No transition leaves from it/u)).toBeDefined();
});
