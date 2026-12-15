import json
import logging
import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from openprospect.core.contracts import Criterion, CriterionKind, ScenarioSpec
from openprospect.core.models import Scenario
from openprospect.llm.api import has_api_key
from openprospect.qualify import api as qualify
from openprospect.web.forms import CriterionForm, NewScenarioForm, ScenarioForm
from openprospect.web.labels import COMPANY_KINDS, choices
from openprospect.web.views.common import NOT_AVAILABLE

logger = logging.getLogger(__name__)
DEFAULT_THRESHOLD = 70


def _latest(scenario: Scenario):
    """(version or None, parsed spec) of the version in use."""
    version = scenario.versions.order_by("-number").first()
    return version, ScenarioSpec.from_dict(version.spec if version else {})


def _threshold(version) -> int:
    return version.threshold if version else DEFAULT_THRESHOLD


def _save_version(request, scenario: Scenario, spec: ScenarioSpec, threshold: int) -> bool:
    try:
        qualify.create_version(scenario, spec.to_dict(), threshold)
    except ValueError as error:
        messages.error(request, f"Scénario non enregistré : {error}")
        return False
    messages.success(request, "Nouvelle version enregistrée.")
    return True


def _next_id(scenario: Scenario) -> str:
    """Never reuse an id: company checks refer to criteria by id across versions."""
    used = [0]
    for version in scenario.versions.all():
        for criterion in version.spec.get("criteria", []):
            match = re.fullmatch(r"c(\d+)", str(criterion.get("id", "")))
            if match:
                used.append(int(match.group(1)))
    return f"c{max(used) + 1}"


@login_required
def scenario_list(request):
    rows = [(scenario, *_latest(scenario)) for scenario in Scenario.objects.order_by("name")]
    return render(request, "web/scenario_list.html", {"rows": rows})


@login_required
def scenario_new(request):
    form = NewScenarioForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        title = Criterion(
            id="c1",
            kind=CriterionKind.TITLE,
            label=data["titles"][0],
            values=data["titles"],
            required=True,
        )
        spec = ScenarioSpec(summary=data["description"], criteria=[title])
        try:
            with transaction.atomic():
                scenario = Scenario.objects.create(
                    name=data["name"], description=data["description"]
                )
                qualify.create_version(scenario, spec.to_dict(), DEFAULT_THRESHOLD)
        except ValueError as error:
            form.add_error(None, str(error))
        else:
            return redirect("scenario_detail", scenario.pk)
    return render(request, "web/scenario_new.html", {"form": form, "has_key": has_api_key()})


