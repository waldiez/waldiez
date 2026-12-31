/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { keepTheme, keptTheme, THEME_KEY, visitorStore } from "./theme";

function store(kept: Record<string, string> = {}): Pick<Storage, "getItem" | "setItem"> {
    return {
        getItem: key => kept[key] ?? null,
        setItem: (key, value) => {
            kept[key] = value;
        },
    };
}

const refusing: Pick<Storage, "getItem" | "setItem"> = {
    getItem: () => {
        throw new Error("storage is off");
    },
    setItem: () => {
        throw new Error("storage is off");
    },
};

test("a theme kept is read back; nothing kept, or what is not a theme, is the system's", () => {
    const kept = store();
    keepTheme(kept, "dark");
    expect(keptTheme(kept)).toBe("dark");
    expect(keptTheme(store())).toBe("system");
    expect(keptTheme(store({ [THEME_KEY]: "sepia" }))).toBe("system");
    expect(keptTheme(undefined)).toBe("system");
});

test("a browser that keeps nothing: the system's theme, and keeping does nothing", () => {
    expect(keptTheme(refusing)).toBe("system");
    expect(() => {
        keepTheme(refusing, "light");
    }).not.toThrow();
    expect(() => {
        keepTheme(undefined, "light");
    }).not.toThrow();
});

test("a browser that refuses its storage has none", () => {
    expect(visitorStore()).toBe(window.localStorage);
    vi.spyOn(window, "localStorage", "get").mockImplementation(() => {
        throw new DOMException("denied", "SecurityError");
    });
    expect(visitorStore()).toBeUndefined();
});
