import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Max
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from openprospect.core import services
from openprospect.core.contracts import CriterionKind, ScenarioSpec, SearchQuery
from openprospect.core.models import Campaign, Source
from openprospect.llm.api import has_api_key
from openprospect.qualify import api as qualify
from openprospect.search import api as search
from openprospect.web.accounts import current_account
from openprospect.web.forms import CampaignForm, SourceForm
from openprospect.web.labels import COMPANY_KINDS
from openprospect.web.views.common import NOT_AVAILABLE

logger = logging.getLogger(__name__)


def _spec(campaign: Campaign) -> ScenarioSpec:
    version = campaign.scenario.versions.order_by("-number").first()
    return ScenarioSpec.from_dict(version.spec if version else {})


def _warnings(campaign: Campaign) -> list[str]:
    kinds = {criterion.kind for criterion in _spec(campaign).criteria}
    warnings = []
    if campaign.flow == Campaign.Flow.INVITE_FIRST and kinds & set(COMPANY_KINDS):
        warnings.append(
            "Ce scénario a un critère d'entreprise : en « Inviter d'abord », il ne sera "
            "vérifié qu'après l'acceptation."
        )
    if campaign.validation_mode == Campaign.ValidationMode.RULES and CriterionKind.FREE in kinds:
        warnings.append(
            "Ce scénario a une question libre : en mode « Règles », elle ne peut pas être jugée "
            "et les profils resteront incertains si elle est obligatoire."
        )
    return warnings


def _yields(campaign: Campaign) -> list:
    try:
        return qualify.search_yields(campaign)
    except NotImplementedError:
        return []


@login_required
def campaign_list(request):
    campaigns = Campaign.objects.select_related("scenario").annotate(total=Count("leads"))
    return render(request, "web/campaign_list.html", {"campaigns": campaigns.order_by("name")})


@login_required
def campaign_new(request):
    form = CampaignForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        campaign = form.save(commit=False)
        campaign.account = current_account()
        campaign.status = Campaign.Status.PAUSED  # nothing runs before the user starts it
        campaign.save()
        messages.success(request, "Campagne créée. Ajoutez maintenant ses recherches.")
        return redirect("campaign_detail", campaign.pk)
    return render(request, "web/campaign_new.html", {"form": form})


@login_required
def campaign_detail(request, pk: int):
    campaign = get_object_or_404(Campaign.objects.select_related("scenario"), pk=pk)
    form = CampaignForm(request.POST or None, instance=campaign)
    if request.method == "POST":
        if form.is_valid():
            form.save()
            messages.success(request, "Campagne enregistrée.")
            return redirect("campaign_detail", pk)
        campaign.refresh_from_db()  # the invalid form altered the instance in memory
    yields = {item.query: item for item in _yields(campaign)}
    context = {
        "campaign": campaign,
        "form": form,
        "warnings": _warnings(campaign),
        "sources": [
            (source, yields.get(source.query) if source.query else None)
            for source in campaign.sources.order_by("position", "id")
        ],
        "source_form": SourceForm(),
    }
    return render(request, "web/campaign_detail.html", context)


@login_required
@require_POST
def start(request, pk: int):
    campaign = get_object_or_404(Campaign, pk=pk)
    try:
        services.start_campaign(campaign)
    except services.NotAllowed as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Campagne lancée.")
    return redirect("campaign_detail", pk)


@login_required
@require_POST
def pause(request, pk: int):
    Campaign.objects.filter(pk=pk, status=Campaign.Status.ACTIVE).update(
        status=Campaign.Status.PAUSED
    )
    return redirect("campaign_detail", pk)


@login_required
@require_POST
def archive(request, pk: int):
    Campaign.objects.filter(pk=pk).update(status=Campaign.Status.ARCHIVED)
    return redirect("campaign_list")


@login_required
@require_POST
def requalify(request, pk: int):
    campaign = get_object_or_404(Campaign, pk=pk)
    # Delivered by brick 04: absent until it is merged.
    requalify_pending = getattr(qualify, "requalify_pending", None)
    if requalify_pending is None:
        messages.error(request, NOT_AVAILABLE)
    else:
        messages.success(request, f"Jobs créés : {requalify_pending(campaign)}.")
    return redirect("campaign_detail", pk)


def _proposals(campaign: Campaign) -> tuple[list[SearchQuery], str]:
    """New searches only: AI with a key, one per title otherwise."""
    spec = _spec(campaign)
    if has_api_key():
        found = qualify.suggest_searches(spec, _yields(campaign))
        origin = Source.Origin.AI
    else:
        found = qualify.default_searches(spec)
        origin = Source.Origin.DEFAULT
    existing = set(campaign.sources.values_list("query", flat=True))
    return [item for item in found if item.query not in existing], origin


