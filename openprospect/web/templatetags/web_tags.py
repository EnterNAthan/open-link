from django import template

from openprospect.web import labels
from openprospect.web.banner import banner_context

register = template.Library()

LINKEDIN_PREFIX = "https://www.linkedin.com/"


@register.filter
def label(value: str, group: str) -> str:
    return labels.label(group, value)


@register.filter
def linkedin_url(url: str) -> str:
    """Only LinkedIn links are ever rendered: collected data is not trusted."""
    return url if url and url.startswith(LINKEDIN_PREFIX) else ""


@register.inclusion_tag("web/_banner.html", takes_context=True)
def status_banner(context):
    return banner_context() | {"csrf_token": context.get("csrf_token")}
