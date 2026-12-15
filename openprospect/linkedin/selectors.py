"""Every LinkedIn selector lives here (lesson L-001).

Prefer ARIA roles and visible text over generated classes. Each selector handles both the
French and the English interface. A brick only edits its own sections.
"""

# GUARD (brick 02): captcha, checkpoint, logged out, restriction, limits.

# PROFILE (brick 02): header, about, experiences, connection state.

# SEARCH (brick 03): result cards, empty state, pagination.

# COMPANY (brick 03): "People" tab, member cards, member count, empty state.

# INVITE (brick 06): connect button, "More" menu, dialog, pending state.
# Names are case-insensitive regular expressions matched against the accessible name
# (aria-label first, then visible text). Only the profile header may be clicked.
# The profile top card, not the suggestions, the sticky bar (aria-hidden toolbar) or the
# copy of the card that is hidden by CSS.
INVITE_HEADER = "[data-view-name='profile-top-card']"
INVITE_CONNECT = (
    r"^(?:connect|se connecter"
    r"|invite .+ to connect"
    r"|invit(?:er|ez) .+ à rejoindre votre réseau)$"
)
INVITE_LABEL_NAME = (  # the person's name inside the connect button label
    r"^(?:invite (?P<en>.+) to connect|invit(?:er|ez) (?P<fr>.+) à rejoindre votre réseau)$"
)
INVITE_PENDING = r"^(?:pending|en attente)(?:$|[,\s])"
INVITE_MORE = r"^(?:more|plus)(?: actions| d.actions)?$"
INVITE_FOLLOW = r"^(?:follow|suivre)(?:$|\s)"
INVITE_MESSAGE = r"^(?:message|envoyer un message)(?:$|\s)"
INVITE_MENU = "[role='menu']"
INVITE_DIALOG = "dialog[open], [role='dialog'], [role='alertdialog']"
INVITE_SEND_WITHOUT_NOTE = r"^(?:send without a note|send without note|envoyer sans note)$"
INVITE_DISMISS = r"^(?:dismiss|close|fermer|ignorer)$"
# LinkedIn asks for the person's email: it cannot be invited from here.
INVITE_EMAIL_FIELD = "input[type='email'], input[name*='email' i]"
INVITE_EMAIL_TEXT = r"email address|adresse e-?mail"
# Weekly invitation limit message, shown in a dialog or an alert. Wording not captured.
INVITE_ALERTS = INVITE_DIALOG + ", [role='alert']"
INVITE_LIMIT_TEXT = (
    r"weekly invitation limit|reached the (?:weekly )?(?:invitation|connection request) limit"
    r"|limite (?:hebdomadaire )?d.invitations"
)

# CONNECTIONS (brick 06): recent connections list.
CONNECTIONS_URL = "https://www.linkedin.com/mynetwork/invite-connect/connections/"
CONNECTIONS_LIST = "main"
CONNECTIONS_PROFILE_LINK = "a[href*='/in/']"
