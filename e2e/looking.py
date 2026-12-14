# SPDX-License-Identifier: Apache-2.0
"""A page watched while a journey uses it, and looked at where it shows something new.

Watched: an exception nothing caught, or an error on the console, fails the
journey at its end. Looked at (`Watched.look`), in light and in dark: what axe
finds serious or critical, or under a WCAG 2.2 A or AA criterion, fails it there.
axe is the one the frontend's unit tests use, which judge no colour: a page laid
out in a browser is needed for that.
"""

from dataclasses import dataclass, field
from typing import cast

from playwright.async_api import ConsoleMessage, Page

from .stack import OUT, ROOT

AXE = ROOT / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
#: axe's findings inside ``within``, once what fades has faded: rule, impact, WCAG or not, where.
FINDINGS = """async within => {
    const ends = a => a.effect?.getComputedTiming().iterations !== Infinity;
    for (let round = 0; round < 5; round++) {
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const going = document.getAnimations().filter(a => a.playState === "running" && ends(a));
        if (going.length === 0) break;
        await Promise.allSettled(going.map(a => a.finished));
    }
    const found = await axe.run(within, { resultTypes: ["violations"] });
    return found.violations.flatMap(v => v.nodes.map(n => ({
        rule: v.id,
        impact: v.impact ?? "",
        wcag: v.tags.some(t => /^wcag2\\d?aa?$/.test(t)),
        where: n.target.join(" "),
        why: ([...n.any, ...n.all, ...n.none][0] ?? {}).message ?? v.help,
    })));
}"""


@dataclass
class Watched:
    """A journey's page, and what went wrong on it."""

    page: Page
    #: The journey, for the names of its pictures.
    journey: str
    #: What axe reads: the whole page, or the part of a host's page that is ours.
    within: str = "html"
    problems: list[str] = field(default_factory=list[str])

    def __post_init__(self) -> None:
        """Hear the page's errors."""
        self.page.on("pageerror", lambda error: self.problems.append(f"uncaught: {error}"))
        self.page.on("console", self._said)

    def _said(self, message: ConsoleMessage) -> None:
        if message.type == "error":
            self.problems.append(f"console: {message.text}")

    async def look(self, at: str) -> None:
        """Take a picture of what is shown, and judge it, in each colour scheme."""
        if not await self.page.evaluate("() => 'axe' in window"):
            _ = await self.page.evaluate(AXE.read_text("utf-8"))
        wrong: list[str] = []
        for scheme in ("light", "dark"):
            await self.page.emulate_media(color_scheme=scheme)
            found = cast(
                "list[dict[str, str | bool]]", await self.page.evaluate(FINDINGS, self.within)
            )
            OUT.mkdir(exist_ok=True)
            picture = OUT / f"{self.journey}-{at.replace(' ', '-')}-{scheme}.png"
            _ = await self.page.screenshot(path=picture)
            wrong += [
                f"{at}, {scheme}: {f['rule']} ({f['impact']}) {f['where']}: {f['why']}"
                for f in found
                if f["wcag"] or f["impact"] in {"serious", "critical"}
            ]
        assert wrong == [], "\n".join(wrong)
