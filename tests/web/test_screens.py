import json
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from openprospect.core import models, services
from openprospect.core.contracts import BlockReason, Draft
from openprospect.llm import api as llm
from openprospect.qualify import api as qualify


def page(client, url: str) -> str:
    response = client.get(url)
    assert response.status_code == 200, url
    return response.content.decode()


def test_every_page_renders_with_seed_data(client, admin_user_account):
    from django.core.management import call_command

    call_command("seed", verbosity=0)
    client.force_login(admin_user_account)
    campaign = models.Campaign.objects.first()
    scenario = campaign.scenario
    urls = [
        reverse(name)
        for name in (
            "dashboard",
            "dashboard_partial",
            "banner_partial",
            "scenario_list",
            "scenario_new",
            "campaign_list",
            "campaign_new",
            "lead_list",
            "lead_batch",
            "preferences",
        )
    ]
    urls += [
        reverse("scenario_detail", args=[scenario.pk]),
        reverse("campaign_detail", args=[campaign.pk]),
        reverse("source_edit", args=[campaign.sources.first().pk]),
        reverse("criterion_edit", args=[scenario.pk, "c1"]),
    ]
    urls += [reverse("lead_detail", args=[lead.pk]) for lead in models.Lead.objects.all()[:12]]
    for kind in ("title", "company_size", "free", "company_lacks_title"):
        urls.append(f"{reverse('criterion_add', args=[scenario.pk])}?kind={kind}")
    for url in urls:
        page(client, url)


# --- Banner -----------------------------------------------------------------


def test_pause_and_resume(logged, account):
    logged.post(reverse("account_pause"))
    account.refresh_from_db()
    assert account.status == "paused"
    assert "Reprendre" in page(logged, reverse("dashboard"))
    logged.post(reverse("account_resume"))
    account.refresh_from_db()
    assert account.status != "paused"


def test_blocked_account_shows_reason_and_browser_button(logged, account):
    services.block_account(account, BlockReason.CAPTCHA, "page de vérification")
    content = page(logged, reverse("dashboard"))
    assert "CAPTCHA" in content and "Ouvrir le navigateur" in content and "Reprendre" in content
    logged.post(reverse("account_browser"))
    assert models.Job.objects.filter(kind="login").count() == 1


def test_monthly_limit_banner_has_no_resume_button(logged, account):
    services.pause_searches(account, timezone.now() + timedelta(days=3))
    content = page(logged, reverse("banner_partial"))
    assert "les invitations continuent" in content
    assert "Reprendre" not in content


def test_dry_run_is_shown(logged, settings):
    assert "DRY_RUN" in page(logged, reverse("dashboard"))
    settings.DRY_RUN = False
    assert "Mode réel" in page(logged, reverse("dashboard"))


# --- Settings ---------------------------------------------------------------


def test_limit_above_hard_bound_is_refused(logged, account, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "openprospect.limits.api.update_limits", lambda *args: calls.append(args)
    )
    response = logged.post(reverse("preferences_limits"), {"invites_day": "26", "warmup": ""})
    account.refresh_from_db()
    assert response.status_code == 200
    assert "errorlist" in response.content.decode()
    assert not calls and account.limits == {} and account.warmup


def test_value_refused_by_limits_is_shown_and_nothing_saved(logged, account, monkeypatch):
    def refuse(*args):
        raise ValueError("hors bornes")

    monkeypatch.setattr("openprospect.limits.api.update_limits", refuse)
    response = logged.post(reverse("preferences_limits"), {"invites_day": "10"})
    account.refresh_from_db()
    assert "hors bornes" in response.content.decode()
    assert account.warmup


def test_valid_limits_go_to_limits_api(logged, account, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "openprospect.limits.api.update_limits", lambda acc, values: calls.append(values)
    )
    logged.post(reverse("preferences_limits"), {"invites_day": "10"})
    account.refresh_from_db()
    assert calls == [{"invites_day": 10}]
    assert not account.warmup


def test_emptied_limits_drop_previous_values(logged, account, monkeypatch):
    account.limits = {"invites_day": 10}
    account.save(update_fields=["limits"])
    calls = []
    monkeypatch.setattr(
        "openprospect.limits.api.update_limits", lambda acc, values: calls.append(values)
    )
    logged.post(reverse("preferences_limits"), {"invites_day": "", "actions_hour": "5"})
    assert calls == [{"invites_day": None, "actions_hour": 5}]


