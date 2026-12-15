import csv
import io

import pytest
from django.urls import reverse

from openprospect.core import models
from openprospect.web.exports import safe_cell

HOSTILE = '<script>alert("x")</script>'


def test_lead_name_with_html_is_shown_as_text(logged, make_lead):
    lead = make_lead(full_name=HOSTILE, headline=HOSTILE)
    for url in (
        reverse("lead_list"),
        reverse("lead_batch"),
        reverse("lead_detail", args=[lead.pk]),
        reverse("lead_delete", args=[lead.pk]),
    ):
        content = logged.get(url).content.decode()
        assert HOSTILE not in content
        assert "&lt;script&gt;" in content


@pytest.mark.parametrize("value", ["=1+1", "+33", "-2", "@cmd", "  =1", "\t=1", "\r=1"])
def test_formula_cells_are_neutralised(value):
    assert safe_cell(value) == f"'{value}"


def test_csv_export(logged, make_lead):
    lead = make_lead(full_name="=HYPERLINK(1)", headline="+cmd", company_name="@corp")
    for url in (reverse("lead_export_all"), reverse("lead_export", args=[lead.pk])):
        response = logged.get(url)
        assert response["Content-Disposition"].startswith("attachment")
        rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        assert rows[1][:3] == ["'=HYPERLINK(1)", "'+cmd", "'@corp"]


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "https://evil.example/in/x",
        "http://www.linkedin.com/in/x",
        "https://www.linkedin.com.evil.example/in/x",
    ],
)
def test_only_linkedin_links_are_rendered(logged, make_lead, url):
    lead = make_lead(profile_url=url, company_url=url)
    for page in (reverse("lead_detail", args=[lead.pk]), reverse("lead_batch")):
        assert f'href="{url}"' not in logged.get(page).content.decode()


def test_linkedin_link_is_rendered(logged, make_lead):
    lead = make_lead()
    content = logged.get(reverse("lead_detail", args=[lead.pk])).content.decode()
    assert f'href="{lead.profile_url}"' in content


def test_batch_approves_only_leads_awaiting_validation(logged, make_campaign, make_lead):
    campaign = make_campaign()
    waiting = make_lead(campaign=campaign)
    skipped = make_lead(campaign=campaign, status=models.Lead.Status.SKIPPED)
    response = logged.post(
        reverse("lead_batch"), {"action": "approve", "lead": [waiting.pk, skipped.pk]}
    )
    assert response.status_code == 302
    waiting.refresh_from_db()
    skipped.refresh_from_db()
    assert waiting.status == models.Lead.Status.INVITE_QUEUED
    assert waiting.verdict == models.Lead.Verdict.NONE
    assert skipped.status == models.Lead.Status.SKIPPED


def test_batch_reject(logged, make_lead):
    lead = make_lead()
    logged.post(reverse("lead_batch"), {"action": "reject", "lead": [lead.pk]})
    lead.refresh_from_db()
    assert lead.status == models.Lead.Status.SKIPPED


def test_batch_does_not_redirect_outside(logged, make_lead):
    lead = make_lead()
    response = logged.post(
        reverse("lead_batch"),
        {"action": "reject", "lead": [lead.pk], "next": "https://evil.example/"},
    )
    assert response.url == reverse("lead_batch")


def test_filters(logged, make_campaign, make_lead):
    campaign = make_campaign()
    version = campaign.scenario.versions.get()
    good = make_lead(campaign=campaign, full_name="Alpha", verdict="qualified")
    make_lead(campaign=campaign, full_name="Bravo")
    models.Qualification.objects.create(
        lead=good, scenario_version=version, mode="rules", score=90, verdict="qualified"
    )
    for query in ("verdict=qualified", "min_score=80", f"campaign={campaign.pk}&min_score=80"):
        content = logged.get(f"{reverse('lead_list')}?{query}").content.decode()
        assert "Alpha" in content and "Bravo" not in content
    assert logged.get(f"{reverse('lead_list')}?min_score=abc&page=zz").status_code == 200


def test_detail_actions(logged, make_lead):
    lead = make_lead()
    logged.post(reverse("lead_keep", args=[lead.pk]))
    logged.post(reverse("lead_verdict", args=[lead.pk]), {"verdict": "unsure", "reason": "doute"})
    logged.post(reverse("lead_approve", args=[lead.pk]))
    lead.refresh_from_db()
    assert lead.keep and lead.verdict == "unsure" and lead.status == "invite_queued"
    logged.post(reverse("lead_reject", args=[lead.pk]))
    lead.refresh_from_db()
    assert lead.status == "skipped"


def test_delete_needs_confirmation(logged, make_lead):
    lead = make_lead()
    logged.get(reverse("lead_delete", args=[lead.pk]))
    assert models.Lead.objects.filter(pk=lead.pk).exists()
    logged.post(reverse("lead_delete", args=[lead.pk]))
    assert not models.Lead.objects.filter(pk=lead.pk).exists()
    assert models.Exclusion.objects.count() == 1
