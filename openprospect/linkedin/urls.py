"""LinkedIn URL helpers. Brick 02."""

from urllib.parse import unquote, urlsplit

LINKEDIN = "https://www.linkedin.com"


def is_linkedin_url(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    return host == "linkedin.com" or host.endswith(".linkedin.com")


def public_id(url: str) -> str:
    """The identifier of /in/<id>/, decoded. Empty if this is not a profile URL."""
    parts = [part for part in urlsplit(url).path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "in":
        return unquote(parts[1])
    return ""


def same_person(left: str, right: str) -> bool:
    return unquote(left).strip().casefold() == unquote(right).strip().casefold()


def profile_url(identifier: str) -> str:
    return f"{LINKEDIN}/in/{identifier}/"


def company_url(href: str) -> str:
    """Absolute company page URL, without query or fragment. Empty if it is not one."""
    parts = [part for part in urlsplit(href).path.split("/") if part]
    if len(parts) >= 2 and parts[0] == "company":
        return f"{LINKEDIN}/company/{parts[1]}/"
    return ""
