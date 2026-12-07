/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Which character a participant gets, and how its mood shows.
 *
 * The drawing (`draw`, `head`, `body`, `props`, `svg`) is a copy of the
 * wactorz dashboard's (`frontend/src/ui/avatars/`), kept apart on purpose; this
 * file is waldiez's own. Colour marks a participant's kind, as everywhere on
 * the canvas, and its name decides the rest, so two participants of one kind
 * still look different and one looks the same on every page.
 *
 * A flow's own avatar (`ui.participants.<id>.avatar`, `agent.avatar`) comes from a
 * file, so it is read as untrusted: a part it names is used only when it is one
 * this folder draws, and anything else falls back to what the character had.
 */
import type { Avatar } from "../flow";
import type { Hat, Neckwear, Outfit } from "./body";
import type { Look } from "./draw";
import type { Antenna, Mouth, Specs } from "./head";
import { PROP_NAMES } from "./props";
import { isColour } from "./svg";

/** Who a character is drawn for: a participant of a kind, or the flow agent itself. */
export type CharacterKind = "llm" | "human" | "function" | "agent" | "flow";

/** What a character shows of the run: the live view's moods. */
export type Mood =
    /** Present, not its turn. */
    | "idle"
    /** It just spoke. */
    | "speaking"
    /** Its turn is being made: a model call, a tool, an answer awaited. */
    | "thinking"
    /** Not taking part right now: its conversation is over, or not reached yet. */
    | "waiting"
    /** Its run ended in failure. */
    | "failed";

/** Whom to draw. */
export interface Character {
    /** Its name, which the parts its kind leaves open are made up from. */
    readonly name: string;
    readonly kind: CharacterKind;
    /** What the flow asks of its avatar, if anything. */
    readonly avatar?: Avatar;
}

const OUTFITS: readonly Outfit[] = ["vest", "suit", "stripes"];
const NECKWEAR: readonly Neckwear[] = ["gem", "tie", "bowtie", "none"];
const SPECS: readonly Specs[] = ["round", "square", "shades", "monocle", "none"];
const MOUTHS: readonly Mouth[] = ["smile", "blush", "open"];
const HATS: readonly Hat[] = ["", "gradcap", "hardhat", "tophat", "captain", "beanie", "headset", "refcap"];
const ANTENNAE: readonly Antenna[] = [0, 1, 2, "left", "right"];

/** The parts a flow's avatar can name, other than its colour. */
export type Part = "outfit" | "neck" | "specs" | "face" | "top" | "ant" | "prop";

/**
 * What each part can be, as the drawing knows it: what a picker offers. A hat
 * of "" is the tuft, a prop of "" is nothing held.
 */
export const PARTS: Readonly<Record<Part, readonly (string | number)[]>> = {
    outfit: OUTFITS,
    neck: NECKWEAR,
    specs: SPECS,
    face: MOUTHS,
    top: HATS,
    ant: ANTENNAE,
    prop: ["", ...PROP_NAMES],
};

/** The character every other one starts from. */
const BASE: Look = {
    accent: "#4a9f45",
    outfit: "vest",
    neck: "gem",
    specs: "round",
    face: "smile",
    look: "awake",
    top: "",
    ant: 1,
    prop: "",
};

/** Each kind's colour (the canvas's, from waldiez 0.7) and what it holds. */
const KINDS: Readonly<Record<CharacterKind, Partial<Look>>> = {
    llm: { accent: "#4a9f45", prop: "thought" },
    human: { accent: "#9f5bbf", ant: 0, prop: "clipboard" },
    function: { accent: "#4aa3a6", prop: "function" },
    agent: { accent: "#c99a06", prop: "gear" },
    flow: { accent: "#ed8a34", outfit: "suit", neck: "tie", top: "captain" },
};

/** What each mood changes of a character: its eyes, and its mouth when it speaks or fails. */
const MOODS: Readonly<Record<Mood, Partial<Look>>> = {
    idle: {},
    speaking: { look: "happy", face: "open" },
    thinking: { look: "thinking" },
    waiting: { look: "asleep" },
    failed: { look: "crashed", face: "open" },
};

/** Four numbers from a name, the same every time, that differ between like names (FNV-1a, mixed). */
function fromName(name: string): readonly [number, number, number, number] {
    let h = 0x811c9dc5;
    for (let i = 0; i < name.length; i++) {
        h = Math.imul(h ^ name.charCodeAt(i), 0x01000193);
    }
    // Stirred once more, so that names differing in their last letter differ in every number.
    h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
    h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
    h ^= h >>> 16;
    return [h & 0xff, (h >>> 8) & 0xff, (h >>> 16) & 0xff, (h >>> 24) & 0xff];
}

/** The item of ``items`` that ``n`` picks. */
function pick<T>(items: readonly [T, ...T[]], n: number): T {
    // `n % items.length` is always an index of `items`; the fallback only tells the compiler so.
    /* v8 ignore next */
    return items[n % items.length] ?? items[0];
}

/** What a name alone decides: the outfit, the neckwear, the glasses and the antennae. */
function namedParts(name: string): Partial<Look> {
    const [a, b, c, d] = fromName(name);
    return {
        outfit: pick(["vest", "vest", "suit", "stripes"], a),
        neck: pick(["gem", "bowtie", "tie"], b),
        specs: pick(["round", "round", "square", "none"], c),
        ant: pick([0, 1, 2], d),
    };
}

/** ``value`` when it is one of ``allowed``, ``fallback`` when it is anything else. */
function oneOf<T extends string | number>(value: unknown, allowed: readonly T[], fallback: T): T {
    return allowed.find(item => item === value) ?? fallback;
}

/** ``look`` with the parts ``avatar`` names put in, each only when it is a part there is. */
function withParts(look: Look, avatar: Avatar): Look {
    const accent = avatar["accent"];
    return {
        accent: isColour(accent) ? accent : look.accent,
        outfit: oneOf(avatar["outfit"], OUTFITS, look.outfit),
        neck: oneOf(avatar["neck"], NECKWEAR, look.neck),
        specs: oneOf(avatar["specs"], SPECS, look.specs),
        face: oneOf(avatar["face"], MOUTHS, look.face),
        look: look.look,
        top: oneOf(avatar["top"], HATS, look.top),
        ant: oneOf(avatar["ant"], ANTENNAE, look.ant),
        prop: avatar["prop"] === "" ? "" : oneOf(avatar["prop"], PROP_NAMES, look.prop),
    };
}

/**
 * The character for ``who`` in ``mood``. Its kind gives its colour and what it
 * holds, its name the rest, and the flow's own avatar for it has the last word.
 * The eyes are the point of a character that is asleep or has failed, so dark
 * glasses come off for those two.
 */
export function lookFor(who: Character, mood: Mood): Look {
    const look = withParts({ ...BASE, ...namedParts(who.name), ...KINDS[who.kind] }, who.avatar ?? {});
    const eyesHidden = look.specs === "shades" && (mood === "waiting" || mood === "failed");
    return { ...look, ...MOODS[mood], ...(eyesHidden ? { specs: "round" as const } : {}) };
}
