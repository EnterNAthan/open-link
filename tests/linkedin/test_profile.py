import json
from pathlib import Path

import pytest

from openprospect.core.contracts import ProfileData
from openprospect.linkedin.profile import ProfileParseError, parse_profile
from tests.linkedin.conftest import PROFILE_URL

GOLDEN = json.loads(
    (Path(__file__).parent.parent / "captures_golden.json").read_text(encoding="utf-8")
)


def parse(browser, serve, source):
    serve(PROFILE_URL, source)
    browser.open(PROFILE_URL)
    return parse_profile(browser.page)


# Recorded pages are anonymized: texts are "Texte fictif N", the structure is real.
@pytest.mark.parametrize(
    ("name", "full_name", "location", "connection"),
    [
        ("profile_connect", "Personne 1", "Texte fictif 24", "none"),
        ("profile_more", "Personne 4", "Texte fictif 25", "none"),
        ("profile_pending", "Personne 6", "Texte fictif 25", "pending"),
        ("profile_connected", "Personne 7", "Texte fictif 25", "connected"),
    ],
)
def test_recorded_profiles(browser, serve, name, full_name, location, connection):
    profile = parse(browser, serve, name)
    assert profile.full_name == full_name
    assert profile.headline == "Texte fictif 21"
    assert profile.location == location
    assert profile.connection == connection
    assert profile.experiences
    assert profile.current_position.title == profile.experiences[0].title
    assert profile.current_position.company_url.startswith("https://www.linkedin.com/company/")
    assert profile.extracted_at


@pytest.mark.usefixtures("both_markups")
@pytest.mark.parametrize("name", [n for n in GOLDEN if n.startswith(("profile", "invite"))])
def test_recorded_profiles_read_as_before_the_markup_change(browser, serve, name):
    """Golden values were produced by the reader that relied on data-view-name."""
    read = parse(browser, serve, name).to_dict()
    del read["extracted_at"]
    assert read == GOLDEN[name]


def test_profile_without_view_names(browser, serve):
    profile = parse(browser, serve, "profile_direct")
    assert profile.full_name == "Personne 38"
    assert profile.headline == "Texte fictif 16"
    assert profile.location == "Texte fictif 21"
    assert profile.connection == "none"  # "· 2nd" is shown, the "· 1st" next to it is hidden
    assert profile.about.startswith("Texte fictif 31")
    assert "more" not in profile.about.lower()
    assert [(e.title, e.company) for e in profile.experiences] == [
        ("Texte fictif 303", "Personne 39"),  # four roles in one company
        ("Texte fictif 303", "Personne 39"),
        ("Texte fictif 317", "Personne 39"),
        ("Texte fictif 323", "Personne 39"),
        ("Texte fictif 329", "Texte fictif 330"),
        ("Texte fictif 334", "Texte fictif 335"),
    ]
    position = profile.current_position
    assert (position.title, position.company) == ("Texte fictif 303", "Personne 39")
    assert position.company_url == "https://www.linkedin.com/company/entreprise-3/"


def test_recorded_about_is_read_without_its_expand_button(browser, serve):
    about = parse(browser, serve, "profile_more").about
    assert about.startswith("Texte fictif 27")
    assert "more" not in about.lower()


def test_recorded_profile_without_about(browser, serve):
    assert parse(browser, serve, "profile_connect").about == ""


def test_recorded_grouped_roles_share_the_company(browser, serve):
    experiences = parse(browser, serve, "profile_more").experiences
    assert [(e.title, e.company) for e in experiences[1:]] == [
        ("Texte fictif 366", "Texte fictif 363"),
        ("Texte fictif 377", "Texte fictif 363"),
    ]


def test_a_page_without_a_name_is_an_error(browser, serve):
    html = "<!DOCTYPE html><html><body><main><h2>Feed</h2></main></body></html>"
    with pytest.raises(ProfileParseError):
        parse(browser, serve, html)


# Real-looking text: only the structure of the recorded pages is kept.
def build(
    name="Jane Doe",
    degree="· 2nd",
    headline="DevOps Engineer at Acme",
    location="Lyon, France",
    contact="Contact info",
    actions='<a aria-label="Invite Jane Doe to connect" href="/in/jane/"><span>Connect</span></a>',
    about="",
    experience="",
    titles=("About", "Experience"),
):
    about_card = (
        f'<section><h2>{titles[0]}</h2>'
        f'<span data-testid="expandable-text-box">{about}<button><span>…</span>'
        "<span>more</span></button></span></section>"
        if about
        else ""
    )
    experience_card = (
        f"<section><h2>{titles[1]}</h2>{experience}</section>"
        if experience
        else ""
    )
    return f"""<!DOCTYPE html><html><body><main>
    <section aria-label="Primary content"><section>
      <div><div><div><h2>{name}</h2></div>
      <p>{degree}</p></div>
      <p>{headline}</p>
      <div><p>{location}</p><p>·</p><p><a href="/in/jane/">{contact}</a></p></div></div>
      <div>{actions}</div>
    </section>{about_card}{experience_card}</section></main></body></html>"""


