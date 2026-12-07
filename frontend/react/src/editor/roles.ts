/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A participant's part in a conversation, in words: whether it starts it, its
 * place in turn order (said as round robin when that is how the conversation
 * moves on by default), and whether the conversation's result is its turn.
 */
import type { Id, JsonObject, JsonValue } from "../flow";
import { getIn } from "./doc";

/** 1st, 2nd, 3rd, 4th… 11th, 12th, 13th, 21st. */
export function ordinal(n: number): string {
    const tens = n % 100;
    const ones = n % 10;
    if (tens < 11 || tens > 13) {
        if (ones === 1) {
            return `${String(n)}st`;
        }
        if (ones === 2) {
            return `${String(n)}nd`;
        }
        if (ones === 3) {
            return `${String(n)}rd`;
        }
    }
    return `${String(n)}th`;
}

/** What ``pid`` does in ``cid``, or "" when it is not one of its participants. */
export function roleIn(doc: JsonObject, pid: Id, cid: Id): string {
    const at = ["conversations", cid];
    const members = getIn(doc, [...at, "participants"]);
    const place = Array.isArray(members) ? (members as readonly JsonValue[]).indexOf(pid) : -1;
    if (place === -1) {
        return "";
    }
    const order =
        getIn(doc, [...at, "routing", "default", "kind"]) === "round_robin" ? "round robin" : "turn order";
    return [
        ...(getIn(doc, [...at, "start", "speaker"]) === pid ? ["starts it"] : []),
        `${ordinal(place + 1)} in ${order}`,
        ...(getIn(doc, [...at, "result", "from"]) === "participant" &&
        getIn(doc, [...at, "result", "participant"]) === pid
            ? ["its result"]
            : []),
    ].join(", ");
}
