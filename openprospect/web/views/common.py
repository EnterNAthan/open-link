import functools

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

NOT_AVAILABLE = "Cette fonction n'est pas encore disponible dans cette version."


def partial_login_required(view):
    """An expired session must reload the page, not nest the login form inside a fragment."""
    protected = login_required(view)

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated and request.headers.get("HX-Request"):
            return HttpResponse(status=204, headers={"HX-Redirect": reverse("login")})
        return protected(request, *args, **kwargs)

    return wrapper


def back(request, fallback: str, *args):
    """Return to the page that posted the form, if it is one of ours."""
    target = request.POST.get("next", "")
    if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return redirect(target)
    return redirect(fallback, *args)
