"""Job kinds: which handler runs them, whether they need a browser, what they consume."""

from dataclasses import dataclass

from django.utils.module_loading import import_string

from openprospect.core.contracts import Handler


@dataclass(frozen=True)
class JobSpec:
    handler: str
    needs_browser: bool
    actions: tuple[str, ...] = ()


REGISTRY: dict[str, JobSpec] = {
    "login": JobSpec("openprospect.linkedin.handlers.login", True),
    "visit_profile": JobSpec(
        "openprospect.linkedin.handlers.visit_profile", True, ("profile_view",)
    ),
    "search_page": JobSpec("openprospect.search.handlers.search_page", True, ("search_page",)),
    "check_company": JobSpec(
        "openprospect.search.handlers.check_company", True, ("profile_view", "company_check")
    ),
    "qualify": JobSpec("openprospect.qualify.handlers.qualify", False),
    # The worker records every action but "invite": send_invite does it before the click.
    "send_invite": JobSpec(
        "openprospect.invites.handlers.send_invite", True, ("profile_view", "invite")
    ),
    "check_acceptances": JobSpec(
        "openprospect.invites.handlers.check_acceptances", True, ("profile_view",)
    ),
}


def get_handler(kind: str) -> Handler:
    return import_string(REGISTRY[kind].handler)
