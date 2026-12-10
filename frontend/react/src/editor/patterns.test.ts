/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { checkFlow, parseFlow, type JsonObject } from "../flow";
import { blankFlow } from "./blank";
import { getIn, setIn } from "./doc";
import { insertPattern, PATTERNS, reroute, type PatternName } from "./patterns";

const NAMES = PATTERNS.map(([name]) => name);

/** What the problems panel says of ``doc``: none of it may be an error. */
function said(doc: JsonObject): string[] {
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        return parsed.problems.map(p => `error ${p.pointer} ${p.message}`);
    }
    return checkFlow(parsed.flow).map(p => `${p.severity} ${p.pointer}`);
}

/** A flow with nothing in it yet: no model, no participant, no conversation, no entry. */
const EMPTY: JsonObject = {
    schema: 1,
    id: "empty",
    name: "Empty",
    participants: {},
    conversations: {},
    agent: { name: "empty" },
};

test.each(NAMES)("%s makes a flow, its placeholders' empty prompts left to fill", (name: PatternName) => {
    const { doc, selection } = insertPattern(blankFlow("x"), name);
    expect(said(doc).every(line => /^warning \/participants\/[^/]+\/prompt$/u.test(line))).toBe(true);
    expect(said(doc).length).toBeGreaterThan(0);
    // Run after the flow's own conversation, given what it ended with.
    expect(selection.kind).toBe("conversation");
    const cid = "id" in selection ? selection.id : "";
    expect(getIn(doc, ["agent", "then"])).toContain(cid);
    expect(getIn(doc, ["conversations", cid, "start", "message"])).toBe("{previous.result}");
});

test.each(NAMES)(
    "%s in a flow with nothing is where a run starts, given the run's input",
    (name: PatternName) => {
        const { doc } = insertPattern(EMPTY, name);
        const entry = getIn(doc, ["agent", "entry"]);
        expect(typeof entry).toBe("string");
        expect(getIn(doc, ["conversations", entry as string, "start", "message"])).toBe("{input}");
        expect(said(doc).filter(line => line.startsWith("error"))).toEqual([]);
    },
);

test("inserted twice, a pattern takes new ids, and takes no participant of the flow's", () => {
    const once = insertPattern(blankFlow("x"), "reflection").doc;
    const twice = insertPattern(once, "reflection");
    expect(twice.selection).toEqual({ kind: "conversation", id: "reflection-1" });
    expect(getIn(twice.doc, ["conversations", "reflection-1", "participants"])).toEqual([
        "writer-1",
        "critic-1",
    ]);
    // The flow's own `you` and `assistant` stay its own.
    expect(
        getIn(insertPattern(blankFlow("x"), "chat").doc, ["conversations", "chat-1", "participants"]),
    ).toEqual(["assistant-1", "you-1"]);
    // Numbered roles count on.
    const experts = insertPattern(insertPattern(EMPTY, "choose").doc, "choose").doc;
    expect(getIn(experts, ["conversations", "choose-1", "participants"])).toEqual([
        "dispatcher-1",
        "expert-3",
        "expert-4",
    ]);
    const nested = insertPattern(insertPattern(EMPTY, "nested").doc, "nested").doc;
    expect(
        getIn(nested, ["conversations", "nested-1", "routing", "transitions", 0, "then", "conversation"]),
    ).toBe("ask-1");
});

test("a sub-conversation is reached from its caller only, not run on its own", () => {
    const { doc } = insertPattern(EMPTY, "nested");
    expect(getIn(doc, ["agent", "entry"])).toBe("nested");
    expect(getIn(doc, ["agent", "then"])).toBeUndefined();
});

test("the model picks with the flow's first model, or a new default one", () => {
    const by = (doc: JsonObject): unknown =>
        getIn(doc, ["conversations", "choose", "routing", "transitions", 0, "then", "by"]);
    expect(by(insertPattern({ ...EMPTY, models: { fast: { provider: "system" } } }, "choose").doc)).toEqual({
        model: "fast",
    });
    const made = insertPattern(EMPTY, "choose").doc;
    expect(by(made)).toEqual({ model: "default" });
    expect(getIn(made, ["models", "default"])).toEqual({ provider: "system" });
});

test("a sequence is two steps, one after the other; the second is selected", () => {
    const { doc, selection } = insertPattern(EMPTY, "sequence");
    expect(getIn(doc, ["agent", "entry"])).toBe("step-1");
    expect(getIn(doc, ["agent", "then"])).toEqual(["step-2"]);
    expect(getIn(doc, ["conversations", "step-2", "start", "message"])).toBe("{previous.result}");
    expect(selection).toEqual({ kind: "conversation", id: "step-2" });
});

