/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * One flow agent, drawn with its runs live: a run started here on what is
 * typed, and the questions its runs wait on a person for, answered here. While
 * a run of it is going, its questions are read every `ASK_EVERY_MS`.
 */
import { FlowView, givenInput, inputHint, type ColorScheme, type Flow, type Runs } from "@waldiez/react";
import { useEffect, useId, useState, type ReactElement } from "react";

import { answerOf, posted, QUESTIONS_ROUTE, readOpen, runsRoute, type Open } from "./asking";
import type { PanelHost } from "./host";

const NONE: readonly Open[] = [];

/** How often the questions are read while a run is going. */
export const ASK_EVERY_MS = 1500;

export interface RunningProps {
    readonly host: PanelHost;
    readonly agent: string;
    readonly flow: Flow;
    readonly runs: Runs | undefined;
    readonly colorMode: ColorScheme;
    /** How often the questions are read while a run is going. */
    readonly askEveryMs?: number;
    /** Opens a copy of the agent's flow in the editor. */
    readonly onEdit: () => void;
}

export function Running({
    host,
    agent,
    flow,
    runs,
    colorMode,
    askEveryMs = ASK_EVERY_MS,
    onEdit,
}: RunningProps): ReactElement {
    const inputId = useId();
    const [input, setInput] = useState("");
    const [trouble, setTrouble] = useState<string>();
    const [open, setOpen] = useState<readonly Open[]>([]);
    const going = runs !== undefined && [...runs.byId.values()].some(run => run.ended === undefined);

    useEffect(() => {
        if (!going) {
            return undefined;
        }
        const read = (): void => {
            void host.request(QUESTIONS_ROUTE).then(answer => {
                if (answer.ok) {
                    setOpen(readOpen(answer.value, agent));
                }
            });
        };
        read();
        const every = setInterval(read, askEveryMs);
        return () => {
            clearInterval(every);
        };
    }, [going, host, agent, askEveryMs]);

    const start = async (): Promise<void> => {
        setTrouble(undefined);
        const body = JSON.stringify({ input: givenInput(input) });
        const answer = await host.request(runsRoute(agent), posted(body));
        if (!answer.ok) {
            setTrouble(`Not run: ${answer.error}`);
        }
    };

    const reply = async (id: string, given: string): Promise<void> => {
        // The question answered is one shown, so one open.
        for (const question of open.filter(q => q.id === id)) {
            const { path, body } = answerOf(question, given);
            const answer = await host.request(path, posted(body));
            if (answer.ok) {
                setOpen(before => before.filter(q => q.id !== id));
            } else {
                setTrouble(`Not answered: ${answer.error}`);
            }
        }
    };

    return (
        <div className="wz-panel-running">
            <form
                className="wz-panel-start"
                onSubmit={event => {
                    event.preventDefault();
                    void start();
                }}
            >
                <label htmlFor={inputId}>Input</label>
                <textarea
                    id={inputId}
                    rows={1}
                    placeholder={inputHint(flow)}
                    value={input}
                    onChange={event => {
                        setInput(event.target.value);
                    }}
                />
                <button type="submit">Run</button>
                <button type="button" onClick={onEdit}>
                    Edit a copy
                </button>
                {trouble === undefined ? null : (
                    <span className="wz-panel-trouble" role="alert">
                        {trouble}
                    </span>
                )}
            </form>
            <div className="wz-panel-stage">
                <FlowView
                    flow={flow}
                    colorMode={colorMode}
                    {...(runs === undefined ? {} : { runs })}
                    questions={going ? open : NONE}
                    onAnswer={(id, given) => void reply(id, given)}
                />
            </div>
        </div>
    );
}
