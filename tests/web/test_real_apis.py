"""The interface with the real limits and qualify APIs, nothing monkeypatched."""

from django.urls import reverse

from openprospect.core import models


def test_emptied_limit_returns_to_its_default(logged, account):
    url = reverse("preferences_limits")
    logged.post(url, {"invites_day": "10", "actions_hour": "5"})
    account.refresh_from_db()
    assert account.limits == {"invites_day": 10, "actions_hour": 5}

    logged.post(url, {"invites_day": "", "actions_hour": "5"})
    account.refresh_from_db()
    assert account.limits == {"actions_hour": 5}


def test_requalify_button_queues_the_failed_lead(logged, make_campaign, make_lead):
    campaign = make_campaign()
    lead = make_lead(campaign=campaign, status="accepted")
    models.Job.objects.create(
        account=campaign.account, lead=lead, kind="qualify", status="failed"
    )
    response = logged.post(reverse("campaign_requalify", args=[campaign.pk]), follow=True)
    assert "Jobs créés : 1." in response.content.decode()
    assert models.Job.objects.filter(lead=lead, kind="qualify", status="pending").count() == 1
