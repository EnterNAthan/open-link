import pytest

from openprospect.core.anonymize import anonymize

PAGE = """<!DOCTYPE html>
<html lang="fr"><head><title>(2) Jeanne Martin | LinkedIn</title>
<meta name="clientPageInstance" content="urn:li:page:jeanne-martin-8a7b">
<link rel="stylesheet" href="https://static.licdn.com/a.css">
<style>.x{background:url(https://media.licdn.com/photo-jeanne.jpg)}</style></head>
<body>
<!-- Jeanne Martin -->
<code id="bpr-1">{"firstName":"Jeanne","publicIdentifier":"jeanne-martin-8a7b"}</code>
<script>window.me = "Jeanne Martin";</script>
<iframe src="https://example.org/jeanne"><p>Jeanne</p></iframe>
<input type="hidden" name="csrf" value="ajax:123456789">
<input type="text" value="Jeanne Martin">
<img src="https://media.licdn.com/dms/image/photo-jeanne.jpg" alt="Jeanne Martin">
<main data-member-id="987654321" data-urn="urn:li:fsd_profile:ACoAABcDeFg"
      data-json='{"name":"Jeanne Martin"}' data-test="top-card">
<h1 class="text-heading">Jeanne Martin</h1>
<div>Directrice technique chez Zorglub</div>
<span>2e</span><span>500+ relations</span>
<a href="https://www.linkedin.com/in/jeanne-martin-8a7b/?miniProfileUrn=urn%3Ali%3A1">
  Jeanne Martin</a>
<a href="/company/zorglub/people/?keywords=devops">Zorglub</a>
<a href="https://zorglub.example.com/contact">zorglub.example.com</a>
<button aria-label="Inviter Jeanne Martin à rejoindre votre réseau"
        onclick="track('jeanne')"><span>Se connecter</span></button>
<button aria-label="More actions" title="Plus">Plus</button>
<p title="jeanne.martin@zorglub.example.com">06 12 34 56 78</p>
</main></body></html>"""


@pytest.fixture
def result():
    return anonymize(PAGE, ["Jeanne Martin", "Zorglub"])


@pytest.mark.parametrize(
    "secret",
    [
        "jeanne", "martin", "zorglub", "directrice", "987654321", "acoaab", "urn:li:fsd",
        "licdn", "example.org", "example.com", "<script", "<code", "<iframe", "<!--",
        "onclick", "12 34", "123456789", "firstname",
    ],
)
def test_nothing_personal_remains(result, secret):
    assert secret not in result.lower()


def test_structure_and_interface_labels_are_kept(result):
    assert '<h1 class="text-heading">Personne 1</h1>' in result
    assert 'aria-label="Inviter Personne 1 à rejoindre votre réseau"' in result
    assert "<span>Se connecter</span>" in result
    assert 'aria-label="More actions"' in result
    assert 'data-test="top-card"' in result
    assert 'href="/in/personne-1/"' in result
    assert 'href="/company/entreprise-1/people/"' in result
    assert "<span>2e</span>" in result and "500+ relations" in result
    assert "<title>(2) Personne 1 | LinkedIn</title>" in result


def test_without_any_name_given_the_page_is_still_anonymized():
    result = anonymize(PAGE).lower()

    for secret in ("jeanne", "zorglub", "directrice"):
        assert secret not in result


def test_profile_slug_glued_to_a_technical_id_is_replaced():
    source = (
        '<a href="/in/jeanne-martin-6a1234567/">x</a>'
        '<div id="profileCardsActivityjeanne-martin-6a1234567"></div>'
        '<div id="Cardjeanne-martin-6a1234567_content"></div>'
    )
    result = anonymize(source, ["Jeanne Martin"]).casefold()
    assert "jeanne" not in result and "martin" not in result
    assert 'id="profilecardsactivitypersonne-1"' in result


def test_profile_slug_without_hyphen_is_replaced_too():
    source = (
        '<a href="/in/jeannemartincb/">x</a><a href="/company/linkedin/">y</a>'
        '<div id="profileCardsActivityjeannemartincb"></div>'
        '<div id="com.linkedin.sdui.card"></div>'
    )
    result = anonymize(source, ["Jeanne Martin"])
    assert 'id="profileCardsActivitypersonne-1"' in result
    assert "jeanne" not in result.casefold()
