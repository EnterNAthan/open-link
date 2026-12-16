"""LinkedIn pages for the offline pipeline test.

Built on the invitation page of tests/invites (the real flow: Connect, dialog, Pending) with
what the profile reader and the company check need: name, headline, experience, company tab.
"""

from tests.invites.pages import profile_page
from tests.search.conftest import people_tab

LINKEDIN = "https://www.linkedin.com"


def filtered_url(company_number: int) -> str:
    """Where LinkedIn sends the company search box once a title is typed."""
    return (
        f"{LINKEDIN}/search/results/people/?origin=COMPANY_PAGE_CANNED_SEARCH"
        f"&currentCompany=%5B%22{company_number}%22%5D&keywords="
    )


def profile(public_id: str, name: str, role: str, company: str) -> str:
    """A 2nd degree profile with a Connect button, a headline and one current experience."""
    html = profile_page("en", "direct", name=name, public_id=public_id)
    # The invitation state lives in localStorage, shared by every profile of the origin.
    html = html.replace("'invited'", f"'invited:{public_id}'")
    card = '<div data-view-name="profile-top-card">'
    header = f"<h2>{name}</h2><p>· 2nd</p><p>{role}</p><p>Lyon</p>"
    experience = (
        f'<section data-view-name="profile-card-experience">'
        f'<a href="/company/{company}/"><p>{role}</p><p>{company} · Full-time</p>'
        f"<p>Jan 2022 - Present</p></a></section>"
    )
    return html.replace(card, card + header).replace("</main>", experience + "</main>")


def company_tab(number: int) -> str:
    """The company People tab: its search box redirects to the results of that company."""
    return people_tab(filtered_url(number))


def connections(accepted: list[str]) -> str:
    """The recent connections: someone else, plus the people who accepted."""
    links = "".join(f'<a href="/in/{pid}/">{pid}</a>' for pid in ["someone-else", *accepted])
    return f"<html><body><main>{links}</main></body></html>"
