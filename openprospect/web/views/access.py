from django.contrib.auth import login
from django.contrib.auth.models import User
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_post_parameters

from openprospect.web.accounts import current_account
from openprospect.web.forms import SetupForm


@sensitive_post_parameters("password1", "password2")
def setup(request):
    """First launch only: once an administrator exists, this page is closed."""
    if User.objects.exists():
        return redirect("login")
    form = SetupForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        # IMMEDIATE transaction: two simultaneous submissions cannot both create an admin.
        with transaction.atomic():
            if User.objects.exists():
                return redirect("login")
            user = form.save(commit=False)
            user.is_staff = user.is_superuser = True
            user.save()
            current_account()
        login(request, user)
        return redirect("dashboard")
    return render(request, "web/setup.html", {"form": form})


class Login(LoginView):
    template_name = "web/login.html"

    def dispatch(self, request, *args, **kwargs):
        if not User.objects.exists():
            return redirect("setup")
        return super().dispatch(request, *args, **kwargs)


class Logout(LogoutView):
    next_page = "login"
