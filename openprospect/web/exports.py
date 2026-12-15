"""CSV export. Lead data comes from LinkedIn: it must never run as a spreadsheet formula."""

import csv
import json
from collections.abc import Iterable

from django.http import HttpResponse

from openprospect.core.models import Lead
from openprospect.web.labels import label

_FORMULA_START = ("=", "+", "-", "@")

HEADER = [
    "nom",
    "titre",
    "entreprise",
    "lieu",
    "profil",
    "campagne",
    "statut",
    "raison_statut",
    "verdict",
    "raison_verdict",
    "collecte_le",
    "invitation",
    "invitation_envoyee_le",
    "invitation_acceptee_le",
    "profil_extrait",
]


def safe_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text.startswith(("\t", "\r", "\n")) or text.lstrip().startswith(_FORMULA_START):
        return f"'{text}"
    return text


def _row(lead: Lead) -> list[object]:
    qualifications = sorted(lead.qualifications.all(), key=lambda q: (q.created_at, q.pk))
    invitation = getattr(lead, "invitation", None)
    return [
        lead.full_name,
        lead.headline,
        lead.company_name,
        lead.location,
        lead.profile_url,
        lead.campaign.name,
        label("lead_status", lead.status),
        lead.status_reason,
        label("verdict", lead.verdict),
        qualifications[-1].reason if qualifications else "",
        lead.collected_at.isoformat(),
        label("invitation_status", invitation.status) if invitation else "",
        invitation.sent_at.isoformat() if invitation and invitation.sent_at else "",
        invitation.accepted_at.isoformat() if invitation and invitation.accepted_at else "",
        json.dumps(lead.profile, ensure_ascii=False) if lead.profile else "",
    ]


def leads_csv(leads: Iterable[Lead], filename: str) -> HttpResponse:
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("﻿")  # Excel needs the BOM to read accents
    writer = csv.writer(response, delimiter=";", quoting=csv.QUOTE_ALL)
    writer.writerow(HEADER)
    for lead in leads:
        writer.writerow([safe_cell(value) for value in _row(lead)])
    return response
