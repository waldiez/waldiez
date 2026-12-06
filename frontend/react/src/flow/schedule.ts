/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What is wrong in a schedule that its shape does not say (`waldiez/flow/schedules.py`). */
import { quoted, type Problem } from "./problems";
import type { Schedule } from "./types";

/**
 * The moments Python's `datetime.fromisoformat` reads, in their extended form:
 * a date, then a time of hours, minutes or seconds (with a fraction), then an
 * offset or `Z`.
 */
const MOMENT =
    /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2})(?::(\d{2})(?::(\d{2})(?:[.,]\d{1,6})?)?)?(?:Z|[+-]\d{2}(?::?\d{2}(?::?\d{2})?)?)?)?$/;

/** What is wrong in ``schedule`` (at ``at``). */
export function scheduleProblems(at: string, schedule: Schedule): Problem[] {
    const problems: Problem[] = [];
    const tz = schedule.type === "interval" ? undefined : schedule.tz;
    if (tz !== undefined && !isTimeZone(tz)) {
        problems.push(error(`${at}/tz`, `${quoted(tz)} is not a time zone (IANA, Europe/Athens)`));
    }
    if (schedule.type === "once" && !isMoment(schedule.at)) {
        problems.push(
            error(`${at}/at`, `${quoted(schedule.at)} is not an ISO 8601 moment (2026-12-24T18:00)`),
        );
    }
    return problems;
}

function error(pointer: string, message: string): Problem {
    return { pointer, message, severity: "error" };
}

/** Whether ``tz`` names a time zone this browser knows. */
export function isTimeZone(tz: string): boolean {
    try {
        new Intl.DateTimeFormat("en", { timeZone: tz }).format(0);
        return true;
    } catch (failed: unknown) {
        if (failed instanceof RangeError) {
            return false;
        }
        throw failed;
    }
}

/** Whether ``text`` is a moment, with a date and time that exist. */
export function isMoment(text: string): boolean {
    const found = MOMENT.exec(text);
    if (found === null) {
        return false;
    }
    // The pattern has six groups, so the slice has six numbers (a time left out is 0).
    const [year, month, day, hour, minute, second] = found
        .slice(1, 7)
        .map((n: string | undefined) => Number(n ?? "0")) as [number, number, number, number, number, number];
    const date = new Date(Date.UTC(year, month - 1, day));
    return (
        date.getUTCMonth() === month - 1 &&
        date.getUTCDate() === day &&
        hour < 24 &&
        minute < 60 &&
        second < 60
    );
}