def test_minimum_limit_is_one(logged, account, monkeypatch):
    calls = []
    monkeypatch.setattr(
        "openprospect.limits.api.update_limits", lambda *args: calls.append(args)
    )
    assert 'min="1"' in page(logged, reverse("preferences"))
    response = logged.post(reverse("preferences_limits"), {"invites_day": "0"})
    assert "errorlist" in response.content.decode() and not calls


def test_requalify_shows_the_number_of_jobs(logged, make_campaign, monkeypatch):
    seen = []
    monkeypatch.setattr(
        qualify, "requalify_pending", lambda c: seen.append(c.pk) or 3, raising=False
    )
    campaign = make_campaign()
    response = logged.post(reverse("campaign_requalify", args=[campaign.pk]), follow=True)
    assert seen == [campaign.pk]
    assert "Jobs créés : 3." in response.content.decode()


def test_api_key_is_never_rendered_back(logged, monkeypatch):
    stored = []
    monkeypatch.setattr(llm, "set_api_key", stored.append)
    response = logged.post(
        reverse("preferences_api_key"), {"api_key": "sk-ant-secret-value"}, follow=True
    )
    assert stored == ["sk-ant-secret-value"]
    assert "secret-value" not in response.content.decode()


# --- Scenarios --------------------------------------------------------------


def test_manual_scenario_and_criteria(logged):
    logged.post(reverse("scenario_new"), {"name": "DRH", "titles": "DRH\nHR Director"})
    scenario = models.Scenario.objects.get()
    add = reverse("criterion_add", args=[scenario.pk])
    logged.post(
        add,
        {"kind": "company_size", "label": "Taille", "required": "0", "min": "50", "max": "200"},
    )
    logged.post(
        reverse("criterion_edit", args=[scenario.pk, "c2"]),
        {"label": "Effectif", "required": "1", "min": "60", "max": "200"},
    )
    latest = scenario.versions.order_by("-number").first()
    assert latest.number == 3
    assert latest.spec["criteria"][1] == {
        "id": "c2",
        "kind": "company_size",
        "label": "Effectif",
        "required": True,
        "min": 60,
        "max": 200,
    }
    logged.post(reverse("criterion_delete", args=[scenario.pk, "c2"]))
    logged.post(add, {"kind": "location", "label": "Lyon", "required": "1", "values": "Lyon"})
    latest = scenario.versions.order_by("-number").first()
    # The deleted id is not reused.
    assert [c["id"] for c in latest.spec["criteria"]] == ["c1", "c3"]
    logged.post(reverse("scenario_duplicate", args=[scenario.pk]))
    assert models.Scenario.objects.count() == 2


def test_refused_version_leaves_no_scenario(logged, monkeypatch):
    def refuse(*args):
        raise ValueError("au moins un poste")

    monkeypatch.setattr(qualify, "create_version", refuse)
    response = logged.post(reverse("scenario_new"), {"name": "X", "titles": "CTO"})
    assert "au moins un poste" in response.content.decode()
    assert not models.Scenario.objects.exists()


def test_ai_draft_is_reviewed_before_saving(logged, monkeypatch):
    spec = {
        "summary": "s",
        "criteria": [
            {"id": "c1", "kind": "title", "label": "CTO", "values": ["CTO"], "required": True}
        ],
    }
    monkeypatch.setattr("openprospect.web.views.scenarios.has_api_key", lambda: True)
    monkeypatch.setattr(qualify, "draft_spec", lambda text: Draft(spec, ["Quel pays ?"]))
    assert "Décrivez la personne" in page(logged, reverse("scenario_new"))
    response = logged.post(reverse("scenario_draft"), {"description": "des CTO"})
    assert "Quel pays ?" in response.content.decode()
    assert not models.Scenario.objects.exists()
    logged.post(
        reverse("scenario_draft_save"),
        {"name": "CTO", "description": "des CTO", "spec": json.dumps(spec)},
    )
    assert models.Scenario.objects.get().versions.get().spec == spec


@pytest.mark.parametrize("error", [RuntimeError("network")])
def test_ai_failure_is_shown(logged, monkeypatch, error):
    def fail(text):
        raise error

    monkeypatch.setattr(qualify, "draft_spec", fail)
    response = logged.post(reverse("scenario_draft"), {"description": "des CTO"}, follow=True)
    assert response.status_code == 200
    assert "notice error" in response.content.decode()


