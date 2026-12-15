import random

from openprospect.linkedin.human import MAX_STEPS, READ_MAX, READ_MIN, Human


class FakeMouse:
    def __init__(self, page):
        self.page, self.wheels, self.moves = page, [], []

    def move(self, x, y):
        self.moves.append((x, y))

    def wheel(self, dx, dy):
        self.wheels.append(dy)
        self.page.top = min(self.page.top + dy, max(self.page.height - self.page.viewport, 0))


class FakePage:
    """Scrolls like a document: the wheel moves top, measure reports it."""

    def __init__(self, height, viewport=800):
        self.height, self.viewport, self.top = height, viewport, 0
        self.mouse = FakeMouse(self)

    def evaluate(self, expression):
        return {"height": self.height, "view": self.viewport, "top": self.top, "point": None}


def human(seed=1):
    waits = []
    return Human(random.Random(seed), waits.append), waits


def test_reading_time_stays_between_8_and_25_seconds():
    for height in (0, 900, 3000, 6000, 40000):
        for seed in range(30):
            actor, waits = human(seed)
            actor.read(FakePage(height))
            assert READ_MIN - 1e-6 <= sum(waits) <= READ_MAX + 1e-6


def test_longer_page_takes_longer_to_read():
    short_actor, short = human()
    long_actor, long = human()
    short_actor.read(FakePage(900))
    long_actor.read(FakePage(9000))
    assert sum(long) > sum(short)


def test_scrolls_down_by_irregular_steps():
    actor, waits = human()
    page = FakePage(9000)
    actor.read(page)
    assert len(page.mouse.wheels) > 3
    assert len(set(page.mouse.wheels)) > 1
    assert len(set(waits)) > 1


def test_short_page_is_read_without_scrolling():
    actor, waits = human()
    page = FakePage(700)
    actor.read(page)
    assert page.mouse.wheels == []
    assert sum(waits) >= READ_MIN


def test_document_scroll_does_not_move_the_mouse():
    actor, _ = human()
    page = FakePage(9000)
    actor.read(page)
    assert page.mouse.moves == []


def test_stuck_page_stops_at_max_steps():
    actor, waits = human()
    page = FakePage(9000)
    page.mouse.wheel = lambda dx, dy: page.mouse.wheels.append(dy)  # nothing ever scrolls
    actor.read(page)
    assert len(page.mouse.wheels) == MAX_STEPS
    assert READ_MIN - 1e-6 <= sum(waits) <= READ_MAX + 1e-6


def test_pause_is_random_and_bounded():
    actor, waits = human()
    for _ in range(20):
        actor.pause(0.5, 1.5)
    assert all(0.5 <= wait <= 1.5 for wait in waits)
    assert len(set(waits)) > 1


# --- Real page: the scrolling area is not always the document ---

URL = "https://www.linkedin.com/in/personne-1/"

FIXED_BODY = """<html><body style="margin:0;height:100vh;overflow:hidden">
<aside id="side" style="position:fixed;top:0;left:0;width:80px;height:300px;overflow:auto">
<div style="height:900px">menu</div></aside>
<main id="workspace" style="margin-left:100px;height:100vh;overflow:auto">
<div style="height:6000px">content</div></main></body></html>"""

DOCUMENT_SCROLLS = (
    '<html><body style="margin:0"><div style="height:6000px">content</div></body></html>'
)

GROWING = """<html><body style="margin:0;height:100vh;overflow:hidden">
<main id="workspace" style="height:100vh;overflow:auto">
<div id="list" style="height:3000px">x</div></main>
<script>
const list = document.getElementById('list');
document.getElementById('workspace').addEventListener('scroll', () => {
    list.style.height = (list.offsetHeight + 2500) + 'px';
});
</script></body></html>"""

NOT_SCROLLABLE = (
    '<html><body style="margin:0;height:100vh;overflow:hidden"><p>short</p></body></html>'
)


def real_human(page, seed=1):
    """Human on a real page. A short real wait lets the wheel scroll before the next measure."""
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        page.wait_for_timeout(30)

    return Human(random.Random(seed), sleep), waits


def read_real(fake_browser, html, seed=1):
    fake_browser.pages[URL] = html
    fake_browser.open(URL)
    actor, waits = real_human(fake_browser.page, seed)
    actor.read(fake_browser.page)
    return waits


def test_scrolls_the_inner_container_when_the_body_is_fixed(fake_browser):
    moves = []
    real_move = fake_browser.page.mouse.move
    fake_browser.page.mouse.move = lambda x, y: (moves.append((x, y)), real_move(x, y))[1]
    waits = read_real(fake_browser, FIXED_BODY)
    page = fake_browser.page
    # The mouse goes over <main> (it starts at x=100), not over the small fixed side menu.
    assert moves and all(x > 100 for x, _ in moves)
    assert page.evaluate("document.getElementById('workspace').scrollTop") > 0
    assert page.evaluate("document.getElementById('side').scrollTop") == 0
    assert READ_MIN - 1e-6 <= sum(waits) <= READ_MAX + 1e-6


def test_still_scrolls_the_document_when_it_is_the_one_scrolling(fake_browser):
    read_real(fake_browser, DOCUMENT_SCROLLS)
    assert fake_browser.page.evaluate("window.scrollY") > 0


def test_page_that_grows_while_reading_stays_bounded(fake_browser):
    fake_browser.pages[URL] = GROWING
    fake_browser.open(URL)
    page, wheels = fake_browser.page, []
    real_wheel = page.mouse.wheel
    page.mouse.wheel = lambda dx, dy: (wheels.append(dy), real_wheel(dx, dy))[1]
    actor, waits = real_human(page)
    actor.read(page)
    assert 3 < len(wheels) <= MAX_STEPS
    assert READ_MIN - 1e-6 <= sum(waits) <= READ_MAX + 1e-6
    # The page grew: the container went further than the initial height alone allowed.
    assert page.evaluate("document.getElementById('workspace').scrollTop") > 3000


def test_nothing_scrolls_on_a_fixed_page_without_container(fake_browser):
    fake_browser.pages[URL] = NOT_SCROLLABLE
    fake_browser.open(URL)
    page, wheels = fake_browser.page, []
    page.mouse.wheel = lambda dx, dy: wheels.append(dy)
    actor, waits = real_human(page)
    actor.read(page)
    assert wheels == []
    assert READ_MIN - 1e-6 <= sum(waits) <= READ_MAX + 1e-6
