// SPDX-License-Identifier: Apache-2.0
// The theme switch (select.wz-theme): the system's scheme ("os"), light or dark. Kept as
// TypeDoc keeps its own ("tsd-theme" in localStorage, set as <html data-theme>), so the
// guide, the Python API and the React API share one choice. Each page's <head> sets
// data-theme before it is drawn; this keeps the switch and the screenshots in step.
(() => {
    const KEY = "tsd-theme";
    const THEMES = ["os", "light", "dark"];
    const read = () => {
        try {
            const kept = localStorage.getItem(KEY);
            return THEMES.includes(kept) ? kept : "os";
        } catch {
            return "os"; // storage off: the system's
        }
    };
    // A screenshot's dark twin is a <source> picked by a media query, which sees the
    // system's scheme only: point it at the reader's choice.
    const MEDIA = { os: "(prefers-color-scheme: dark)", light: "not all", dark: "all" };
    const apply = (theme) => {
        document.documentElement.dataset.theme = theme;
        for (const source of document.querySelectorAll("picture > source")) {
            source.media = MEDIA[theme];
        }
        for (const select of document.querySelectorAll("select.wz-theme")) {
            select.value = theme;
        }
    };
    apply(read());
    for (const select of document.querySelectorAll("select.wz-theme")) {
        select.addEventListener("change", () => {
            try {
                localStorage.setItem(KEY, select.value);
            } catch {
                // storage off: this page only
            }
            apply(select.value);
        });
    }
})();
