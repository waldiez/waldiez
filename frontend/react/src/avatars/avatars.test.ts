/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { Hat, Neckwear, Outfit } from "./body";
import { lookFor, type CharacterKind, type Mood } from "./cast";
import { avatarSvg, avatarUrl, drawnCount, MAX_DRAWN, type Look } from "./draw";
import type { Antenna, Eyes, Mouth, Specs } from "./head";
import { boxOf, prop, PROP_NAMES } from "./props";

const BASE = lookFor({ name: "writer", kind: "llm" }, "idle");

/** Whether ``svg`` is one well-formed SVG element. */
function wellFormed(svg: string): boolean {
    const doc = new DOMParser().parseFromString(svg, "image/svg+xml");
    return doc.documentElement.nodeName === "svg" && doc.getElementsByTagName("parsererror").length === 0;
}

const SLOTS: { [K in keyof Look]?: readonly Look[K][] } = {
    outfit: ["vest", "suit", "stripes"] satisfies Outfit[],
    neck: ["gem", "tie", "bowtie", "none"] satisfies Neckwear[],
    specs: ["round", "square", "shades", "monocle", "none"] satisfies Specs[],
    face: ["smile", "blush", "open"] satisfies Mouth[],
    look: ["awake", "happy", "thinking", "busy", "asleep", "crashed"] satisfies Eyes[],
    top: ["", "gradcap", "hardhat", "tophat", "captain", "beanie", "headset", "refcap"] satisfies Hat[],
    ant: [0, 1, 2, "left", "right"] satisfies Antenna[],
    prop: ["", ...PROP_NAMES],
};

describe("drawing", () => {
    test.each(Object.entries(SLOTS).flatMap(([slot, values]) => values.map(v => [slot, v] as const)))(
        "%s %j draws",
        (slot, value) => {
            const look: Look = { ...BASE, [slot]: value };
            expect(wellFormed(avatarSvg(look))).toBe(true);
            expect(wellFormed(avatarSvg(look, "head"))).toBe(true);
        },
    );

    test.each(["#808080", "#000000", "#ffffff", "#f0e68c", "#2040ff", "#20ff40"])(
        "an accent of %s draws",
        accent => {
            expect(wellFormed(avatarSvg({ ...BASE, accent }))).toBe(true);
        },
    );

    test("the head crop leaves the prop out", () => {
        const look = { ...BASE, prop: "book" };
        expect(avatarSvg(look).length).toBeGreaterThan(avatarSvg(look, "head").length);
        expect(avatarSvg(look, "head")).toContain('viewBox="6 0 116 116"');
    });

    test("a name that is not a prop draws nothing, even one every object has", () => {
        expect(prop("constructor", "#000000")).toBe("");
        expect(prop("nope", "#000000")).toBe("");
        expect(boxOf("constructor")).toEqual(boxOf("book"));
    });
});

describe("the image's address", () => {
    test("the same look gives the same address", () => {
        const url = avatarUrl(BASE);
        expect(url.startsWith("data:image/svg+xml,")).toBe(true);
        expect(avatarUrl(BASE)).toBe(url);
        expect(avatarUrl(BASE, "head")).not.toBe(url);
    });

    test(`at most ${MAX_DRAWN} are kept, the one used longest ago going first`, () => {
        const first = avatarUrl({ ...BASE, accent: "#000001" });
        for (let i = 0; i < MAX_DRAWN + 5; i++) {
            avatarUrl({ ...BASE, accent: `#1${i.toString(16).padStart(5, "0")}` });
            avatarUrl({ ...BASE, accent: "#000001" }); // kept in use, so never the oldest
        }
        expect(drawnCount()).toBe(MAX_DRAWN);
        expect(avatarUrl({ ...BASE, accent: "#000001" })).toBe(first);
    });
});

describe("characters", () => {
    const kinds: CharacterKind[] = ["llm", "human", "function", "agent", "flow"];

    test("colour marks the kind; the name decides the rest, the same every time", () => {
        const accents = kinds.map(kind => lookFor({ name: "x", kind }, "idle").accent);
        expect(new Set(accents).size).toBe(kinds.length);
        expect(lookFor({ name: "writer", kind: "llm" }, "idle")).toEqual(BASE);
        const names = ["writer", "critic", "triage", "billing", "tech", "checker"];
        const looks = names.map(name => JSON.stringify(lookFor({ name, kind: "llm" }, "idle")));
        expect(new Set(looks).size).toBeGreaterThan(1);
    });

    test.each<[Mood, Partial<Look>]>([
        ["idle", { look: "awake" }],
        ["speaking", { look: "happy", face: "open" }],
        ["thinking", { look: "thinking" }],
        ["waiting", { look: "asleep" }],
        ["failed", { look: "crashed", face: "open" }],
    ])("%s shows in the face", (mood, expected) => {
        expect(lookFor({ name: "writer", kind: "llm" }, mood)).toMatchObject(expected);
    });

    test("the flow's own avatar has the last word, for the parts there are", () => {
        const avatar = {
            accent: "#123456",
            outfit: "suit",
            neck: "none",
            specs: "monocle",
            face: "blush",
            top: "tophat",
            ant: "left",
            prop: "book",
        };
        expect(lookFor({ name: "w", kind: "llm", avatar }, "idle")).toEqual({ ...avatar, look: "awake" });
    });

    test("parts that are not parts fall back, and no beard is ever drawn", () => {
        const avatar = { accent: "red", outfit: "cape", face: "beard", ant: 7, prop: "sword", top: "crown" };
        const look = lookFor({ name: "writer", kind: "llm", avatar }, "idle");
        expect(look).toEqual(BASE);
        expect(lookFor({ name: "w", kind: "human", avatar: { prop: "" } }, "idle").prop).toBe("");
    });

    test("dark glasses come off when the eyes are the point", () => {
        const who = { name: "w", kind: "llm" as const, avatar: { specs: "shades" } };
        expect(lookFor(who, "idle").specs).toBe("shades");
        expect(lookFor(who, "waiting").specs).toBe("round");
        expect(lookFor(who, "failed").specs).toBe("round");
    });
});
