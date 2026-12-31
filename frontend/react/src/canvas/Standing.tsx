/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a view cannot draw is said in its place, and the page around it stays: React takes
 * the whole page away when a part of it throws and nothing catches that. Given something
 * else to draw, the view is tried again.
 */
import { Component, type ReactNode } from "react";

import { Styles } from "./Styles";

interface StandingProps {
    /** What the view draws: another is tried anew. */
    readonly given: unknown;
    /** What could not be drawn, as a sentence starts with it. */
    readonly what: string;
    /** What the reader can still do. */
    readonly left?: ReactNode;
    readonly children: ReactNode;
}

interface StandingState {
    readonly given: unknown;
    readonly why?: string | undefined;
}

// React offers this to classes only.
export class Standing extends Component<StandingProps, StandingState> {
    override state: StandingState = { given: this.props.given };

    static getDerivedStateFromError(error: unknown): Partial<StandingState> {
        return { why: error instanceof Error ? error.message : String(error) };
    }

    static getDerivedStateFromProps(props: StandingProps, state: StandingState): StandingState | null {
        return props.given === state.given ? null : { given: props.given, why: undefined };
    }

    override render(): ReactNode {
        const { why } = this.state;
        if (why === undefined) {
            return this.props.children;
        }
        return (
            <div className="waldiez" data-color-mode="system">
                <Styles />
                <div className="wz-fallen" role="alert">
                    <p>{`${this.props.what} could not be drawn: ${why}`}</p>
                    {this.props.left}
                </div>
            </div>
        );
    }
}
