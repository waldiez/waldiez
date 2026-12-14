/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What an empty folder offers: how to begin, and examples to begin from. An
 * example opens as a copy, in the folder once saved. Only examples that are
 * whole in one file are here, with no Python of their own to copy beside them.
 */
import type { JsonObject } from "@waldiez/react";
import type { ReactElement } from "react";

import planning from "../../../examples/planning/planning.waldiez?raw";
import reflection from "../../../examples/reflection/reflection.waldiez?raw";
import specialists from "../../../examples/specialists/specialists.waldiez?raw";
import comedians from "../../../examples/standup-comedians/standup-comedians.waldiez?raw";

/** An example to start from: its file's name, its flow, and what the flow says of itself. */
export interface Example {
    readonly file: string;
    readonly doc: JsonObject;
    readonly name: string;
    readonly description: string;
}

export const EXAMPLES: readonly Example[] = [
    example("standup-comedians", comedians),
    example("specialists", specialists),
    example("reflection", reflection),
    example("planning", planning),
];

function example(file: string, text: string): Example {
    const doc = JSON.parse(text) as JsonObject & { readonly name: string; readonly description: string };
    return { file: `${file}.waldiez`, doc, name: doc.name, description: doc.description };
}

export function Starting({ onExample }: { readonly onExample: (example: Example) => void }): ReactElement {
    return (
        <div className="wz-edit-empty">
            <p>No flows here yet: name one and press New, or drop a .waldiez file here.</p>
            <h2>Or start from an example</h2>
            <ul className="wz-edit-examples">
                {EXAMPLES.map(one => (
                    <li key={one.file}>
                        <button
                            type="button"
                            onClick={() => {
                                onExample(one);
                            }}
                        >
                            {one.name}
                        </button>
                        <span>{one.description}</span>
                    </li>
                ))}
            </ul>
        </div>
    );
}
