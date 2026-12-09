/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, type Json } from "../../../testing/flows";
import { drawableFlow } from "./drawable";
import { parseFlow } from "./parse";
import type { Flow } from "./types";

type Doc = Record<string, Json>;

function review(): Doc {
    return example("review.waldiez") as Doc;
}

function flowOf(doc: Doc): Flow {
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

function participants(doc: Doc): Record<string, Record<string, Json>> {
    return doc["participants"] as Record<string, Record<string, Json>>;
}

test("a flow is drawn as it is", () => {
    expect(drawableFlow(review())).toEqual({ flow: review(), partial: false });
});

test("a flow being made, with nothing in it yet, is drawn: nothing is left out", () => {
    const empty = { ...review(), participants: {}, conversations: {} };
    expect(parseFlow(empty).ok).toBe(false);
    expect(drawableFlow(empty)).toEqual({ flow: empty, partial: false });
});

test("a part added with an error is left out; one drawn before is drawn as it was", () => {
    const before = flowOf(review());
    const doc = review();
    participants(doc)["writer"] = { ...participants(doc)["writer"], name: "" }; // cleared, to be typed again
    participants(doc)["helper"] = { kind: "llm", name: "" }; // added, not yet named
    const drawn = drawableFlow(doc, before);
    expect(drawn?.partial).toBe(true);
    expect(drawn?.flow.participants["writer"]?.name).toBe("writer");
    expect(Object.keys(drawn?.flow.participants ?? {})).toEqual(["writer", "critic"]);
});

test("a part put back that is still wrong where it is now is left out", () => {
    const before = flowOf(review());
    const doc = review();
    // A person now, with what only a model's participant has: putting that back does not fix it.
    participants(doc)["writer"] = { ...participants(doc)["writer"], kind: "human" };
    const drawn = drawableFlow(doc, before);
    expect(drawn?.partial).toBe(true);
    const writer = drawn?.flow.participants["writer"];
    expect(writer?.kind).toBe("human");
    expect(writer).not.toHaveProperty("model");
});

test("a list's item with an error is left out of the list", () => {
    const drawn = drawableFlow({ ...review(), tags: ["ok", 7] });
    expect(drawn?.flow.tags).toEqual(["ok"]);
});

test("what a flow cannot be without, wrong and never drawn, leaves nothing to draw", () => {
    expect(drawableFlow({ ...review(), name: 7 })).toBeUndefined();
    expect(drawableFlow({ ...review(), name: 7 }, flowOf(review()))?.flow.name).toBe("Draft review");
    const { agent: _agent, ...headless } = review();
    expect(drawableFlow(headless)).toBeUndefined();
    expect(drawableFlow("not a flow")).toBeUndefined();
});

test("past so many errors, nothing is drawn", () => {
    expect(drawableFlow({ ...review(), tags: Array<Json>(100).fill(7) })).toBeUndefined();
});
