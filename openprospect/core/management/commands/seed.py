"""Fictitious data to build and try the interface."""

from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from openprospect.core import models
from openprospect.core.contracts import ProfileData, ScenarioSpec
from openprospect.qualify.api import create_version, default_searches
from openprospect.search.api import build_search_url


def _criterion(cid: str, kind: str, label: str, values: list[str], required: bool = True) -> dict:
    return {"id": cid, "kind": kind, "label": label, "values": values, "required": required}


SCENARIOS = [
    {
        "name": "Lead devs sans DevOps",
        "flow": "invite_first",
        "description": "Des lead devs en France dont l'entreprise n'a pas de DevOps.",
        "criteria": [
            _criterion("c1", "title", "Lead développeur", ["Lead Developer", "Tech Lead"]),
            _criterion("c2", "location", "En France", ["France"]),
            _criterion("c3", "profile_excludes", "Pas de freelance", ["freelance"]),
            _criterion("c4", "company_lacks_title", "Pas de DevOps", ["DevOps", "SRE"]),
        ],
    },
    {
        "name": "Fondateurs d'agences web à Lyon",
        "flow": "qualify_first",
        "description": "Les personnes qui ont fondé une agence web à Lyon.",
        "criteria": [
            _criterion("c1", "title", "Fondateur", ["Fondateur", "Fondatrice", "Founder"]),
            _criterion("c2", "location", "À Lyon", ["Lyon"]),
            _criterion("c3", "profile_contains", "Agence web", ["agence web"], required=False),
        ],
    },
]

LEAD_COUNT = 50
INVITATION_STATUS = {
    "invite_queued": "queued",
    "invited": "sent",
    "accepted": "accepted",
    "invite_failed": "failed",
}
# (status, verdict) pairs each flow can produce. invite_first has no verdict before acceptance.
CASES = {
    "invite_first": [
        ("collected", "none"),
        ("invite_queued", "none"),
        ("invited", "none"),
        ("accepted", "qualified"),
        ("accepted", "unsure"),
        ("accepted", "rejected"),
        ("accepted", "none"),
        ("invite_failed", "none"),
        ("skipped", "none"),
    ],
    "qualify_first": [
        ("collected", "none"),
        ("extracted", "none"),
        ("evaluated", "qualified"),
        ("evaluated", "unsure"),
        ("evaluated", "rejected"),
        ("invite_queued", "qualified"),
        ("invited", "qualified"),
        ("accepted", "qualified"),
        ("invite_failed", "qualified"),
        ("skipped", "rejected"),
        ("skipped", "none"),
    ],
}


class Command(BaseCommand):
    help = "Remplit une base vide avec des données fictives."

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        if models.Account.objects.exists():
            raise CommandError("La base contient déjà des données : seed refusé.")
        account = models.Account.objects.create(label="Compte de démonstration")
        campaigns = [self._campaign(account, data) for data in SCENARIOS]
        for index in range(LEAD_COUNT):
            campaign, version = campaigns[index % len(campaigns)]
            cases = CASES[campaign.flow]
            status, verdict = cases[index // len(campaigns) % len(cases)]
            self._lead(account, campaign, version, index, status, verdict)
        for campaign, _ in campaigns:
            for source in campaign.sources.all():
                source.collected_count = source.leads.count()
                source.save(update_fields=["collected_count"])
        models.ActivityLog.objects.create(account=account, message="Données fictives créées.")
        self.stdout.write(self.style.SUCCESS(f"{LEAD_COUNT} leads fictifs créés."))

    def _campaign(self, account, data):
        scenario = models.Scenario.objects.create(
            name=data["name"], description=data["description"]
        )
        spec = {"summary": data["description"], "criteria": data["criteria"]}
        version = create_version(scenario, spec, threshold=70)
        # Paused: a worker must never browse to fictitious profiles.
        campaign = models.Campaign.objects.create(
            name=data["name"],
            account=account,
            scenario=scenario,
            flow=data["flow"],
            status=models.Campaign.Status.PAUSED,
        )
        for position, search in enumerate(default_searches(ScenarioSpec.from_dict(spec))):
            models.Source.objects.create(
                campaign=campaign,
                label=search.label,
                query=search.query,
                search_url=build_search_url(search.query),
                origin=models.Source.Origin.DEFAULT,
                position=position,
            )
        return campaign, version

    def _lead(
        self, account, campaign, version, index: int, status: str, verdict: str
    ) -> None:
        sources = list(campaign.sources.all())
        public_id = f"demo-personne-{index + 1}"
        name = f"Personne Démo {index + 1}"
        profile = ProfileData(full_name=name, headline="Poste fictif", connection="none")
        # In invite_first the profile is only read during the invitation visit.
        unread = status == "collected" or (
            status == "invite_queued" and campaign.flow == "invite_first"
        )
        lead = models.Lead.objects.create(
            campaign=campaign,
            source=sources[index % len(sources)],
            profile_url=f"https://www.linkedin.com/in/{public_id}/",
            public_id=public_id,
            full_name=name,
            headline=profile.headline,
            location="Lyon, France",
            company_name=f"Entreprise Démo {index % 7 + 1}",
            profile={} if unread else profile.to_dict(),
            status=status,
            verdict=verdict,
            collected_at=timezone.now() - timedelta(days=index),
        )
        if verdict != "none":
            models.Qualification.objects.create(
                lead=lead,
                scenario_version=version,
                mode="rules",
                score={"qualified": 90, "unsure": 60, "rejected": 20}[verdict],
                verdict=verdict,
                reason="Verdict fictif.",
            )
        if status in INVITATION_STATUS:
            sent = status in ("invited", "accepted")
            models.Invitation.objects.create(
                lead=lead,
                account=account,
                status=INVITATION_STATUS[status],
                sent_at=timezone.now() if sent else None,
                accepted_at=timezone.now() if status == "accepted" else None,
            )
