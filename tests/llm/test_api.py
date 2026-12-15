"""The Anthropic client is always faked: no network."""

import logging
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from openprospect.core.models import Setting
from openprospect.llm import api

pytestmark = pytest.mark.django_db
KEY = "sk-ant-test-0123456789"


def answer(text='{"ok": true}', stop_reason="end_turn"):
    return SimpleNamespace(
        stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)]
    )


@pytest.fixture
def fake_client(monkeypatch):
    """Set .reply to a response or an exception; requests are kept in .calls."""
    fake = SimpleNamespace(reply=answer(), calls=[])

    def create(**params):
        fake.calls.append(params)
        if isinstance(fake.reply, Exception):
            raise fake.reply
        return fake.reply

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key: client)
    return fake


def test_key_is_encrypted_and_never_logged(caplog, fake_client):
    caplog.set_level(logging.DEBUG)
    api.set_api_key(f"  {KEY} ")
    assert api.has_api_key()
    assert KEY not in Setting.objects.get().value
    assert api.complete_json("s", "c", {}) == {"ok": True}
    assert KEY not in caplog.text
    api.set_api_key("")
    assert not api.has_api_key()


def test_environment_key_wins(settings, monkeypatch):
    api.set_api_key(KEY)
    settings.ANTHROPIC_API_KEY = "sk-ant-from-env"
    used = []
    monkeypatch.setattr(anthropic, "Anthropic", lambda api_key: used.append(api_key))
    with pytest.raises(AttributeError):
        api.complete_json("s", "c", {})
    assert used == ["sk-ant-from-env"]


def test_changed_secret_means_no_key(settings):
    api.set_api_key(KEY)
    settings.SECRET_KEY = "another-secret"
    assert not api.has_api_key()


def test_request_uses_the_configured_model(settings, fake_client):
    settings.ANTHROPIC_API_KEY = KEY
    api.complete_json("system", "content", {"type": "object"})
    assert fake_client.calls[0]["model"] == settings.LLM_MODEL
    assert fake_client.calls[0]["output_config"]["format"]["schema"] == {"type": "object"}
    settings.LLM_MODEL = "another-model"
    api.complete_json("system", "content", {})
    assert "fallbacks" not in fake_client.calls[1]


def test_missing_key(fake_client):
    with pytest.raises(api.LLMError, match="Aucune clé"):
        api.complete_json("s", "c", {})
    assert not fake_client.calls


@pytest.mark.parametrize(
    "reply",
    [
        anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.invalid")),
        answer("not json"),
        answer("[1]"),
        answer(stop_reason="max_tokens"),
        answer(stop_reason="refusal"),
        SimpleNamespace(stop_reason="end_turn", content=[]),
    ],
)
def test_failures_raise_llm_error(settings, fake_client, reply):
    settings.ANTHROPIC_API_KEY = KEY
    fake_client.reply = reply
    with pytest.raises(api.LLMError):
        api.complete_json("s", "c", {})
