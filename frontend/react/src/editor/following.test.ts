/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { addConversation, addParticipant, addTool, duplicateParticipant } from "./changes";
import { getIn, setIn } from "./doc";
import { followName, idOfName } from "./following";

const review = (): JsonObject => example("review.waldiez") as JsonObject;

test("a name makes an id: lowercased, accents dropped, the rest as -, from its first letter", () => {
    expect(
        ["Editor", "Café critic", "  2nd: reviewer!! ", "web.search", "snake_case_", "Κριτής", "42"].map(
            idOfName,
        ),
    ).toEqual(["editor", "cafe-critic", "nd-reviewer", "web-search", "snake_case", "", ""]);
    expect(idOfName(`a${"b".repeat(70)}`)).toHaveLength(64);
});

test("a new participant's id follows the name it is given, every reference with it", () => {
    const { doc: before } = addParticipant(review(), "llm", "review");
    const named = setIn(before, ["participants", "llm-1", "name"], "Editor");
    const made = followName(before, named, "participants", "llm-1");
    expect(made?.selection).toEqual({ kind: "participant", id: "editor" });
    expect(getIn(made?.doc, ["participants", "editor", "name"])).toBe("Editor");
    expect(getIn(made?.doc, ["participants", "llm-1"])).toBeUndefined();
    expect(getIn(made?.doc, ["conversations", "review", "participants"])).toEqual([
        "writer",
        "critic",
        "editor",
    ]);
});

test("a new conversation's id follows, with its place in the sequence", () => {
    const { doc: before } = addConversation(review());
    const named = setIn(before, ["conversations", "conversation-1", "name"], "Polish");
    const made = followName(before, named, "conversations", "conversation-1");
    expect(getIn(made?.doc, ["agent", "then"])).toEqual(["polish"]);
});

test("a copy's id follows its first name; a taken id gets a number", () => {
    const { doc: before } = duplicateParticipant(review(), "writer");
    const named = setIn(before, ["participants", "writer-2", "name"], "critic");
    expect(followName(before, named, "participants", "writer-2")?.selection).toEqual({
        kind: "participant",
        id: "critic-2",
    });
});

test("a new registered tool's id follows the name it is given", () => {
    const { doc: before } = addTool(review(), "registered");
    const named = setIn(before, ["tools", "registered-1", "name"], "web.search");
    expect(followName(before, named, "tools", "registered-1")?.selection).toEqual({
        kind: "tool",
        id: "web-search",
    });
});

test("the id stays: one the file came with, one named already, a name with no letters, the same id, or a flow that does not load", () => {
    const doc = review();
    const renamed = setIn(doc, ["participants", "writer", "name"], "Scribe");
    expect(followName(doc, renamed, "participants", "writer")).toBeUndefined();
    const { doc: fresh } = addParticipant(doc, "llm");
    const once = setIn(fresh, ["participants", "llm-1", "name"], "Editor");
    const twice = setIn(once, ["participants", "llm-1", "name"], "Chief");
    expect(followName(once, twice, "participants", "llm-1")).toBeUndefined();
    expect(followName(fresh, fresh, "participants", "llm-1")).toBeUndefined();
    const greek = setIn(fresh, ["participants", "llm-1", "name"], "Κριτής");
    expect(followName(fresh, greek, "participants", "llm-1")).toBeUndefined();
    const same = setIn(fresh, ["participants", "llm-1", "name"], "LLM 1");
    expect(followName(fresh, same, "participants", "llm-1")).toBeUndefined();
    const cleared = setIn(fresh, ["participants", "llm-1", "name"], 3);
    expect(followName(fresh, cleared, "participants", "llm-1")).toBeUndefined();
    // A flow that does not load: its references cannot be found, so one in a conversation stays.
    const { doc: joined } = addParticipant(doc, "llm", "review");
    const broken = setIn(setIn(joined, ["participants", "llm-1", "name"], "Editor"), ["schema"], 2);
    expect(followName(joined, broken, "participants", "llm-1")).toBeUndefined();
    // One in none is named nowhere else: it follows its name all the same.
    const alone = setIn(setIn(fresh, ["participants", "llm-1", "name"], "Editor"), ["schema"], 2);
    expect(followName(fresh, alone, "participants", "llm-1")?.selection).toEqual({
        kind: "participant",
        id: "editor",
    });
});

test("a numbered id that is long keeps within 64", () => {
    const long = `w${"x".repeat(63)}`;
    const { doc: before } = addParticipant(
        setIn(review(), ["participants", long], { kind: "human", name: "x" }),
        "human",
    );
    const named = setIn(before, ["participants", "human-1", "name"], long);
    const next = followName(before, named, "participants", "human-1")?.selection;
    expect(next).toEqual({ kind: "participant", id: `w${"x".repeat(61)}-2` });
});
