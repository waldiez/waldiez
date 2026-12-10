/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { getIn, setIn } from "./doc";
import { dropped, readDragged, type Dragged } from "./dragged";

const review = (): JsonObject => example("review.waldiez") as JsonObject;
const text = (item: Dragged): string => JSON.stringify(item);

test("what a drag carries is read back; anything else is nothing", () => {
    expect(readDragged(text({ what: "kind", kind: "human" }))).toEqual({ what: "kind", kind: "human" });
    expect(readDragged(text({ what: "kind", kind: "agent" }))).toEqual({ what: "kind", kind: "agent" });
    expect(readDragged(text({ what: "participant", id: "writer" }))).toEqual({
        what: "participant",
        id: "writer",
    });
    expect(readDragged(text({ what: "pattern", pattern: "chat" }))).toEqual({
        what: "pattern",
        pattern: "chat",
    });
    for (const other of [
        "not json",
        "null",
        "3",
        '{"what":"kind","kind":"robot"}',
        '{"what":"kind","kind":3}',
        '{"what":"participant"}',
        '{"what":"pattern","pattern":"swarm"}',
        '{"what":"pattern"}',
        "{}",
    ]) {
        expect(readDragged(other)).toBeUndefined();
    }
});

test("a kind dropped on a frame is a new participant in it; on no frame, in none", () => {
    const inReview = dropped(review(), { what: "kind", kind: "llm" }, "review");
    expect(inReview?.selection).toEqual({ kind: "participant", id: "llm-1", conversation: "review" });
    expect(getIn(inReview?.doc ?? {}, ["conversations", "review", "participants"])).toEqual([
        "writer",
        "critic",
        "llm-1",
    ]);
    expect(dropped(review(), { what: "kind", kind: "human" }, undefined)?.selection).toEqual({
        kind: "participant",
        id: "human-1",
    });
});

test("a participant dropped on a frame joins it; on no frame, or one that is gone, nothing changes", () => {
    const withLoose = {
        ...review(),
        participants: {
            ...(review()["participants"] as JsonObject),
            loose: { kind: "human", name: "loose" },
        },
    };
    const joined = dropped(withLoose, { what: "participant", id: "loose" }, "review");
    expect(getIn(joined?.doc ?? {}, ["conversations", "review", "participants"])).toEqual([
        "writer",
        "critic",
        "loose",
    ]);
    expect(joined?.selection).toEqual({ kind: "participant", id: "loose", conversation: "review" });
    expect(dropped(withLoose, { what: "participant", id: "loose" }, undefined)).toBeUndefined();
    expect(dropped(withLoose, { what: "participant", id: "gone" }, "review")).toBeUndefined();
});

test("a pattern dropped on a frame takes over its turns when it can, else it is inserted", () => {
    const rerouted = dropped(review(), { what: "pattern", pattern: "group_chat" }, "review");
    expect(getIn(rerouted?.doc ?? {}, ["conversations", "review", "routing"])).toEqual({
        default: { kind: "round_robin" },
    });
    expect(Object.keys(getIn(rerouted?.doc ?? {}, ["conversations"]) as JsonObject)).toEqual(["review"]);
    expect(rerouted?.notice).toBe("review now takes turns as a group chat: its routing replaced.");
    const inserted = dropped(review(), { what: "pattern", pattern: "handoffs" }, "review");
    expect(inserted?.selection).toEqual({ kind: "conversation", id: "handoffs" });
    expect(dropped(review(), { what: "pattern", pattern: "chat" }, undefined)?.selection).toEqual({
        kind: "conversation",
        id: "chat",
    });
});

test("a pattern dropped on a frame says what it took away and what it added", () => {
    const one: JsonObject = {
        participants: { solo: { kind: "llm", name: "Solo", prompt: "" } },
        conversations: { talk: { name: "Talk", participants: ["solo"], start: { speaker: "solo" } } },
    };
    expect(dropped(one, { what: "pattern", pattern: "reflection" }, "talk")?.notice).toBe(
        "Talk now takes turns as a reflection loop: critic added.",
    );
    const routed = { ...one, conversations: { talk: { participants: [], routing: { default: {} } } } };
    expect(dropped(routed, { what: "pattern", pattern: "choose" }, "talk")?.notice).toBe(
        "talk now takes turns as a model picks the speaker: its routing replaced; dispatcher, expert-1 added.",
    );
    expect(dropped(one, { what: "pattern", pattern: "group_chat" }, "talk")?.notice).toBe(
        "Talk now takes turns as a group chat.",
    );
    expect(dropped(one, { what: "pattern", pattern: "handoffs" }, "talk")?.notice).toBeUndefined();
    const capped = setIn(one, ["conversations", "talk", "max_turns"], 1);
    expect(dropped(capped, { what: "pattern", pattern: "chat" }, "talk")?.notice).toBe(
        "Talk now takes turns as a chat: you added; max turns raised to 20.",
    );
});

test("a function dragged onto a flow with no tool to call adds nothing", () => {
    expect(dropped(review(), { what: "kind", kind: "function" }, "review")).toBeUndefined();
});
