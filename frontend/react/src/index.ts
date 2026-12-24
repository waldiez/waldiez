/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * `@waldiez/react`: the waldiez canvas, as a library.
 *
 * - `flow`: the format's types, and `parseFlow` to read a file as one.
 * - `run`: what a running flow says (`readEvent`), and its runs as state (`follow`).
 * - `avatars`: the characters participants are drawn as.
 * - `canvas`: `FlowView` (a flow and its runs, ready to embed) and its parts.
 * - `running`: `RunView`, a flow run from a page of its host's: its input, stepping, questions.
 * - `editor`: `Editor` (a flow to change, with undo, an inspector and its problems).
 */
export * from "./avatars";
export * from "./canvas";
export * from "./editor";
export * from "./flow";
export * from "./run";
export * from "./running";
export { VERSION } from "./version";