# --- Campaigns and searches -------------------------------------------------


def _campaign_data(scenario, **changes):
    return {
        "name": "Camp",
        "scenario": scenario.pk,
        "flow": "invite_first",
        "validation_mode": "rules",
        "invite_mode": "manual",
    } | changes


def test_auto_mode_needs_confirmation(logged, make_campaign):
    scenario = make_campaign().scenario
    url = reverse("campaign_new")
    logged.post(url, _campaign_data(scenario, invite_mode="auto"))
    assert models.Campaign.objects.count() == 1
    logged.post(url, _campaign_data(scenario, invite_mode="auto", confirm_auto="on"))
    assert models.Campaign.objects.get(name="Camp").invite_mode == "auto"


def test_warnings(logged, make_campaign):
    spec = {
        "criteria": [
            {"id": "c1", "kind": "title", "label": "a", "values": ["a"], "required": True},
            {"id": "c2", "kind": "company_has_title", "label": "b", "values": ["b"]},
            {"id": "c3", "kind": "free", "label": "c", "values": ["c ?"]},
        ]
    }
    campaign = make_campaign(spec=spec)
    content = page(logged, reverse("campaign_detail", args=[campaign.pk]))
    assert "après l&#x27;acceptation" in content and "question libre" in content


def test_searches_proposals_order_pause_delete(logged, make_campaign):
    campaign = make_campaign()
    response = logged.post(reverse("campaign_propose", args=[campaign.pk]))
    assert "&quot;Developer&quot;" in response.content.decode()
    logged.post(
        reverse("campaign_add_proposals", args=[campaign.pk]),
        {"origin": "default", "pick": ["0"], "label_0": "Developer", "query_0": '"Developer"'},
    )
    add = reverse("source_add", args=[campaign.pk])
    logged.post(add, {"query": "CTO", "max_profiles": "50"})
    first, second = campaign.sources.order_by("position")
    logged.post(reverse("source_move", args=[second.pk, "up"]))
    assert [s.pk for s in campaign.sources.order_by("position")] == [second.pk, first.pk]
    logged.post(reverse("source_toggle", args=[first.pk]))
    first.refresh_from_db()
    assert first.status == "paused"
    first.next_page = 4
    first.save(update_fields=["next_page"])
    logged.post(
        reverse("source_edit", args=[first.pk]), {"query": "Lead", "max_profiles": "10"}
    )
    first.refresh_from_db()
    assert (first.next_page, first.status) == (1, "pending")
    logged.post(reverse("source_delete", args=[first.pk]))
    assert campaign.sources.count() == 1
    logged.post(reverse("campaign_start", args=[campaign.pk]))
    assert models.Job.objects.filter(kind="search_page").count() == 1


def test_deleting_a_source_cancels_its_waiting_jobs_only(logged, make_campaign):
    campaign = make_campaign()
    sources = [
        models.Source.objects.create(campaign=campaign, label=label, search_url="https://x")
        for label in ("A", "B")
    ]
    jobs = [
        services.enqueue(campaign.account, "search_page", payload={"source_id": source.pk})
        for source in sources
    ]
    done = models.Job.objects.create(
        account=campaign.account,
        kind="search_page",
        payload={"source_id": sources[0].pk},
        status="done",
    )
    logged.post(reverse("source_delete", args=[sources[0].pk]))

    for job in (*jobs, done):
        job.refresh_from_db()
    assert [jobs[0].status, jobs[1].status, done.status] == ["cancelled", "pending", "done"]


@pytest.mark.parametrize("error", [ValueError("pas une recherche")])
def test_unvalidated_url_is_never_stored(logged, make_campaign, monkeypatch, error):
    def refuse(url):
        raise error

    monkeypatch.setattr("openprospect.search.api.validate_search_url", refuse)
    campaign = make_campaign()
    response = logged.post(
        reverse("source_add", args=[campaign.pk]),
        {"url": "https://evil.example/", "max_profiles": "10"},
    )
    assert response.status_code == 200
    assert not campaign.sources.exists()


def test_flow_is_frozen_once_there_are_leads(logged, make_campaign, make_lead):
    campaign = make_campaign()
    make_lead(campaign=campaign)
    data = _campaign_data(campaign.scenario, flow="qualify_first")
    logged.post(reverse("campaign_detail", args=[campaign.pk]), data)
    campaign.refresh_from_db()
    assert campaign.flow == "invite_first"
