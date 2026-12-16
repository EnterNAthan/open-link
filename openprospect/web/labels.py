"""French labels for the values stored in the database."""

from openprospect.core.contracts import BlockReason, CriterionKind
from openprospect.core.models import Account, Campaign, Lead, Source

LABELS: dict[str, dict[str, str]] = {
    "account_status": {
        Account.Status.DISCONNECTED: "Déconnecté",
        Account.Status.CONNECTED: "Connecté",
        Account.Status.PAUSED: "En pause",
        Account.Status.BLOCKED: "Bloqué",
    },
    "block_reason": {
        BlockReason.CAPTCHA: "LinkedIn affiche un CAPTCHA.",
        BlockReason.CHECKPOINT: "LinkedIn demande une vérification de sécurité.",
        BlockReason.LOGGED_OUT: "La session LinkedIn est déconnectée.",
        BlockReason.RESTRICTED: "LinkedIn signale un avertissement ou une restriction.",
        BlockReason.INVITE_LIMIT: "La limite d'invitations de LinkedIn est atteinte.",
        BlockReason.REPEATED_ERRORS: "Trois erreurs inexpliquées de suite.",
        BlockReason.PAGE_CHANGED: "LinkedIn a peut-être changé une page : lecture impossible.",
    },
    "lead_status": {
        Lead.Status.COLLECTED: "Collecté",
        Lead.Status.EXTRACTED: "Profil lu",
        Lead.Status.EVALUATED: "Évalué",
        Lead.Status.INVITE_QUEUED: "Invitation en attente",
        Lead.Status.INVITED: "Invité",
        Lead.Status.ACCEPTED: "Accepté",
        Lead.Status.INVITE_FAILED: "Invitation impossible",
        Lead.Status.SKIPPED: "Écarté",
    },
    "verdict": {
        Lead.Verdict.NONE: "Pas encore jugé",
        Lead.Verdict.QUALIFIED: "Qualifié",
        Lead.Verdict.UNSURE: "Incertain",
        Lead.Verdict.REJECTED: "Hors cible",
    },
    "invitation_status": {
        "queued": "En attente d'envoi",
        "sent": "Envoyée",
        "dry_run": "Simulée (DRY_RUN)",
        "unconfirmed": "Envoi non confirmé",
        "failed": "Échec",
        "accepted": "Acceptée",
    },
    "qualification_mode": {"rules": "Règles", "ai": "IA", "human": "Avis humain"},
    "flow": {
        Campaign.Flow.INVITE_FIRST: "Inviter d'abord",
        Campaign.Flow.QUALIFY_FIRST: "Qualifier avant",
    },
    "campaign_status": {
        Campaign.Status.ACTIVE: "Active",
        Campaign.Status.PAUSED: "En pause",
        Campaign.Status.ARCHIVED: "Archivée",
    },
    "source_status": {
        Source.Status.PENDING: "En attente",
        Source.Status.RUNNING: "En cours",
        Source.Status.PAUSED: "En pause",
        Source.Status.DONE: "Terminée",
        Source.Status.FAILED: "En échec",
    },
    "criterion_kind": {
        CriterionKind.TITLE: "Poste actuel",
        CriterionKind.LOCATION: "Lieu",
        CriterionKind.PROFILE_CONTAINS: "Mots présents dans le profil",
        CriterionKind.PROFILE_EXCLUDES: "Mots absents du profil",
        CriterionKind.COMPANY_HAS_TITLE: "Poste présent dans l'entreprise",
        CriterionKind.COMPANY_LACKS_TITLE: "Poste absent de l'entreprise",
        CriterionKind.COMPANY_SIZE: "Effectif de l'entreprise",
        CriterionKind.FREE: "Question libre",
    },
    "usage": {
        "invites_day": "Invitations par jour",
        "invites_week": "Invitations sur 7 jours",
        "profile_views_day": "Visites par jour",
        "search_pages_day": "Pages de recherche par jour",
        "company_checks_day": "Vérifications d'entreprise par jour",
        "actions_hour": "Actions par heure",
    },
}

COMPANY_KINDS = (
    CriterionKind.COMPANY_HAS_TITLE,
    CriterionKind.COMPANY_LACKS_TITLE,
    CriterionKind.COMPANY_SIZE,
)


def label(group: str, value: str) -> str:
    return LABELS[group].get(value, value)


def choices(group: str) -> list[tuple[str, str]]:
    return [(str(value), text) for value, text in LABELS[group].items()]
