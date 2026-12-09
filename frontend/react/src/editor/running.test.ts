/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { drop, example, put } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { install, settings, shellWord, ways } from "./running";

function flowOf(doc: unknown): Flow {
    const result = parseFlow(doc);
    if (!result.ok) {
        throw new Error(`the flow does not parse: ${JSON.stringify(result.problems)}`);
    }
    return result.flow;
}

test.each([
    ["review.waldiez", "review.waldiez"],
    ["my flow.waldiez", "'my flow.waldiez'"],
    ["it's.waldiez", `'it'"'"'s.waldiez'`],
])("%s is the shell word %s", (text, word) => {
    expect(shellWord(text)).toBe(word);
});

test("the keys to set: one per provider, naming its models, then the system's model", () => {
    const doc = example("support.waldiez");
    put(doc, "models.smart", { provider: "anthropic", model: "claude-opus-5-5" });
    expect(settings(flowOf(doc))).toEqual([
        {
            says: "the anthropic key, for models fast, smart",
            variables: ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"],
        },
        {
            says: "the provider wactorz runs with, for what names no model of its own (or --llm; else anthropic)",
            variables: ["LLM_PROVIDER"],
        },
        { says: "its model (or --model; else wactorz's default for it)", variables: ["LLM_MODEL"] },
        { says: "its key, where the provider's own variable is not set", variables: ["LLM_API_KEY"] },
    ]);
    put(doc, "models", {
        fast: { provider: "openai", model: "gpt-5" },
        default: { provider: "ollama", model: "x" },
    });
    expect(settings(flowOf(doc))).toEqual([
        { says: "the openai key, for model fast", variables: ["OPENAI_API_KEY"] },
    ]);
});

test("the install command adds MCP's client and the providers' wactorz extras", () => {
    expect(install(undefined)).toBe(`pip install "waldiez>=0.8.0a0"`);
    expect(install(flowOf(example("review.waldiez")))).toBe(`pip install "waldiez>=0.8.0a0"`);
    expect(install(flowOf(example("support.waldiez")))).toBe(
        `pip install "waldiez[mcp]>=0.8.0a0" "wactorz[anthropic]"`,
    );
});

test("a flow that asks wactorz actors is not run here; one that asks none is", () => {
    const commands = (flow: Flow | undefined): (string | undefined)[] =>
        ways("x.waldiez", flow).map(way => way.command ?? way.not);
    expect(commands(flowOf(example("support.waldiez")))).toEqual([
        `pip install "waldiez[mcp]>=0.8.0a0" "wactorz[anthropic]"`,
        "waldiez edit x.waldiez",
        "waldiez validate x.waldiez",
        "not for this flow: it asks wactorz actors (uptime), and a run here has none",
        "waldiez run --wactorz x.waldiez",
        "waldiez export x.waldiez",
    ]);
    expect(commands(undefined)[3]).toBe("waldiez run x.waldiez");
});

test("a flow with no models needs only the system's model set", () => {
    const doc = example("review.waldiez");
    drop(doc, "models");
    drop(doc, "participants.writer.model");
    drop(doc, "participants.critic.model");
    expect(settings(flowOf(doc)).map(s => s.variables)).toEqual([
        ["LLM_PROVIDER"],
        ["LLM_MODEL"],
        ["LLM_API_KEY"],
    ]);
});
