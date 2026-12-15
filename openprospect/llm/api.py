"""Anthropic client and API key. The only module that talks to the model."""

from __future__ import annotations

import base64
import hashlib
import json
import logging

import anthropic
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

from openprospect.core.models import Setting

logger = logging.getLogger(__name__)

_KEY_SETTING = "anthropic_api_key"
_MAX_TOKENS = 16000
# Server-side retry on a refusal, only offered for the default model.
_FALLBACK_MODEL = "claude-sonnet-5-5"


class LLMError(Exception):
    """The model could not be used. The message is shown to the user."""


def _fernet() -> Fernet:
    digest = hashlib.sha256(b"openprospect.llm:" + settings.SECRET_KEY.encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def _api_key() -> str:
    """The environment variable wins over the key saved in the interface."""
    if settings.ANTHROPIC_API_KEY:
        return settings.ANTHROPIC_API_KEY
    row = Setting.objects.filter(key=_KEY_SETTING).first()
    if row is None:
        return ""
    try:
        return _fernet().decrypt(row.value.encode()).decode()
    except InvalidToken:
        logger.warning("Saved API key cannot be decrypted: APP_SECRET has changed.")
        return ""


def has_api_key() -> bool:
    return bool(_api_key())


def set_api_key(value: str) -> None:
    """Save the key encrypted. An empty value deletes it."""
    value = value.strip()
    if not value:
        Setting.objects.filter(key=_KEY_SETTING).delete()
        return
    token = _fernet().encrypt(value.encode()).decode()
    Setting.objects.update_or_create(key=_KEY_SETTING, defaults={"value": token})


def complete_json(system: str, content: str, schema: dict) -> dict:
    """One request whose answer follows schema. Raises LLMError, never returns a partial."""
    key = _api_key()
    if not key:
        raise LLMError("Aucune clé API Anthropic : ajoutez-en une dans les réglages.")
    params = {
        "model": settings.LLM_MODEL,
        "max_tokens": _MAX_TOKENS,
        "system": system,
        "messages": [{"role": "user", "content": content}],
        "output_config": {"format": {"type": "json_schema", "schema": schema}},
    }
    if settings.LLM_MODEL == _FALLBACK_MODEL:
        params |= {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    try:
        response = anthropic.Anthropic(api_key=key).beta.messages.create(**params)
    except anthropic.AuthenticationError as error:
        raise LLMError("Clé API refusée par Anthropic.") from error
    except anthropic.RateLimitError as error:
        raise LLMError("Limite de l'API Anthropic atteinte : réessayez plus tard.") from error
    except anthropic.APIStatusError as error:
        raise LLMError(f"Erreur de l'API Anthropic ({error.status_code}).") from error
    except anthropic.APIConnectionError as error:
        raise LLMError("API Anthropic injoignable : vérifiez la connexion réseau.") from error

    if response.stop_reason != "end_turn":
        raise LLMError(f"Réponse du modèle inutilisable (arrêt : {response.stop_reason}).")
    texts = [block.text for block in response.content if block.type == "text"]
    try:
        data = json.loads(texts[-1])
    except (IndexError, ValueError) as error:
        raise LLMError("Réponse du modèle illisible.") from error
    if not isinstance(data, dict):
        raise LLMError("Réponse du modèle illisible.")
    return data
