"""Read check on the invitation flow: profile, window above the profile, connections."""

import pytest

from openprospect.core.contracts import BlockedError, BlockReason, SkipLead
from openprospect.core.models import ActionLog, Invitation, Job, Setting
from openprospect.invites.handlers import check_acceptances, send_invite
from openprospect.linkedin import selectors as sel
from tests.fake_browser import TESTDATA
from tests.invites.pages import HIDE_CAPTURED, clicks, profile_page, with_spy


def misses(account) -> dict[str, str]:
    prefix = f"read_misses:{account.pk}:"
    return {
        s.key.removeprefix(prefix): s.value for s in Setting.objects.filter(key__startswith=prefix)
    }


def replaced(path: str) -> str:
    """A page whose address bar says `path` once loaded."""
    return f"<html><body>x<script>history.replaceState(null, '', '{path}')</script></body></html>"


def invites_recorded() -> int:
    return ActionLog.objects.filter(action="invite").count()


# --- the profile read before the click ---


def test_third_profile_without_experience_stops_before_any_click(
    invite, show, parsed, real_send, fake_browser
):
    lead, job = invite(read=False)  # no profile yet: it is read on the page
    key = f"read_misses:{lead.campaign.account.pk}:profile_experience"
    Setting.objects.create(key=key, value="2")
    show(html=with_spy(profile_page("en", "direct")))

    with pytest.raises(BlockedError, match="Expériences illisibles sur 3 profils") as error:
        send_invite(job, fake_browser)

    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert clicks(fake_browser.page) == []
    assert invites_recorded() == 0
    lead.refresh_from_db()
    assert lead.profile == {}  # not saved
    assert Job.objects.get(pk=job.pk).status == "pending"
    assert lead.invitation.status == Invitation.Status.QUEUED


def test_a_profile_already_read_is_not_read_again(invite, show, parsed, fake_browser):
    lead, job = invite(read=True)
    show("en", "direct")
    send_invite(job, fake_browser)
    assert parsed.calls == 0
    assert misses(lead.campaign.account) == {}


# --- the address ---


def test_an_unexpected_address_blocks_before_reading_anything(invite, show, fake_browser):
    lead, job = invite()
    show(html=replaced("/legal/?id=1"))
    with pytest.raises(BlockedError, match="/legal/") as error:
        send_invite(job, fake_browser)
    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "id=1" not in error.value.detail


def test_a_missing_profile_address_skips_the_lead(invite, show, fake_browser):
    lead, job = invite()
    show(html=replaced("/404/"))
    with pytest.raises(SkipLead, match="introuvable"):
        send_invite(job, fake_browser)


def test_a_missing_profile_text_skips_the_lead(invite, show, fake_browser):
    lead, job = invite()
    show(html="<html><body><h1>This page doesn't exist</h1></body></html>")
    with pytest.raises(SkipLead, match="introuvable"):
        send_invite(job, fake_browser)


# --- a window above the profile ---


def open_dialog_page() -> str:
    """The capture of the invitation window: the dialog is already open when the page loads."""
    html = (TESTDATA / "invite_modal.html").read_text(encoding="utf-8")
    return with_spy(html.replace("</body>", HIDE_CAPTURED + "</body>"))


@pytest.mark.usefixtures("both_markups")
def test_a_window_already_open_prevents_the_click_and_the_invite_record(
    invite, fake_browser, real_send
):
    lead, job = invite(public_id="personne-1", full_name="Personne 9")
    fake_browser.pages["https://www.linkedin.com/in/personne-1/"] = open_dialog_page()

    with pytest.raises(BlockedError, match="fenêtre inattendue") as error:
        send_invite(job, fake_browser)

    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert clicks(fake_browser.page) == []
    assert invites_recorded() == 0
    assert lead.invitation.status == Invitation.Status.QUEUED
    assert Job.objects.get(pk=job.pk).status == "pending"


@pytest.mark.usefixtures("both_markups")
def test_a_window_also_stops_a_dry_run(invite, fake_browser):
    lead, job = invite(public_id="personne-1", full_name="Personne 9")
    fake_browser.pages["https://www.linkedin.com/in/personne-1/"] = open_dialog_page()
    with pytest.raises(BlockedError):
        send_invite(job, fake_browser)
    assert lead.invitation.status == Invitation.Status.QUEUED  # nothing simulated either


def test_the_more_menu_is_not_a_window(invite, show, real_send, fake_browser):
    lead, job = invite()
    show("en", "menu")
    send_invite(job, fake_browser)
    assert invites_recorded() == 1


# --- the list of connections ---


@pytest.fixture
def acceptances(fake_browser, make_account):
    account = make_account()

    def run(html: str | None = None):
        fake_browser.pages[sel.CONNECTIONS_URL] = html or "connections"
        job = Job.objects.create(account=account, kind="check_acceptances")
        return check_acceptances(job, fake_browser)

    run.account = account
    return run


EMPTY_LIST = "<html><body><main><p>Nothing here</p></main></body></html>"


def test_a_list_without_any_profile_link_is_an_error_not_nobody_accepted(acceptances):
    with pytest.raises(RuntimeError, match="illisible"):
        acceptances(EMPTY_LIST)
    assert misses(acceptances.account) == {"connections": "1"}


def test_three_empty_lists_in_a_row_block(acceptances):
    for _ in range(2):
        with pytest.raises(RuntimeError):
            acceptances(EMPTY_LIST)
    with pytest.raises(BlockedError) as error:
        acceptances(EMPTY_LIST)
    assert error.value.reason == BlockReason.PAGE_CHANGED
    assert "`connections`" in error.value.detail


@pytest.mark.usefixtures("both_markups")
def test_the_real_list_raises_no_false_alarm(acceptances):
    acceptances()
    assert set(misses(acceptances.account).values()) <= {"0"}


def test_an_unexpected_address_for_the_list_blocks_at_once(acceptances):
    with pytest.raises(BlockedError, match="/feed/"):
        acceptances(replaced("/feed/"))
    assert misses(acceptances.account) == {}

