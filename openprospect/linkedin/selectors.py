"""Every LinkedIn selector lives here (lesson L-001).

Prefer ARIA roles and visible text over generated classes. Each selector handles both the
French and the English interface. A brick only edits its own sections.
"""

# GUARD (brick 02): captcha, checkpoint, logged out, restriction, limits.

# PROFILE (brick 02): header, about, experiences, connection state.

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

# CONNECTIONS (brick 06): recent connections list.