@login_required
def scenario_detail(request, pk: int):
    scenario = get_object_or_404(Scenario, pk=pk)
    version, spec = _latest(scenario)
    form = ScenarioForm(
        request.POST or None,
        initial={
            "name": scenario.name,
            "description": scenario.description,
            "threshold": _threshold(version),
        },
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        scenario.name, scenario.description = data["name"], data["description"]
        scenario.save(update_fields=["name", "description"])
        if data["threshold"] != _threshold(version):
            _save_version(request, scenario, spec, data["threshold"])
        else:
            messages.success(request, "Scénario enregistré.")
        return redirect("scenario_detail", pk)
    context = {
        "scenario": scenario,
        "version": version,
        "criteria": spec.criteria,
        "form": form,
        "has_key": has_api_key(),
        "company_kinds": COMPANY_KINDS,
        "kinds": choices("criterion_kind"),
        "history": [
            (item, ScenarioSpec.from_dict(item.spec).criteria)
            for item in scenario.versions.order_by("-number")
        ],
    }
    return render(request, "web/scenario_detail.html", context)


def _criterion_page(request, scenario: Scenario, form: CriterionForm):
    return render(
        request,
        "web/criterion_form.html",
        {"scenario": scenario, "form": form, "kind": form.kind, "company_kinds": COMPANY_KINDS},
    )


@login_required
def criterion_add(request, pk: int):
    scenario = get_object_or_404(Scenario, pk=pk)
    version, spec = _latest(scenario)
    kind = request.POST.get("kind") or request.GET.get("kind", "")
    if kind not in {item.value for item in CriterionKind}:
        raise Http404("Type de critère inconnu.")
    form = CriterionForm(kind, request.POST or None)
    if request.method == "POST" and form.is_valid():
        spec.criteria.append(form.to_criterion(_next_id(scenario)))
        if _save_version(request, scenario, spec, _threshold(version)):
            return redirect("scenario_detail", pk)
    return _criterion_page(request, scenario, form)


@login_required
def criterion_edit(request, pk: int, cid: str):
    scenario = get_object_or_404(Scenario, pk=pk)
    version, spec = _latest(scenario)
    index = next((i for i, item in enumerate(spec.criteria) if item.id == cid), None)
    if index is None:
        raise Http404("Critère introuvable.")
    current = spec.criteria[index]
    form = CriterionForm(current.kind, request.POST or None, criterion=current)
    if request.method == "POST" and form.is_valid():
        spec.criteria[index] = form.to_criterion(cid)
        if _save_version(request, scenario, spec, _threshold(version)):
            return redirect("scenario_detail", pk)
    return _criterion_page(request, scenario, form)


@login_required
@require_POST
def criterion_delete(request, pk: int, cid: str):
    scenario = get_object_or_404(Scenario, pk=pk)
    version, spec = _latest(scenario)
    kept = [item for item in spec.criteria if item.id != cid]
    if len(kept) == len(spec.criteria):
        raise Http404("Critère introuvable.")
    spec.criteria = kept
    _save_version(request, scenario, spec, _threshold(version))
    return redirect("scenario_detail", pk)


@login_required
@require_POST
def duplicate(request, pk: int):
    source = get_object_or_404(Scenario, pk=pk)
    version, spec = _latest(source)
    try:
        with transaction.atomic():
            copy = Scenario.objects.create(
                name=f"{source.name} (copie)"[:200], description=source.description
            )
            if version:
                qualify.create_version(copy, spec.to_dict(), version.threshold)
    except ValueError as error:
        messages.error(request, f"Duplication impossible : {error}")
        return redirect("scenario_detail", pk)
    return redirect("scenario_detail", copy.pk)


def _draft_target(request) -> Scenario | None:
    pk = request.POST.get("scenario", "")
    return get_object_or_404(Scenario, pk=pk) if pk.isdigit() else None


@login_required
@require_POST
def draft(request):
    """Ask the AI for criteria. Nothing is saved until the user has read them."""
    scenario = _draft_target(request)
    description = request.POST.get("description", "").strip()
    target = ("scenario_detail", scenario.pk) if scenario else ("scenario_new",)
    if not description:
        messages.error(request, "Décrivez d'abord la personne que vous cherchez.")
        return redirect(*target)
    try:
        result = qualify.draft_spec(description)
    except NotImplementedError:
        messages.error(request, NOT_AVAILABLE)
        return redirect(*target)
    except Exception:  # external API: any failure is shown, never silently replaced
        logger.exception("draft_spec failed")
        messages.error(request, "L'IA n'a pas pu analyser la description. Réessayez.")
        return redirect(*target)
    context = {
        "scenario": scenario,
        "description": description,
        "criteria": ScenarioSpec.from_dict(result.spec).criteria,
        "questions": result.questions,
        "spec_json": json.dumps(result.spec),
        "company_kinds": COMPANY_KINDS,
    }
    return render(request, "web/scenario_draft.html", context)


@login_required
@require_POST
def draft_save(request):
    scenario = _draft_target(request)
    description = request.POST.get("description", "").strip()
    try:
        spec = ScenarioSpec.from_dict(json.loads(request.POST.get("spec", "")))
        with transaction.atomic():
            if scenario is None:
                name = request.POST.get("name", "").strip() or description[:60]
                scenario = Scenario.objects.create(name=name[:200], description=description)
                threshold = DEFAULT_THRESHOLD
            else:
                scenario.description = description
                scenario.save(update_fields=["description"])
                threshold = _threshold(_latest(scenario)[0])
            qualify.create_version(scenario, spec.to_dict(), threshold)
    except (ValueError, TypeError, AttributeError) as error:
        messages.error(request, f"Critères non enregistrés : {error}")
        return redirect("scenario_new")
    return redirect("scenario_detail", scenario.pk)
