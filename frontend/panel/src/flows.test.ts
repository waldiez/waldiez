/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example } from "../../testing/flows";
import { agentOf, readListing } from "./flows";

test("each listed agent with its flow, and one whose flow is not a flow with why", () => {
    const listing = readListing({
        flows: [
            { agent: "draft-review", flow: example("review.waldiez") },
            { agent: "broken", flow: { schema: 1 } },
        ],
    });
    expect(listing.map(l => [l.agent, l.ok])).toEqual([
        ["draft-review", true],
        ["broken", false],
    ]);
    const [, broken] = listing;
    expect(broken?.ok === false && broken.problems.length).toBeGreaterThan(0);
});

test.each([[null], [[]], [{}], [{ flows: "x" }]])("%j lists nothing", value => {
    expect(readListing(value)).toEqual([]);
});

test("entries without an agent's name are left out", () => {
    const flow = example("review.waldiez");
    expect(readListing({ flows: [null, { flow }, { agent: "", flow }, { agent: 3, flow }] })).toEqual([]);
});

test.each([
    ["extensions/waldiez/draft-review/turns", "draft-review"],
    ["extensions/waldiez//turns", undefined],
    ["extensions/waldiez/a/turns/more", undefined],
    ["extensions/waldiez/a/other", undefined],
    ["agents/a/turns", undefined],
    ["extensions/other/a/turns", undefined],
    ["waldiez/a/turns", undefined],
    ["extensions", undefined],
])("%s is of %j", (topic, agent) => {
    expect(agentOf(topic)).toBe(agent);
});
