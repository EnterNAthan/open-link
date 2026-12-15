from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_POST

from openprospect.core import services
from openprospect.core.models import ActivityLog, Lead
from openprospect.limits import api as limits
from openprospect.web.accounts import current_account
from openprospect.web.banner import banner_context
from openprospect.web.views.common import back, partial_login_required


def _counts(field: str, values) -> list[tuple[str, int]]:
    found = dict(Lead.objects.values_list(field).annotate(total=Count("id")))
    return [(value, found.get(value, 0)) for value in values]


def _context() -> dict:
    account = current_account()
    now = timezone.now()
    return {
        "statuses": _counts("status", Lead.Status.values),
        "verdicts": _counts("verdict", Lead.Verdict.values),
        "usage": limits.usage(account, now),
        "monthly": limits.monthly_usage(account, now),
        "activities": ActivityLog.objects.filter(account=account).select_related("lead")[:20],
    }


@login_required
def dashboard(request):
    return render(request, "web/dashboard.html", _context())


@partial_login_required
def dashboard_partial(request):
    return render(request, "web/_dashboard.html", _context())


@partial_login_required
def banner_partial(request):
    return render(request, "web/_banner.html", banner_context())


@login_required
@require_POST
def pause(request):
    services.pause_account(current_account())
    return back(request, "dashboard")


@login_required
@require_POST
def resume(request):
    services.resume_account(current_account())
    return back(request, "dashboard")


@login_required
@require_POST
def open_browser(request):
    services.enqueue(current_account(), "login")
    messages.info(
        request,
        "Ouverture du navigateur demandée. Le worker doit être lancé (manage.py run_worker).",
    )
    return back(request, "dashboard")
