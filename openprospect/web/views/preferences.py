from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from openprospect.limits import api as limits
from openprospect.llm import api as llm
from openprospect.web.accounts import current_account
from openprospect.web.forms import ApiKeyForm, LimitsForm
from openprospect.web.views.common import NOT_AVAILABLE


def _limits_form(account, data=None) -> LimitsForm:
    return LimitsForm(data, account=account, usage=limits.usage(account, timezone.now()))


def _page(request, form: LimitsForm):
    return render(
        request,
        "web/preferences.html",
        {"form": form, "key_form": ApiKeyForm(), "has_key": llm.has_api_key()},
    )


@login_required
def preferences(request):
    return _page(request, _limits_form(current_account()))


@login_required
@require_POST
def save_limits(request):
    account = current_account()
    form = _limits_form(account, request.POST)
    if not form.is_valid():
        return _page(request, form)
    values = form.limit_values()
    if values:
        try:
            limits.update_limits(account, values)
        except NotImplementedError:
            form.add_error(None, NOT_AVAILABLE)
            return _page(request, form)
        except ValueError as error:
            form.add_error(None, str(error))
            return _page(request, form)
    account.warmup = form.cleaned_data["warmup"]
    account.save(update_fields=["warmup"])
    messages.success(request, "Réglages enregistrés.")
    return redirect("preferences")


@sensitive_post_parameters("api_key")
@login_required
@require_POST
def save_api_key(request):
    form = ApiKeyForm(request.POST)
    if form.is_valid():
        try:
            llm.set_api_key(form.cleaned_data["api_key"])
        except NotImplementedError:
            messages.error(request, NOT_AVAILABLE)
        except ValueError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, "Clé enregistrée.")
    return redirect("preferences")
