import os

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command

from config.env import env_bool, load_env_file
from openprospect.core import models
from openprospect.core.contracts import ProfileData, ScenarioSpec
from openprospect.core.registry import REGISTRY, get_handler


@pytest.mark.parametrize("kind", REGISTRY)
def test_every_registry_entry_points_to_a_function(kind):
    assert callable(get_handler(kind))


def test_schemas_round_trip():
    spec = {
        "summary": "s",
        "criteria": [
            {"id": "c1", "kind": "title", "label": "T", "values": ["A"], "required": True},
            {
                "id": "c2",
                "kind": "company_size",
                "label": "S",
                "min": 50,
                "max": 200,
                "required": False,
            },
        ],
    }
    assert ScenarioSpec.from_dict(spec).to_dict() == spec
    profile = ProfileData(full_name="A").to_dict()
    assert ProfileData.from_dict(profile).to_dict() == profile


def test_env_file_does_not_override_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("KEPT", "environment")
    monkeypatch.setenv("ADDED", "")
    monkeypatch.delenv("ADDED")
    env_file = tmp_path / "settings.env"
    env_file.write_text('# comment\nKEPT=file\nADDED="quoted value"\n', encoding="utf-8")

    load_env_file(env_file)

    assert os.environ["KEPT"] == "environment"
    assert os.environ["ADDED"] == "quoted value"


def test_unreadable_dry_run_value_is_an_error(monkeypatch):
    monkeypatch.setenv("DRY_RUN", "ture")

    with pytest.raises(ImproperlyConfigured):
        env_bool("DRY_RUN", False)


@pytest.mark.django_db
def test_seed_covers_every_status_and_creates_no_job():
    call_command("seed")

    assert models.Lead.objects.count() == 50
    assert set(models.Lead.objects.values_list("status", flat=True)) == set(models.Lead.Status)
    assert set(models.Lead.objects.values_list("verdict", flat=True)) == set(models.Lead.Verdict)
    assert set(models.Campaign.objects.values_list("flow", flat=True)) == set(models.Campaign.Flow)
    invite_first = models.Lead.objects.filter(campaign__flow="invite_first")
    assert not invite_first.filter(status__in=("extracted", "evaluated")).exists()
    assert models.Campaign.objects.count() == 2
    assert all(c.sources.count() > 1 for c in models.Campaign.objects.all())
    assert not models.Job.objects.exists()
    with pytest.raises(CommandError):
        call_command("seed")


@pytest.mark.django_db
def test_scenario_version_is_immutable(make_campaign):
    version = make_campaign().scenario.versions.get()

    with pytest.raises(ValueError):
        version.save()


@pytest.mark.django_db
def test_admin_pages_display_seeded_data(admin_client):
    call_command("seed")

    for model in ("account", "campaign", "lead", "invitation", "job", "activitylog"):
        assert admin_client.get(f"/admin/core/{model}/").status_code == 200
    lead = models.Lead.objects.first()
    assert admin_client.get(f"/admin/core/lead/{lead.pk}/change/").status_code == 200


def test_fake_browser_is_offline(fake_browser):
    url = "https://www.linkedin.com/in/test/"
    fake_browser.pages[url] = '<h1>Test</h1><img src="https://media.licdn.com/x.jpg">'

    fake_browser.open(url)

    assert fake_browser.page.url == url
    assert fake_browser.page.get_by_role("heading").inner_text() == "Test"
    with pytest.raises(AssertionError):
        fake_browser.open("https://www.linkedin.com/feed/")
    with pytest.raises(Exception, match="ERR_FAILED"):
        fake_browser.page.goto("https://example.com/")


@pytest.mark.django_db
def test_default_campaign_spec_has_a_usable_title_criterion(make_campaign):
    spec = ScenarioSpec.from_dict(make_campaign().scenario.versions.get().spec)

    titles = [c for c in spec.criteria if c.kind == "title"]
    assert titles and all(c.id and c.label and c.values and c.required for c in titles)
