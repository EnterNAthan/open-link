# ruff: noqa: E501  (HTML and JavaScript templates)
"""Profile pages for the invitation tests.

`profile_page` builds a small page that follows the structure of the real captures: a page
level "More" button, the sticky bar (hidden from accessibility, with its own "Connect"), the
top card holding the real actions, suggestions with their own "Connect" buttons, a "More" menu and the invitation dialog.
LinkedIn's side is simulated with `localStorage`, which survives a reload: `invited` is the
server-side state, `clicks` is the log of what the code clicked.
"""

import json

from playwright.sync_api import Page

TEXTS = {
    "en": {
        "connect": "Connect",
        "connect_label": "Invite {name} to connect",
        "pending": "Pending",
        "pending_label": "Pending, click to withdraw invitation sent to {name}",
        "more": "More",
        "contact": "Contact info",
        "follow": "Follow",
        "message": "Message",
        "send": "Send without a note",
        "add_note": "Add a note",
        "dismiss": "Dismiss",
        "email": "To verify this member knows you, enter their email address.",
        "limit": "You've reached the weekly invitation limit.",
    },
    "fr": {
        "connect": "Se connecter",
        "connect_label": "Inviter {name} à rejoindre votre réseau",
        "pending": "En attente",
        "pending_label": "En attente, cliquer pour retirer l'invitation envoyée à {name}",
        "more": "Plus",
        "contact": "Coordonnées",
        "follow": "Suivre",
        "message": "Envoyer un message",
        "send": "Envoyer sans note",
        "add_note": "Ajouter une note",
        "dismiss": "Fermer",
        "email": "Pour vérifier que ce membre vous connaît, saisissez son adresse e-mail.",
        "limit": "Vous avez atteint la limite hebdomadaire d'invitations.",
    },
}

SCRIPT = """
const S = localStorage;
const push = (k) => S.setItem('clicks', JSON.stringify([...JSON.parse(S.getItem('clicks')||'[]'), k]));
const dlg = document.getElementById('dlg');
const PENDING = %(pending_html)s;
if (S.getItem('invited')) document.getElementById('actions').innerHTML = PENDING;
document.addEventListener('click', (e) => {
  const t = e.target.closest('a,button,[role=menuitem]');
  if (!t) return;
  if (t.tagName === 'A') e.preventDefault();
  const kind = t.dataset.kind || 'other';
  push(kind);
  if (kind === 'more') document.getElementById('menu').hidden = false;
  if (kind === 'connect') {
    if (%(modal)s === 'none') { S.setItem('invited', '1'); document.getElementById('actions').innerHTML = PENDING; }
    else if (%(modal)s !== 'silent') dlg.setAttribute('open', '');
  }
  if (kind === 'send') {
    dlg.removeAttribute('open');
    if (%(confirms)s) { S.setItem('invited', '1'); document.getElementById('actions').innerHTML = PENDING; }
  }
  if (kind === 'dismiss') dlg.removeAttribute('open');
}, true);
"""

SPY = """
<script>
document.addEventListener('click', (e) => {
  const t = e.target.closest('a,button');
  if (!t) return;
  e.preventDefault();
  const card = t.closest('section');
  const isHeader = card && !card.querySelector('section')
    && [...card.querySelectorAll('a')].some((a) => a.textContent.trim() === 'Contact info');
  const where = isHeader ? 'header' : 'other';
  const log = JSON.parse(localStorage.getItem('clicks') || '[]');
  log.push(where + ':' + (t.getAttribute('aria-label') || t.textContent.trim()));
  localStorage.setItem('clicks', JSON.stringify(log));
}, true);
</script>
"""


# Captures keep no style: elements hidden on the real page carry data-capture-hidden.
HIDE_CAPTURED = "<style>[data-capture-hidden] { display: none !important; }</style>"


def with_spy(html: str) -> str:
    """A real capture that records the clicks it receives and never navigates."""
    return html.replace("</body>", SPY + "</body>")


def profile_page(
    lang: str,
    kind: str,
    name: str = "Jean Test",
    public_id: str = "jean-test",
    modal: str = "note",
    confirms: bool = True,
    redirect_to: str = "",
) -> str:
    """kind: direct | menu | pending | connected | follow_only.

    modal: note (dialog with "Send without a note") | none (sent at once) | email | limit |
    silent (nothing happens). confirms: whether "Pending" shows once the invitation is sent.
    redirect_to: LinkedIn sent us to another profile (the address bar changes, not the content).
    """
    t = TEXTS[lang]
    label = t["connect_label"].format(name=name)
    pending = (
        f'<a data-kind="pending" href="/in/{public_id}/" '
        f'aria-label="{t["pending_label"].format(name=name)}">{t["pending"]}</a>'
    )
    connect = f'<a data-kind="connect" href="/in/{public_id}/" aria-label="{label}">{t["connect"]}</a>'
    message = f'<a data-kind="message" href="#">{t["message"]}</a>'
    follow = f'<button data-kind="follow" aria-label="{t["follow"]} {name}">{t["follow"]}</button>'
    actions = {
        "direct": message + connect,
        "menu": follow + message,
        "pending": pending + message,
        "connected": message,
        "follow_only": follow + message,
    }[kind]
    menu_item = ""
    if kind == "menu":
        menu_item = (
            f'<a role="menuitem" data-kind="connect" href="/in/{public_id}/" '
            f'aria-label="{label}">{t["connect"]}</a>'
        )
    other = TEXTS[lang]["connect_label"].format(name="Autre Personne")
    dialog_body = {
        "note": f'<a data-kind="note" href="#">{t["add_note"]}</a>'
        f'<button data-kind="send">{t["send"]}</button>',
        "email": f'<p>{t["email"]}</p><input type="email">',
        "limit": f'<p>{t["limit"]}</p>',
    }.get(modal, "")
    script = SCRIPT % {
        "pending_html": json.dumps(pending + message),
        "modal": json.dumps(modal),
        "confirms": "true" if confirms else "false",
    }
    if redirect_to:
        script += f"history.replaceState(null, '', '/in/{redirect_to}/');"
    return f"""<!DOCTYPE html>
<html lang="{lang}"><head><meta charset="utf-8"><title>{name} | LinkedIn</title></head><body>
<header><nav><ul><li><button data-kind="navmore" aria-label="{t["more"]}">{t["more"]}</button></li></ul></nav></header>
<div role="toolbar" aria-hidden="true">
  <a data-kind="decoy" href="/in/{public_id}/" aria-label="{label}">{t["connect"]}</a>
</div>
<main><section aria-label="Primary content">
  <section>
    <a href="/in/{public_id}/" aria-label="{name}"><h2>{name}</h2></a>
    <p><a href="/in/{public_id}/">{t["contact"]}</a></p>
    <button data-kind="more" id="more">{t["more"]}</button>
    <span id="actions">{actions}</span>
    <div hidden><a data-kind="decoy" href="/in/{public_id}/" aria-label="{label}">{t["connect"]}</a></div>
  </section>
</section>
<aside>
  <button data-kind="decoy" aria-label="{other}">{t["connect"]}</button>
  <button data-kind="decoy" aria-label="{other}">{t["connect"]}</button>
</aside></main>
<div role="menu" id="menu" hidden>{menu_item}</div>
<dialog id="dlg" aria-labelledby="h">
  <button data-kind="dismiss" aria-label="{t["dismiss"]}">x</button>
  <h2 id="h">{name}</h2>{dialog_body}
</dialog>
<script>{script}</script>
</body></html>"""


def clicks(page: Page) -> list[str]:
    return page.evaluate("JSON.parse(localStorage.getItem('clicks') || '[]')")
