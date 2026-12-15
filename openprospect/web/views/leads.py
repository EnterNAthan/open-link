from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from openprospect.core import services
from openprospect.core.contracts import ProfileData
from openprospect.core.models import Campaign, Lead, Qualification
from openprospect.limits import api as limits
from openprospect.web.accounts import current_account
from openprospect.web.exports import leads_csv
from openprospect.web.forms import LeadFilterForm, VerdictForm
from openprospect.web.views.common import back

PAGE_SIZE = 50


def _filtered(request):
    """(filter form, leads annotated with their latest score)."""
    score = Qualification.objects.filter(lead=OuterRef("pk")).order_by("-created_at", "-id")
    leads = (
        Lead.objects.select_related("campaign")
        .annotate(score=Subquery(score.values("score")[:1]))
        .order_by("-collected_at", "-id")
    )
    form = LeadFilterForm(request.GET)
    form.is_valid()
    data = form.cleaned_data  # invalid values are absent and simply not applied
    for name in ("campaign", "status", "verdict"):
        if data.get(name):
            leads = leads.filter(**{name: data[name]})
    if data.get("min_score") is not None:
        leads = leads.filter(score__gte=data["min_score"])
    return form, leads


def _with_history(leads):
    return leads.select_related("campaign", "invitation").prefetch_related("qualifications")


@login_required
def lead_list(request):
    form, leads = _filtered(request)
    page = Paginator(leads, PAGE_SIZE).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(
        request, "web/lead_list.html", {"form": form, "page": page, "query": params.urlencode()}
    )


@login_required
def export(request):
    _, leads = _filtered(request)
    return leads_csv(_with_history(leads), "leads.csv")


@login_required
def export_person(request, pk: int):
    """Everything held about one person, across campaigns (access request)."""
    lead = get_object_or_404(Lead, pk=pk)
    leads = Lead.objects.filter(public_id__iexact=lead.public_id)
    return leads_csv(_with_history(leads), f"lead-{pk}.csv")


@login_required
def lead_detail(request, pk: int):
    lead = get_object_or_404(Lead.objects.select_related("campaign", "source"), pk=pk)
    qualifications = lead.qualifications.order_by("-created_at", "-id")
    return render(
        request,
        "web/lead_detail.html",
        {
            "lead": lead,
            "profile": ProfileData.from_dict(lead.profile) if lead.profile else None,
            "invitation": getattr(lead, "invitation", None),
            "qualifications": qualifications,
            "latest": qualifications.first(),
            "activities": lead.activity.all()[:20],
            "verdict_form": VerdictForm(),
        },
    )


@login_required
@require_POST
def approve(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    try:
        services.approve_lead(lead, by_human=True)
    except services.NotAllowed as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Invitation mise en attente.")
    return redirect("lead_detail", pk)


@login_required
@require_POST
def reject(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    try:
        services.reject_lead(lead, "Écarté à la main")
    except services.NotAllowed as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Lead écarté.")
    return redirect("lead_detail", pk)


@login_required
@require_POST
def verdict(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    form = VerdictForm(request.POST)
    if form.is_valid():
        services.set_verdict(lead, form.cleaned_data["verdict"], form.cleaned_data["reason"])
        messages.success(request, "Verdict enregistré.")
    else:
        messages.error(request, "Verdict inconnu.")
    return redirect("lead_detail", pk)


@login_required
@require_POST
def keep(request, pk: int):
    lead = get_object_or_404(Lead, pk=pk)
    lead.keep = not lead.keep
    lead.save(update_fields=["keep"])
    return redirect("lead_detail", pk)


@login_required
def delete(request, pk: int):
    """GET asks for confirmation, POST erases the person."""
    lead = get_object_or_404(Lead, pk=pk)
    if request.method != "POST":
        return render(request, "web/lead_delete.html", {"lead": lead})
    services.delete_lead(lead)
    messages.success(request, "Lead supprimé. Cette personne ne sera plus collectée ni invitée.")
    return redirect("lead_list")


def _awaiting_validation():
    return (
        Lead.objects.filter(
            Q(campaign__flow=Campaign.Flow.INVITE_FIRST, status=Lead.Status.COLLECTED)
            | Q(campaign__flow=Campaign.Flow.QUALIFY_FIRST, status=Lead.Status.EVALUATED)
        )
        .exclude(campaign__status=Campaign.Status.ARCHIVED)
        .select_related("campaign")
        .order_by("collected_at", "id")
    )


@login_required
def batch(request):
    if request.method == "POST":
        _decide(request)
        return back(request, "lead_batch")
    leads = _awaiting_validation()
    campaign = request.GET.get("campaign", "")
    if campaign.isdigit():
        leads = leads.filter(campaign_id=campaign)
    rates = {item.name: item.limit for item in limits.usage(current_account(), timezone.now())}
    return render(
        request,
        "web/lead_batch.html",
        {
            "page": Paginator(leads, PAGE_SIZE).get_page(request.GET.get("page")),
            "campaigns": Campaign.objects.order_by("name"),
            "campaign": campaign,
            "query": f"campaign={campaign}" if campaign.isdigit() else "",
            "per_day": rates.get("invites_day", 0),
            "per_week": rates.get("invites_week", 0),
        },
    )


def _decide(request) -> None:
    """Approve or reject the ticked leads, only among those awaiting validation."""
    action = request.POST.get("action")
    if action not in ("approve", "reject"):
        messages.error(request, "Action inconnue.")
        return
    ids = [value for value in request.POST.getlist("lead") if value.isdigit()]
    selected = list(_awaiting_validation().filter(pk__in=ids))
    if not selected:
        messages.error(request, "Aucun lead sélectionné.")
        return
    if action == "approve":
        done = len(services.approve_leads(selected))
        messages.success(request, f"Leads validés : {done}.")
    else:
        done = 0
        for lead in selected:
            try:
                services.reject_lead(lead, "Écarté à la validation")
                done += 1
            except services.NotAllowed:
                pass
        messages.success(request, f"Leads écartés : {done}.")
    if done < len(selected):
        messages.warning(
            request,
            f"Refusés : {len(selected) - done}. Le journal du tableau de bord dit pourquoi.",
        )