test("handoffs: the triage passes to the specialists, who finish; nobody taking it fails", () => {
    const { doc } = insertPattern(EMPTY, "handoffs");
    expect(getIn(doc, ["participants", "triage", "handoffs"])).toEqual({
        to: ["specialist-1", "specialist-2"],
    });
    expect(getIn(doc, ["participants", "specialist-2", "handoffs"])).toEqual({ finish: true });
    expect(getIn(doc, ["conversations", "handoffs", "routing", "default", "outcome"])).toBe("failure");
});

describe("a pattern dropped on a conversation", () => {
    const review = (): JsonObject => insertPattern(EMPTY, "reflection").doc; // writer, critic
    const routing = (doc: JsonObject | undefined): unknown =>
        getIn(doc ?? {}, ["conversations", "reflection", "routing"]);

    test("takes over its routing, its participants as they are, in turn order", () => {
        const chat = reroute(review(), "reflection", "chat");
        expect(chat?.selection).toEqual({ kind: "conversation", id: "reflection" });
        expect(getIn(routing(chat?.doc) as JsonObject, ["transitions", 0, "when", "of", 0])).toEqual({
            kind: "from",
            participant: "critic", // the second in turn, the person answering the assistant
        });
        const approved = reroute(insertPattern(EMPTY, "chat").doc, "chat", "reflection");
        expect(
            getIn(approved?.doc ?? {}, [
                "conversations",
                "chat",
                "routing",
                "transitions",
                0,
                "when",
                "of",
                0,
            ]),
        ).toEqual({
            kind: "from",
            participant: "you", // the chat's second in turn is the reflection's critic
        });
        const chosen = reroute(review(), "reflection", "choose");
        expect(getIn(routing(chosen?.doc) as JsonObject, ["transitions", 0, "then"])).toEqual({
            kind: "choose",
            among: ["critic"],
            by: { model: "default" },
        });
        expect(routing(reroute(review(), "reflection", "group_chat")?.doc)).toEqual({
            default: { kind: "round_robin" },
        });
    });

    test("fills the roles it has nobody for with placeholders, joined after its own", () => {
        const one = insertPattern(EMPTY, "sequence").doc; // step-1, step-2: one each
        const reflected = reroute(one, "step-1", "reflection");
        expect(getIn(reflected?.doc ?? {}, ["conversations", "step-1", "participants"])).toEqual([
            "step-1",
            "critic",
        ]);
        expect(getIn(reflected?.doc ?? {}, ["participants", "critic"])).toEqual({
            kind: "llm",
            name: "critic",
            prompt: "",
        });
        expect(reflected?.added).toEqual(["critic"]);
        expect(reflected?.replaced).toBe(true);
    });

    test("raises a cap lower than the pattern's turns, and keeps one high enough, or none", () => {
        const one = insertPattern(EMPTY, "sequence").doc; // one turn each
        const reflected = reroute(one, "step-1", "reflection");
        // A one-turn step could never go back to the writer: its cap is raised to the pattern's.
        expect(getIn(reflected?.doc ?? {}, ["conversations", "step-1", "max_turns"])).toBe(6);
        expect(reflected?.raised).toBe(6);
        // A cap high enough, or none (the default, 10), is kept.
        expect(reroute(review(), "reflection", "choose")?.raised).toBeUndefined();
        const uncapped = setIn(one, ["conversations", "step-1", "max_turns"], undefined);
        expect(
            getIn(reroute(uncapped, "step-1", "reflection")?.doc ?? {}, [
                "conversations",
                "step-1",
                "max_turns",
            ]),
        ).toBeUndefined();
    });

    test("fills a dispatcher's experts, and an empty conversation's every role", () => {
        const one = insertPattern(EMPTY, "sequence").doc;
        const chosen = reroute(one, "step-1", "choose");
        expect(getIn(chosen?.doc ?? {}, ["conversations", "step-1", "participants"])).toEqual([
            "step-1",
            "expert-1",
        ]);
        const empty = setIn(one, ["conversations", "step-1"], { participants: [] });
        const chat = reroute(empty, "step-1", "chat");
        expect(getIn(chat?.doc ?? {}, ["participants", "you", "kind"])).toBe("human");
        expect(chat?.replaced).toBe(false);
        expect(reroute(empty, "step-1", "group_chat")?.added).toEqual([]);
        expect(reroute(review(), "reflection", "chat")?.added).toEqual([]);
    });

    test("is none for a pattern that is more than a routing, or for no conversation", () => {
        expect(reroute(EMPTY, "step-1", "chat")).toBeUndefined();
        expect(reroute(review(), "reflection", "handoffs")).toBeUndefined();
        expect(reroute(review(), "gone", "group_chat")).toBeUndefined();
    });
});
