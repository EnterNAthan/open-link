"""send_invite on the anonymized LinkedIn captures (English interface)."""

import pytest

from openprospect.core.contracts import SkipLead
from openprospect.core.models import Invitation, Lead
from openprospect.invites.handlers import send_invite
from openprospect.invites.page import HeaderNotFound
from tests.fake_browser import TESTDATA
from tests.invites.pages import HIDE_CAPTURED, clicks, with_spy
from tests.invites.test_send import invites_logged, state

pytestmark = pytest.mark.usefixtures("both_markups")


@pytest.fixture
def capture(invite, fake_browser):
    """capture(name, person, spy=False) -> (lead, job, browser): a lead on that capture."""
    def load(name, person, spy=False):
        public_id = "personne-1"  # every profile link of a capture is anonymized to this id
        lead, job = invite(public_id=public_id, full_name=person)
        url = f"https://www.linkedin.com/in/{public_id}/"
        html = (TESTDATA / f"{name}.html").read_text(encoding="utf-8")
        html = html.replace("</body>", HIDE_CAPTURED + "</body>")
        fake_browser.pages[url] = with_spy(html) if spy else html
        return lead, job, fake_browser

    return load


def test_capture_bouton_direct(capture):
    lead, job, browser = capture("profile_connect", "Personne 1")
    send_invite(job, browser)  # DRY_RUN
    assert state(lead)[1] == Invitation.Status.DRY_RUN


def test_capture_bouton_dans_le_menu_plus(capture):
    lead, job, browser = capture("profile_more", "Personne 4")
    send_invite(job, browser)
    assert state(lead)[1] == Invitation.Status.DRY_RUN


def test_capture_deja_invite(capture, real_send):
    lead, job, browser = capture("profile_pending", "Personne 6", spy=True)
    send_invite(job, browser)
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.SENT)
    assert clicks(browser.page) == []
    assert invites_logged() == 0


def test_capture_deja_en_relation(capture, real_send):
    lead, job, browser = capture("profile_connected", "Personne 7", spy=True)
    with pytest.raises(SkipLead, match="Déjà en relation"):
        send_invite(job, browser)
    # Only the header's "More" menu was opened, to look for "Connect" in it.
    assert clicks(browser.page) == ["header:More"]


def test_capture_suggestions_seul_l_en_tete_est_clique(capture, real_send):
    # The page holds three "Connect" links for the person and many suggestion buttons.
    lead, job, browser = capture("profile_connect", "Personne 1", spy=True)
    send_invite(job, browser)
    assert clicks(browser.page) == ["header:Invite Personne 1 to connect"]
    # The capture never shows "Pending" afterwards: the click is not confirmed, not repeated.
    assert state(lead) == (Lead.Status.INVITED, Invitation.Status.UNCONFIRMED)


def test_capture_menu_plus_seul_l_element_du_menu_est_clique(capture, real_send):
    lead, job, browser = capture("profile_more", "Personne 4", spy=True)
    send_invite(job, browser)
    assert clicks(browser.page) == ["header:More", "other:Invite Personne 4 to connect"]


URL = "https://www.linkedin.com/in/personne-1/"


def test_new_markup_only_the_header_is_clicked(capture, real_send):
    lead, job, browser = capture("profile_direct", "Personne 38", spy=True)
    send_invite(job, browser)
    assert clicks(browser.page) == ["header:Invite Personne 38 to connect"]


def refuses_to_click(browser, job) -> None:
    with pytest.raises(HeaderNotFound):
        send_invite(job, browser)
    assert browser.page.get_by_role("button", name="to connect").count() > 0  # suggestions
    assert clicks(browser.page) == []
    assert invites_logged() == 0


CAPTURES = [("profile_direct", "Personne 38"), ("profile_connect", "Personne 1")]


@pytest.mark.parametrize(("name", "person"), CAPTURES)
def test_without_a_header_the_suggestions_are_never_clicked(capture, real_send, name, person):
    lead, job, browser = capture(name, person, spy=True)
    # Without its contact link, the first card is no longer recognised as the header.
    browser.pages[URL] = browser.pages[URL].replace(">Contact info<", ">Something else<")
    refuses_to_click(browser, job)
    assert state(lead)[1] == Invitation.Status.QUEUED


@pytest.mark.parametrize(("name", "person"), CAPTURES)
@pytest.mark.parametrize(
    "change",
    [
        # Two cards look like the header.
        "card.parentElement.append(card.cloneNode(true))",
        # One big card holds the header and other people.
        "card.append(document.createElement('h2')); card.lastChild.textContent = 'Someone else'",
        # Two visible "Connect" in the header.
        "card.append([...card.querySelectorAll('a')]"
        ".find((a) => a.ariaLabel?.startsWith('Invite ')).cloneNode(true))",
    ],
    ids=["two headers", "two people", "two buttons"],
)
def test_an_ambiguous_header_is_never_clicked(capture, real_send, name, person, change):
    lead, job, browser = capture(name, person, spy=True)
    script = (
        "<script>{ const link = [...document.querySelectorAll('main a')]"
        ".find((a) => a.textContent.trim() === 'Contact info');"
        f" const card = link.closest('section'); {change}; }}</script>"
    )
    browser.pages[URL] = browser.pages[URL].replace("</body>", script + "</body>")
    refuses_to_click(browser, job)


def test_two_connect_in_the_open_menus_are_never_clicked(capture, real_send):
    lead, job, browser = capture("profile_more", "Personne 4", spy=True)
    script = (
        "<script>{ const item = [...document.querySelectorAll('[role=menuitem]')]"
        ".find((e) => e.ariaLabel?.startsWith('Invite ')); item.after(item.cloneNode(true)); }"
        "</script>"
    )
    browser.pages[URL] = browser.pages[URL].replace("</body>", script + "</body>")
    with pytest.raises(HeaderNotFound):
        send_invite(job, browser)
    assert clicks(browser.page) == ["header:More"]
    assert invites_logged() == 0


# The capture was taken with the dialog already open. On LinkedIn it only opens after the click
# on "Connect": a dialog open before the click makes send_invite stop (test_read_check.py).
OPENS_AFTER_CLICK = """
<style id="closed-dialog">dialog[data-testid="dialog"] { display: none !important; }</style>
<script>
document.addEventListener('click', (e) => {
  if (e.target.closest('main section a[aria-label^="Invite "]'))
    document.getElementById('closed-dialog').remove();
}, true);
</script>
"""


def test_capture_fenetre_envoyer_sans_note(capture, real_send):
    lead, job, browser = capture("invite_modal", "Personne 9", spy=True)
    browser.pages[URL] = browser.pages[URL].replace("</body>", OPENS_AFTER_CLICK + "</body>")
    send_invite(job, browser)
    assert clicks(browser.page) == [
        "header:Invite Personne 9 to connect",
        "other:Send without a note",
    ]
