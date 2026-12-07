/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * When the flow agent runs by itself (`agent.schedule`, wactorz's schedule,
 * tagged by `type`), and the input those runs get (`agent.schedule_input`).
 * Switching kind keeps what still fits (the time zone; the time of day between
 * daily and weekly) and starts the rest at a value that is whole where one is
 * sensible; a moment or a cron expression starts empty, for the problem list
 * to ask for.
 */
import type { ReactElement } from "react";

import type { JsonObject, JsonValue } from "../flow";
import { getIn, isObject, type Path } from "./doc";
import { Check, NumberField, Select, TextField, type Put } from "./fields";
import { JsonField } from "./values";

export interface ScheduleProps {
    readonly doc: JsonObject;
    readonly put: Put;
    readonly settle: () => void;
}

const AT: Path = ["agent", "schedule"];

const KINDS: readonly (readonly [string, string])[] = [
    ["interval", "every so many seconds"],
    ["daily", "every day"],
    ["weekly", "on days of the week"],
    ["once", "once"],
    ["cron", "by a cron expression (export only)"],
];

const DAYS: readonly (readonly [string, string])[] = [
    ["mon", "Mon"],
    ["tue", "Tue"],
    ["wed", "Wed"],
    ["thu", "Thu"],
    ["fri", "Fri"],
    ["sat", "Sat"],
    ["sun", "Sun"],
];

function textOf(schedule: JsonObject, key: string): string | undefined {
    const value = schedule[key];
    return typeof value === "string" ? value : undefined;
}

/** A schedule of ``kind``, from what ``old`` had that fits it. */
function switched(kind: string, old: JsonObject): JsonObject {
    if (kind === "interval") {
        return { type: kind, seconds: 3600 };
    }
    const tz = textOf(old, "tz");
    const zone = tz === undefined ? {} : { tz };
    const time = old["type"] === "daily" || old["type"] === "weekly" ? textOf(old, "at") : undefined;
    const at = time ?? "09:00";
    switch (kind) {
        case "daily":
            return { type: kind, at, ...zone };
        case "weekly":
            return { type: kind, at, days: ["mon"], ...zone };
        case "once":
            return { type: kind, at: "", ...zone };
        default:
            return { type: kind, expr: "", ...zone };
    }
}

export function ScheduleFields({ doc, put, settle }: ScheduleProps): ReactElement {
    const value = getIn(doc, AT);
    const schedule = isObject(value) ? value : undefined;
    const kind = schedule?.["type"];
    const common = { put, settle };
    return (
        <>
            <Select
                label="Runs by itself"
                value={typeof kind === "string" ? kind : undefined}
                options={KINDS}
                unset="never: only when asked"
                onChange={chosen => {
                    put(AT, chosen === "" ? undefined : switched(chosen, schedule ?? {}));
                    settle();
                }}
            />
            {schedule === undefined ? null : <Details schedule={schedule} kind={kind} {...common} />}
            {schedule === undefined && getIn(doc, ["agent", "schedule_input"]) === undefined ? null : (
                <JsonField
                    {...common}
                    label="Input of a scheduled run"
                    path={["agent", "schedule_input"]}
                    value={getIn(doc, ["agent", "schedule_input"])}
                    placeholder="{}"
                    hint="Checked against the input schema."
                />
            )}
        </>
    );
}

function Details({
    schedule,
    kind,
    put,
    settle,
}: {
    readonly schedule: JsonObject;
    readonly kind: JsonValue | undefined;
    readonly put: Put;
    readonly settle: () => void;
}): ReactElement | null {
    const common = { put, settle };
    if (kind === "interval") {
        const seconds = schedule["seconds"];
        return (
            <NumberField
                {...common}
                label="Every (seconds)"
                path={[...AT, "seconds"]}
                value={typeof seconds === "number" ? seconds : undefined}
                min={1}
                empty="seconds"
                hint="At most a year (31536000)."
            />
        );
    }
    return (
        <>
            {kind === "daily" || kind === "weekly" ? (
                <TextField
                    {...common}
                    label="At (HH:MM)"
                    path={[...AT, "at"]}
                    value={textOf(schedule, "at")}
                    placeholder="09:00"
                    required
                />
            ) : null}
            {kind === "weekly" ? <Days schedule={schedule} {...common} /> : null}
            {kind === "once" ? (
                <TextField
                    {...common}
                    label="At (ISO 8601)"
                    path={[...AT, "at"]}
                    value={textOf(schedule, "at")}
                    placeholder="2026-12-24T18:00"
                    hint="In its time zone, when the moment names no offset."
                    required
                />
            ) : null}
            {kind === "cron" ? (
                <TextField
                    {...common}
                    label="Cron expression"
                    path={[...AT, "expr"]}
                    value={textOf(schedule, "expr")}
                    placeholder="0 9 * * mon-fri"
                    hint="The flow runner refuses cron; an export runs it with wactorz[cron]."
                    required
                />
            ) : null}
            <TextField
                {...common}
                label="Time zone"
                path={[...AT, "tz"]}
                value={textOf(schedule, "tz")}
                placeholder="the system's (IANA, as Europe/Athens)"
            />
        </>
    );
}

function Days({
    schedule,
    put,
    settle,
}: {
    readonly schedule: JsonObject;
    readonly put: Put;
    readonly settle: () => void;
}): ReactElement {
    const listed = schedule["days"];
    const days = Array.isArray(listed) ? (listed as readonly JsonValue[]) : [];
    return (
        <fieldset className="wz-field wz-days">
            <legend>On</legend>
            {DAYS.map(([day, label]) => (
                <Check
                    key={day}
                    label={label}
                    checked={days.includes(day)}
                    onChange={checked => {
                        // Kept in the week's order, whatever order they were picked in.
                        const next = DAYS.map(([d]) => d).filter(d =>
                            d === day ? checked : days.includes(d),
                        );
                        put([...AT, "days"], next);
                        settle();
                    }}
                />
            ))}
        </fieldset>
    );
}
