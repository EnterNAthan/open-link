"""Pauses and reading inside a page. Pauses between actions come from limits (lesson L-003).

No disguise here: only the rhythm of someone who reads. rng and sleep are injected so that
tests run instantly.
"""

import math
import random
import time
from collections.abc import Callable

from playwright.sync_api import Page

READ_MIN = 8.0
READ_MAX = 25.0
# A page this tall (px) or taller takes the longest reading time.
LONG_PAGE = 6000
MAX_STEPS = 12

# The document if it scrolls. Otherwise the largest visible element that scrolls vertically
# (a page with a fixed body and a scrolling <main>). Its center is where the wheel goes.
_SCROLL_AREA_JS = """() => {
    const root = document.documentElement;
    const clipped = (value) => value === 'hidden' || value === 'clip';
    const viewportOverflow = getComputedStyle(root).overflowY !== 'visible'
        ? getComputedStyle(root).overflowY
        : getComputedStyle(document.body).overflowY;
    const document_ = {
        height: root.scrollHeight, view: window.innerHeight, top: window.scrollY, point: null,
    };
    if (root.scrollHeight - window.innerHeight > 1 && !clipped(viewportOverflow)) {
        return document_;
    }
    let best = null, bestArea = 0;
    for (const el of document.body.querySelectorAll('*')) {
        if (el.scrollHeight <= el.clientHeight + 1) continue;
        if (!['auto', 'scroll', 'overlay'].includes(getComputedStyle(el).overflowY)) continue;
        if (el.checkVisibility && !el.checkVisibility()) continue;
        const rect = el.getBoundingClientRect();
        const width = Math.min(rect.right, window.innerWidth) - Math.max(rect.left, 0);
        const height = Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0);
        if (width > 0 && height > 0 && width * height > bestArea) {
            best = {el, rect, width, height};
            bestArea = width * height;
        }
    }
    if (!best) return document_;
    return {
        height: best.el.scrollHeight, view: best.el.clientHeight, top: best.el.scrollTop,
        point: [
            Math.max(best.rect.left, 0) + best.width / 2,
            Math.max(best.rect.top, 0) + best.height / 2,
        ],
    };
}"""


class Human:
    def __init__(
        self,
        rng: random.Random | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.rng = rng or random.Random()
        self.sleep = sleep

    def pause(self, low: float = 0.6, high: float = 2.0) -> None:
        """Short wait before a click or after a navigation."""
        self.sleep(self.rng.uniform(low, high))

    def reading_time(self, height: int) -> float:
        share = min(max(height, 0) / LONG_PAGE, 1.0)
        seconds = READ_MIN + (READ_MAX - READ_MIN) * share
        return min(READ_MAX, max(READ_MIN, seconds * self.rng.uniform(0.85, 1.15)))

    def read(self, page: Page) -> None:
        """Scroll down by irregular steps. The total wait is the reading time.

        The height is measured again after every step: the page can grow while it is read.
        The total time grows with it, never beyond READ_MAX, and there are never more than
        MAX_STEPS steps.
        """
        area = self._measure(page)
        tallest = area["height"]
        total = self.reading_time(tallest)
        slept, steps = 0.0, 0
        while steps < MAX_STEPS and area["height"] - area["view"] - area["top"] > 0:
            reach = area["height"] - area["view"] - area["top"]
            step = max(1, int(area["view"] * self.rng.uniform(0.3, 0.9)))
            if area["point"]:
                page.mouse.move(*area["point"])
            page.mouse.wheel(0, step)
            # Share of the remaining time for this step, given the steps still expected.
            still = math.ceil(max(reach - step, 0) / (area["view"] * 0.6))
            expected_left = min(MAX_STEPS - steps - 1, still)
            weight = self.rng.uniform(0.5, 1.5)
            wait = (total - slept) * weight / (weight + expected_left)
            self.sleep(wait)
            slept += wait
            steps += 1
            area = self._measure(page)
            if area["height"] > tallest:
                tallest = area["height"]
                total = min(READ_MAX, max(total, self.reading_time(tallest)))
        if total > slept:
            self.sleep(total - slept)

    @staticmethod
    def _measure(page: Page) -> dict:
        """The area that scrolls: height, visible height, position, and where to put the mouse.

        point is None when the document scrolls (the mouse stays where it is).
        """
        area = page.evaluate(_SCROLL_AREA_JS)
        area["view"] = int(area["view"]) or 800
        return area
