/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put } from "../../../testing/flows";
import type { JsonObject } from "../flow";
import { ordinal, roleIn } from "./roles";

test.each([
    [1, "1st"],
    [2, "2nd"],
    [3, "3rd"],
    [4, "4th"],
    [11, "11th"],
    [12, "12th"],
    [13, "13th"],
    [21, "21st"],
    [22, "22nd"],
    [23, "23rd"],
    [101, "101st"],
    [111, "111th"],
])("ordinal %i is %s", (n, said) => {
    expect(ordinal(n)).toBe(said);
});

test("who starts it, its place in round robin or turn order, and whose turn is the result", () => {
    const review = example("review.waldiez") as JsonObject;
    expect(roleIn(review, "writer", "review")).toBe("starts it, 1st in round robin, its result");
    expect(roleIn(review, "critic", "review")).toBe("2nd in round robin");
    const support = example("support.waldiez") as JsonObject;
    expect(roleIn(support, "billing", "desk")).toBe("2nd in turn order");
    expect(roleIn(support, "billing", "status-check")).toBe("");
});

test("a conversation whose participants are not a list says nothing", () => {
    const flow = example("review.waldiez");
    put(flow, "conversations.review.participants", "writer");
    expect(roleIn(flow as JsonObject, "writer", "review")).toBe("");
});