def role(href, *paragraphs):
    texts = "".join(f"<p>{text}</p>" for text in paragraphs)
    return f'<a href="{href}">{texts}</a>'


def test_english_profile_in_full(browser, serve):
    experience = (
        role(
            "/company/acme/?trk=x",
            "Site Reliability Engineer",
            "Acme · Full-time",
            "Jan 2021 - Present · 3 yrs 11 mos",
            "Lyon, France",
        )
        + "<hr>"
        + role("/company/globex/", "Sysadmin", "Globex", "Mar 2018 - Dec 2020 · 2 yrs 10 mos")
    )
    profile = parse(browser, serve, build(about="I run things.", experience=experience))
    assert profile.full_name == "Jane Doe"
    assert profile.headline == "DevOps Engineer at Acme"
    assert profile.location == "Lyon, France"
    assert profile.about == "I run things."
    assert profile.connection == "none"
    position = profile.current_position
    assert (position.title, position.company) == ("Site Reliability Engineer", "Acme")
    assert position.company_url == "https://www.linkedin.com/company/acme/"
    assert position.since == "Jan 2021"
    assert [(e.title, e.company, e.period) for e in profile.experiences] == [
        ("Site Reliability Engineer", "Acme", "Jan 2021 - Present"),
        ("Sysadmin", "Globex", "Mar 2018 - Dec 2020"),
    ]


def test_french_profile_with_a_pending_invitation(browser, serve):
    html = build(
        degree="· 2e",
        headline="Ingénieure DevOps",
        location="Lyon, France",
        contact="Coordonnées",
        actions='<a aria-label="En attente, cliquer pour retirer" href="/in/jane/">'
        "<span>En attente</span></a>",
        experience=role(
            "/company/acme/", "Ingénieure DevOps", "Acme · CDI", "janv. 2021 - Aujourd’hui · 4 ans"
        ),
        about="J’automatise.",
        titles=("Infos", "Expérience"),
    )
    profile = parse(browser, serve, html)
    assert profile.connection == "pending"
    assert profile.location == "Lyon, France"
    assert profile.about == "J’automatise."
    assert profile.current_position.since == "janv. 2021"


def test_two_headers_are_not_guessed_between(browser, serve):
    html = build()
    header = html[html.index("<section>") :]
    header = header[: header.index("</section>") + len("</section>")]
    with pytest.raises(ProfileParseError):
        parse(browser, serve, html.replace(header, header + header))


def test_first_degree_is_connected_even_with_a_message_button_only(browser, serve):
    profile = parse(browser, serve, build(degree="· 1st", actions="<a><span>Message</span></a>"))
    assert profile.connection == "connected"


def test_french_connect_button(browser, serve):
    html = build(degree="· 3e+", actions="<a><span>Se connecter</span></a>")
    assert parse(browser, serve, html).connection == "none"


def test_unknown_state_without_degree_nor_button(browser, serve):
    assert parse(browser, serve, build(degree="", actions="")).connection == "unknown"


def test_grouped_roles_in_one_company(browser, serve):
    experience = (
        role("/company/acme/", "Acme", "5 yrs 2 mos")
        + role("/company/acme/", "Staff Engineer", "Full-time", "Jan 2023 - Present · 1 yr")
        + role("/company/acme/", "Engineer", "Full-time", "Jan 2019 - Dec 2022 · 4 yrs")
    )
    profile = parse(browser, serve, build(experience=experience))
    assert [(e.title, e.company) for e in profile.experiences] == [
        ("Staff Engineer", "Acme"),
        ("Engineer", "Acme"),
    ]
    assert profile.current_position.title == "Staff Engineer"


def test_a_finished_latest_role_gives_no_current_position(browser, serve):
    experience = role("/company/acme/", "Engineer", "Acme", "Jan 2019 - Dec 2022 · 4 yrs")
    profile = parse(browser, serve, build(experience=experience))
    assert profile.current_position.title == ""
    assert profile.experiences[0].title == "Engineer"


def test_missing_fields_are_empty_strings(browser, serve):
    profile = parse(browser, serve, build(headline="", location=""))
    assert profile.about == ""
    assert profile.experiences == []
    assert profile.current_position.title == ""
    assert profile.location == ""


def test_headline_alone_is_not_taken_for_the_location(browser, serve):
    profile = parse(browser, serve, build(location=""))
    # With the location paragraph empty, only the headline is left.
    assert profile.headline == "DevOps Engineer at Acme"
    assert profile.location == ""


def test_profile_round_trips_through_the_lead_schema(browser, serve):
    profile = parse(browser, serve, "profile_connect")
    assert ProfileData.from_dict(profile.to_dict()) == profile
