"""Every LinkedIn selector lives here (lesson L-001).

Prefer ARIA roles and visible text over generated classes. Each selector handles both the
French and the English interface. A brick only edits its own sections.
"""

# GUARD (brick 02): captcha, checkpoint, logged out, restriction, limits.
#
# Pages that ask for a human are small standalone pages. Texts are therefore read in titles,
# headings, alerts and open dialogs only, never in the body: a profile summary that says
# "captcha" is not a block. Phrases come from LinkedIn's public help pages, not from captures
# (a block cannot be provoked): refine them when a real one shows up.
GUARD_HOSTS = ("linkedin.com",)
GUARD_URL_CHECKPOINT = "/checkpoint/"
GUARD_URL_LOGGED_OUT = ("/login", "/uas/login", "/authwall", "/signup", "/uas/request-password")
GUARD_LOGIN_FORM = 'input[type="password"]'
GUARD_CAPTCHA_ELEMENT = 'iframe[src*="captcha" i], [id*="captcha" i], [class*="captcha" i]'
GUARD_TEXT_AREAS = (
    "h1, h2, h3, [role='alert'], [role='alertdialog'], dialog[open], [aria-modal='true']"
)

GUARD_TEXT_CAPTCHA = (
    r"captcha",
    r"security verification",
    r"quick security check",
    r"not a robot",
    r"v[ée]rification de s[ée]curit[ée]",
    r"v[ée]rification rapide",
    r"pas un robot",
)
GUARD_TEXT_CHECKPOINT = (
    r"verification code",
    r"confirm (that )?it.s you",
    r"unusual activity",
    r"code de v[ée]rification",
    r"confirmez que c.est bien vous",
    r"activit[ée] inhabituelle",
)
GUARD_TEXT_RESTRICTED = (
    r"account (has been|is|was) (temporarily )?(restricted|suspended)",
    r"account (has been )?(temporarily )?restricted",
    r"compte a [ée]t[ée] (temporairement )?(restreint|suspendu)",
    r"compte (est )?(temporairement )?(restreint|suspendu)",
    r"restriction (on|of) your account",
)
GUARD_TEXT_INVITE_LIMIT = (
    r"weekly invitation limit",
    r"reached the (weekly )?(invitation|connection request) limit",
    r"limite hebdomadaire d.invitations",
    r"limite d.invitations",
)
GUARD_TEXT_LOGGED_OUT = (
    r"session (has )?expired",
    r"session a expir[ée]",
    r"log ?in again",
    r"reconnectez-vous",
)
# Monthly commercial use limit. Reached: search jobs stop. Warning: carry on, slower.
GUARD_TEXT_SEARCH_LIMIT = (
    r"commercial use limit.{0,80}(reached|hit)",
    r"(reached|hit).{0,80}commercial use limit",
    r"reached the monthly limit",
    r"limite d.utilisation commerciale.{0,80}atteinte",
    r"atteint la limite mensuelle",
    r"limite mensuelle.{0,40}atteinte",
)
GUARD_TEXT_SEARCH_WARNING = (
    r"approaching.{0,60}(commercial use limit|monthly limit)",
    r"(approche|proche).{0,60}limite (d.utilisation commerciale|mensuelle)",
    r"vous approchez de la limite",
)

# PROFILE (brick 02): header, about, experiences, connection state.
PROFILE_PATH = "/in/"
PROFILE_TOP_CARD = '[data-view-name="profile-top-card"]'
PROFILE_NAME = "h2, h1"
PROFILE_PARAGRAPH = "p"
PROFILE_SEPARATOR = "hr"
PROFILE_LINK = "a"
PROFILE_CONTACT_INFO = r"^(contact info|coordonn[ée]es|infos? de contact)$"
PROFILE_DEGREE = r"^[·•\s]*(1st|2nd|3rd\+?|1er|2e|3e\+?)\b"
PROFILE_DEGREE_CONNECTED = r"^[·•\s]*(1st|1er)\b"
PROFILE_ACTIONS = (
    '[data-view-name="relationship-building-button"] a, '
    '[data-view-name="relationship-building-button"] button'
)
PROFILE_PENDING = r"^(pending|en attente)\b"
PROFILE_CONNECT = r"^(connect|se connecter)$"
PROFILE_ABOUT = '[data-view-name="profile-card-about"] [data-testid="expandable-text-box"]'
PROFILE_EXPANDER = "button"
PROFILE_EXPERIENCE = '[data-view-name="profile-card-experience"]'
PROFILE_COMPANY_LINK = 'a[href*="/company/"]'
PROFILE_NOT_FOUND_URL = "/404"
PROFILE_NOT_FOUND_TEXT = (
    r"this page doesn.t exist",
    r"page not found",
    r"profile not found",
    r"cette page n.existe pas",
    r"page introuvable",
    r"profil introuvable",
)
# Dates of an experience: a year, or a word saying it is not over.
PROFILE_PERIOD = r"\b(19|20)\d{2}\b|\b(present|aujourd.hui|pr[ée]sent|actuellement|current)\b"
PROFILE_PERIOD_ONGOING = r"\b(present|aujourd.hui|pr[ée]sent|actuellement|current)\b"

# SEARCH (brick 03): result cards, empty state. Pagination goes through the URL (page=N).
# The company "People" search shows the same cards, so COMPANY reuses these.
SEARCH_CARD = '[data-view-name="people-search-result"]'
SEARCH_CARD_NAME_LINK = 'a[data-view-name="search-result-lockup-title"]'
SEARCH_EMPTY_TITLE = "main h2"
SEARCH_EMPTY_TEXT = r"no results|aucun r[ée]sultat"
# Names LinkedIn shows when it hides a person: such a card has no profile to open.
SEARCH_ANONYMOUS_NAME = r"linkedin member|utilisateur linkedin|membre linkedin"

# COMPANY (brick 03): "People" tab, member count. The empty state is SEARCH_EMPTY_TITLE.
# Text of the heading, e.g. "2,721 associated members": only its leading number is read.
COMPANY_MEMBER_COUNT = '[data-view-name="all-people-section"] h2'
# Accessible name of the "Search associated members by keyword" box (a textbox).
COMPANY_MEMBER_SEARCH_NAME = r"associated members|membres associ[ée]s"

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
