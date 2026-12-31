/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { isMoment, isTimeZone } from "./schedule";

test.each([
    "2026-12-24",
    "2026-12-24T18",
    "2026-12-24T18:00",
    "2026-12-24 18:00:59",
    "2026-12-24T18:00:00.123456",
    "2026-12-24T18:00Z",
    "2026-12-24T18:00+02:00",
    "2026-12-24T18:00-0230",
    "2028-02-29",
])("%s is a moment", text => {
    expect(isMoment(text)).toBe(true);
});

test.each([
    "christmas",
    "2026-13-01",
    "2026-02-30",
    "2027-02-29",
    "2026-12-24T24:00",
    "2026-12-24T18:60",
    "2026-12-24T18:00:60",
])("%s is not a moment", text => {
    expect(isMoment(text)).toBe(false);
});

test("a time zone is one the browser knows", () => {
    expect(isTimeZone("Europe/Athens")).toBe(true);
    expect(isTimeZone("Mars/Olympus")).toBe(false);
});

test("a time zone is written as its name is, as Python reads it", () => {
    expect(["UTC", "Asia/Kolkata", "Asia/Calcutta"].map(isTimeZone)).toEqual([true, true, true]);
    expect(["utc", "+02:00", "EUROPE/ATHENS"].map(isTimeZone)).toEqual([false, false, false]);
});

test("anything but a refused time zone is not this check's to explain", () => {
    // A function, not an arrow: `new Intl.DateTimeFormat(...)` calls it as a constructor.
    const spy = vi.spyOn(Intl, "DateTimeFormat").mockImplementation(function broken() {
        throw new TypeError("broken");
    });
    try {
        expect(() => isTimeZone("UTC")).toThrow("broken");
    } finally {
        spy.mockRestore();
    }
});
