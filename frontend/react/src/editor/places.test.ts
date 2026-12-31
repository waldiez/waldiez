/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { placeWords } from "./places";

function review(): JsonObject {
    const doc = example("review.waldiez");
    put(doc, "conversations.review.name", "Review");
    put(doc, "conversations.review.routing.transitions.0.when", {
        kind: "any",
        of: [
            { kind: "from", participant: "ghost" },
            { kind: "not", condition: { kind: "tool_called", tool: "x" } },
        ],
    });
    return doc as JsonObject;
}

test.each([
    ["", "the file"],
    ["/name", "name"],
    ["/agent/schedule/tz", "the agent → schedule → time zone"],
    ["/agent/then/0", "the agent → then → #1"],
    ["/participants/writer/handoffs/to/0", "writer → handoffs → hands off to → #1"],
    ["/participants/writer/max_turns", "writer → most turns"],
    ["/conversations/review/start/speaker", "Review → who speaks first"],
    ["/conversations/review/start/message", "Review → start message"],
    ["/conversations/review/routing/default", "Review → default route"],
    [
        "/conversations/review/routing/transitions/0/when/of/0/participant",
        "Review → transition approved → when → part 1 → participant",
    ],
    [
        "/conversations/review/routing/transitions/0/when/of/1/condition/tool",
        "Review → transition approved → when → part 2 → not → tool",
    ],
    ["/conversations/review/routing/transitions/7/then", "Review → transition 8 → then"],
    ["/conversations/review/routing", "Review → routing"],
    ["/conversations/review/participants/1", "Review → participants → critic"],
    ["/conversations/gone/start", "gone → start"],
    ["/models/default/model", "model default → model"],
    ["/tools/search/include/0", "tool search → include → #1"],
    ["/participants/writer/constructor", "writer → constructor"],
    ["/ui/conversations/review", "the layout → conversations → review"],
])("%s is said as %s", (pointer, words) => {
    expect(placeWords(review(), pointer)).toBe(words);
});

test("a long text or one of several lines in a list is said by its place", () => {
    const doc = example("review.waldiez");
    put(doc, "participants.writer.prompt", ["short", "x".repeat(41), "a\nb"]);
    expect(
        ["0", "1", "2"].map(i => placeWords(doc as JsonObject, `/participants/writer/prompt/${i}`)),
    ).toEqual(["writer → prompt → short", "writer → prompt → #2", "writer → prompt → #3"]);
});
