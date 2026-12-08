/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { checkCases, type NeedCase } from "../../../testing/flows";
import { modelNeeds, needText, providerExtras, usesSystemModel } from "./needs";
import { parseFlow } from "./parse";
import type { Flow } from "./types";

function parsed(doc: unknown): Flow {
    const result = parseFlow(doc);
    if (!result.ok) {
        throw new Error(`the flow does not parse: ${JSON.stringify(result.problems)}`);
    }
    return result.flow;
}

// The Python side runs the same cases (`tests/test_need_cases.py`).
test.each(checkCases<NeedCase>("needs.json").map(([each, doc]) => [each.name, each, doc] as const))(
    "%s",
    (_name, each, doc) => {
        const flow = parsed(doc);
        expect(modelNeeds(flow).map(needText)).toEqual(each.needs);
        expect(usesSystemModel(flow)).toBe(each.system_model);
        expect(providerExtras(flow)).toEqual(each.extras);
    },
);
