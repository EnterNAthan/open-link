"""Real offline Chromium: known URLs serve local files, every other request is aborted."""

from pathlib import Path

from playwright.sync_api import Locator, Page, Route

TESTDATA = Path(__file__).resolve().parent.parent / "testdata" / "linkedin"


class FakeBrowser:
    """contracts.Browser without pauses.

    Map URLs to testdata pages: browser.pages[url] = "profile_connect" (file name without
    extension) or an inline HTML string starting with "<". Set browser.guard to a callable
    taking the page to plug the real guard.
    """

    def __init__(self, page: Page) -> None:
        self.page = page
        self.pages: dict[str, str] = {}
        self.opened: list[str] = []
        self.guard = None
        page.context.route("**/*", self._serve)

    def _serve(self, route: Route) -> None:
        source = self.pages.get(route.request.url)
        if source is None:
            route.abort()
            return
        if not source.startswith("<"):
            source = (TESTDATA / f"{source}.html").read_text(encoding="utf-8")
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=source)

    def open(self, url: str) -> None:
        if url not in self.pages:
            raise AssertionError(f"No test page for {url}")
        self.opened.append(url)
        self.page.goto(url)
        self.check()

    def read(self) -> None:
        pass

    def click(self, locator: Locator) -> None:
        locator.click()
        self.check()

    def check(self) -> None:
        if self.guard:
            self.guard(self.page)

    def close(self) -> None:
        self.page.context.close()
