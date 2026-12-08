/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { checkFlow, parseFlow } from "../flow";
import { blankFlow } from "./blank";

test.each([
    ["Customer desk", "customer-desk", "Customer desk", "customer-desk"],
    ["my_flow", "my_flow", "my_flow", "my-flow"],
    ["  ", "flow", "New flow", "flow"],
])("a new flow named %j is a flow that loads, with id %s", (name, id, named, agent) => {
    const doc = blankFlow(name);
    expect([doc["id"], doc["name"], (doc["agent"] as { name: string }).name]).toEqual([id, named, agent]);
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(`a new flow does not parse: ${JSON.stringify(parsed.problems)}`);
    }
    expect(checkFlow(parsed.flow)).toEqual([]);
});
