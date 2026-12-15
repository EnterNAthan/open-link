import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from openprospect.web.urls import urlpatterns

PUBLIC = {"setup", "login", "logout"}
# Views that only change data: a GET must be refused.
POST_ONLY = [
    "account_pause",
    "account_resume",
    "account_browser",
    "scenario_draft",
    "scenario_draft_save",
    "scenario_duplicate",
    "criterion_delete",
    "campaign_start",
    "campaign_pause",
    "campaign_archive",
    "campaign_propose",
    "campaign_requalify",
    "campaign_add_proposals",
    "source_add",
    "source_move",
    "source_toggle",
    "source_delete",
    "lead_approve",
    "lead_reject",
    "lead_verdict",
    "lead_keep",
    "preferences_limits",
    "preferences_api_key",
]
# Views with a form on GET that also change data on POST.
GET_AND_POST = [
    "setup",
    "login",
    "logout",
    "scenario_new",
    "scenario_detail",
    "criterion_add",
    "criterion_edit",
    "campaign_new",
    "campaign_detail",
    "source_edit",
    "lead_batch",
    "lead_delete",
]
SAMPLE_ARGS = {"pk": 1, "cid": "c1", "direction": "up"}


def url_of(name: str) -> str:
    pattern = next(p for p in urlpatterns if p.name == name)
    kwargs = {key: SAMPLE_ARGS[key] for key in pattern.pattern.converters}
    return reverse(name, kwargs=kwargs)


@pytest.mark.parametrize("name", [p.name for p in urlpatterns if p.name not in PUBLIC])
def test_anonymous_visitor_is_redirected(client, admin_user_account, name):
    for response in (client.get(url_of(name)), client.post(url_of(name))):
        # require_POST sits under login_required: the redirect always wins.
        assert response.status_code == 302
        assert response.url.startswith(reverse("login"))


def test_htmx_fragment_of_expired_session_reloads_the_page(client, admin_user_account):
    response = client.get(reverse("banner_partial"), headers={"HX-Request": "true"})
    assert response.status_code == 204
    assert response["HX-Redirect"] == reverse("login")


@pytest.mark.parametrize("name", POST_ONLY)
def test_modifying_action_requires_post(logged, name):
    assert logged.get(url_of(name)).status_code == 405


@pytest.mark.parametrize("name", POST_ONLY + GET_AND_POST)
def test_modifying_action_requires_csrf_token(admin_user_account, account, name):
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(admin_user_account)
    assert strict.post(url_of(name)).status_code == 403


def test_every_view_is_classified():
    read_only = {
        "dashboard",
        "dashboard_partial",
        "banner_partial",
        "scenario_list",
        "campaign_list",
        "lead_list",
        "lead_export_all",
        "lead_detail",
        "lead_export",
        "preferences",
    }
    assert {p.name for p in urlpatterns} == read_only | set(POST_ONLY) | set(GET_AND_POST)


def _setup_data(**changes):
    return {
        "username": "nathan",
        "password1": "a-long-test-password-42",
        "password2": "a-long-test-password-42",
        "risk_accepted": "on",
    } | changes


def test_first_launch_creates_the_admin(client, db):
    assert client.get("/login/").url == reverse("setup")
    assert client.post(reverse("setup"), _setup_data()).url == reverse("dashboard")
    assert User.objects.get().is_superuser
    assert client.get(reverse("dashboard")).status_code == 200


def test_risk_checkbox_is_mandatory(client, db):
    response = client.post(reverse("setup"), _setup_data(risk_accepted=""))
    assert response.status_code == 200
    assert not User.objects.exists()


def test_no_second_admin(client, admin_user_account):
    response = client.post(reverse("setup"), _setup_data(username="intruder"))
    assert response.url == reverse("login")
    assert User.objects.count() == 1