@login_required
@require_POST
def propose(request, pk: int):
    campaign = get_object_or_404(Campaign, pk=pk)
    try:
        proposals, origin = _proposals(campaign)
    except NotImplementedError:
        messages.error(request, NOT_AVAILABLE)
        return redirect("campaign_detail", pk)
    except Exception:  # external API: any failure is shown, never silently replaced
        logger.exception("search suggestion failed")
        messages.error(request, "L'IA n'a pas pu proposer de recherches. Réessayez.")
        return redirect("campaign_detail", pk)
    return render(
        request,
        "web/proposals.html",
        {"campaign": campaign, "proposals": proposals, "origin": origin},
    )


def _create_source(campaign: Campaign, **fields) -> None:
    last = campaign.sources.aggregate(last=Max("position"))["last"]
    Source.objects.create(campaign=campaign, position=0 if last is None else last + 1, **fields)


@login_required
@require_POST
@transaction.atomic
def add_proposals(request, pk: int):
    campaign = get_object_or_404(Campaign, pk=pk)
    origin = request.POST.get("origin")
    if origin not in Source.Origin.values:
        origin = Source.Origin.USER
    added = 0
    for index in request.POST.getlist("pick"):
        query = request.POST.get(f"query_{index}", "").strip()[:500]
        if not query:
            continue
        _create_source(
            campaign,
            label=(request.POST.get(f"label_{index}", "").strip() or query)[:200],
            query=query,
            search_url=search.build_search_url(query),
            origin=origin,
        )
        added += 1
    messages.success(request, f"Recherches ajoutées : {added}.")
    return redirect("campaign_detail", pk)


def _source_values(form: SourceForm) -> dict | None:
    """Fields to store, or None after adding an error to the form."""
    data = form.cleaned_data
    query = data["query"]
    if data["url"]:
        # The worker will open this address: only the search brick may accept it.
        try:
            url = search.validate_search_url(data["url"])
        except NotImplementedError:
            form.add_error("url", NOT_AVAILABLE)
            return None
        except ValueError as error:
            form.add_error("url", str(error))
            return None
    else:
        url = search.build_search_url(query)
    return {
        "label": (data["label"] or query or "Recherche collée")[:200],
        "query": query,
        "search_url": url,
        "max_profiles": data["max_profiles"],
    }


@login_required
@require_POST
def source_add(request, pk: int):
    campaign = get_object_or_404(Campaign, pk=pk)
    form = SourceForm(request.POST)
    values = _source_values(form) if form.is_valid() else None
    if values is None:
        return render(request, "web/source_form.html", {"campaign": campaign, "form": form})
    _create_source(campaign, origin=Source.Origin.USER, **values)
    return redirect("campaign_detail", pk)


@login_required
def source_edit(request, pk: int):
    source = get_object_or_404(Source.objects.select_related("campaign"), pk=pk)
    form = SourceForm(
        request.POST or None,
        initial={
            "label": source.label,
            "query": source.query,
            "url": "" if source.query else source.search_url,
            "max_profiles": source.max_profiles,
        },
    )
    if request.method == "POST" and form.is_valid():
        values = _source_values(form)
        if values is not None:
            if values["search_url"] != source.search_url:
                # A different search starts again from its first page.
                values |= {"next_page": 1, "status": Source.Status.PENDING}
            for name, value in values.items():
                setattr(source, name, value)
            source.save(update_fields=list(values))
            return redirect("campaign_detail", source.campaign_id)
    return render(
        request,
        "web/source_form.html",
        {"campaign": source.campaign, "form": form, "source": source},
    )


@login_required
@require_POST
@transaction.atomic
def source_move(request, pk: int, direction: str):
    source = get_object_or_404(Source, pk=pk)
    if direction not in ("up", "down"):
        raise Http404
    ordered = list(Source.objects.filter(campaign_id=source.campaign_id).order_by("position", "id"))
    index = next(i for i, item in enumerate(ordered) if item.pk == source.pk)
    other = index - 1 if direction == "up" else index + 1
    if 0 <= other < len(ordered):
        ordered[index], ordered[other] = ordered[other], ordered[index]
    for position, item in enumerate(ordered):
        item.position = position
    Source.objects.bulk_update(ordered, ["position"])
    return redirect("campaign_detail", source.campaign_id)


@login_required
@require_POST
def source_toggle(request, pk: int):
    source = get_object_or_404(Source, pk=pk)
    if source.status != Source.Status.DONE:
        resumable = (Source.Status.PAUSED, Source.Status.FAILED)
        source.status = (
            Source.Status.PENDING if source.status in resumable else Source.Status.PAUSED
        )
        source.save(update_fields=["status"])
    return redirect("campaign_detail", source.campaign_id)


@login_required
@require_POST
def source_delete(request, pk: int):
    source = get_object_or_404(Source, pk=pk)
    campaign_id = source.campaign_id
    source.delete()  # its leads stay, without a source
    return redirect("campaign_detail", campaign_id)
