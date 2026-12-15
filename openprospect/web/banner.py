from django.conf import settings
from django.utils import timezone

from openprospect.core.models import ActivityLog
from openprospect.web.accounts import current_account


def banner_context() -> dict:
    account = current_account()
    paused_until = account.search_paused_until
    alert = None
    if account.status == account.Status.BLOCKED:
        alert = account.activity.filter(level=ActivityLog.Level.ALERT).first()
    return {
        "account": account,
        "dry_run": settings.DRY_RUN,
        "searches_paused_until": (
            paused_until if paused_until and paused_until > timezone.now() else None
        ),
        "block_alert": alert,
    }
