# Contrats entre briques

La brique 0 écrit ce fichier en code, avec de faux connecteurs. Les briques 1 à 6 s'y conforment. **Aucune brique ne change un contrat seule** : elle s'arrête et le signale.

## Types (`openprospect/core/contracts.py`)

```python
class BlockedError(Exception):
    """LinkedIn asks for a human. reason is a BlockReason."""
    def __init__(self, reason: BlockReason, detail: str = ""): ...

class SkipLead(Exception):
    """This lead cannot be processed. Not a technical error."""

class BlockReason(StrEnum):
    CAPTCHA = "captcha"
    CHECKPOINT = "checkpoint"
    LOGGED_OUT = "logged_out"
    RESTRICTED = "restricted"
    INVITE_LIMIT = "invite_limit"
    SEARCH_LIMIT = "search_limit"
    REPEATED_ERRORS = "repeated_errors"

@dataclass(frozen=True)
class NewJob:
    kind: str
    lead_id: int | None = None
    payload: dict = field(default_factory=dict)

class Browser(Protocol):
    page: Page                          # Playwright page: read and click only, never goto()
    def open(self, url: str) -> None: ...    # navigate, human pause, guard
    def read(self) -> None: ...              # scroll and reading time
    def click(self, locator: Locator) -> None: ...  # human pause, click, guard
    def check(self) -> None: ...             # guard: raises BlockedError
    def close(self) -> None: ...

Handler = Callable[[Job, Browser | None], list[NewJob]]
```

Les schémas `ScenarioSpec` et `ProfileData` sont des dataclasses avec `from_dict` et `to_dict`, conformes à `DATA-MODEL.md`.

## Registre des jobs (`openprospect/core/registry.py`)

| `kind` | Handler | Navigateur | Actions comptées | Brique |
|---|---|---|---|---|
| `login` | `openprospect.linkedin.handlers.login` | oui | aucune | 2 |
| `visit_profile` | `openprospect.linkedin.handlers.visit_profile` | oui | `profile_view` | 2 |
| `search_page` | `openprospect.search.handlers.search_page` | oui | `search_page` | 3 |
| `check_company` | `openprospect.search.handlers.check_company` | oui | `profile_view` | 3 |
| `qualify` | `openprospect.qualify.handlers.qualify` | non | aucune | 4 |
| `send_invite` | `openprospect.invites.handlers.send_invite` | oui | `profile_view` + `invite` | 6 |
| `check_acceptances` | `openprospect.invites.handlers.check_acceptances` | oui | `search_page` | 6 |

`login` ignore l'état du compte et les horaires : c'est l'utilisateur qui agit. `qualify` ignore horaires et quotas.

Payloads : `search_page` `{"source_id": 1}` ; `check_company` `{"criterion_id": "c4"}` avec `lead_id` ; `qualify` utilise `lead_id` ; `check_acceptances` et `login` `{}`.

## Enchaînement

Un handler **retourne** les jobs suivants, le worker les crée. Seuls les services ci-dessous en créent directement.

| Handler | Retourne |
|---|---|
| `search_page` | un `visit_profile` par lead retenu au pré-tri, puis la page suivante, ou la source suivante si celle-ci est finie |
| `visit_profile` | `qualify` |
| `qualify` | `check_company` pour le premier critère d'entreprise non vérifié, sinon rien (il appelle `approve_lead` si qualifié et `invite_mode=auto`) |
| `check_company` | `qualify` |
| `send_invite`, `check_acceptances`, `login` | rien |

## Limites (`openprospect/limits/api.py`, brique 1)

```python
def can_run(account: Account, kind: str, now: datetime) -> Decision
    # Decision(allowed: bool, reason: str, retry_at: datetime | None)
def record(account: Account, kind: str, now: datetime) -> None
def next_delay(account: Account, rng: random.Random) -> timedelta
def usage(account: Account, now: datetime) -> list[Usage]
    # Usage(name: str, used: int, limit: int, hard_max: int)
def update_limits(account: Account, values: dict) -> None   # ValueError hors bornes
```

Le worker appelle `record` **avant** le handler : un crash compte l'action. En `DRY_RUN`, `send_invite` compte `profile_view` mais pas `invite`.

## Services partagés (`openprospect/core/services.py`, brique 0)

```python
def enqueue(account, kind, lead=None, payload=None, run_after=None) -> Job  # pas de doublon pending/running
def start_campaign(campaign) -> None          # crée le search_page de la première source ; les suivantes passent dans l'ordre de `position`
def approve_lead(lead, by_human: bool) -> Invitation   # exclusions, double invitation, puis send_invite
def reject_lead(lead, reason: str) -> None
def delete_lead(lead) -> None                 # cascade + Exclusion
def is_excluded(public_id: str) -> bool
def already_invited(public_id: str) -> bool
def pause_account(account) -> None
def block_account(account, reason, detail) -> None     # alerte + blocked_at + reduced_until
def resume_account(account) -> None           # action humaine uniquement
def log_activity(account, message, level="info", lead=None) -> None
```

## Qualification et clé API (brique 4)

```python
# openprospect/qualify/api.py
def prescreen(card: SearchCard, spec: ScenarioSpec) -> bool   # SearchCard(full_name, headline, location, profile_url)
def create_version(scenario: Scenario, spec: dict, threshold: int) -> ScenarioVersion   # ValueError si invalide
def draft_spec(description: str) -> Draft      # IA. Draft(spec: dict, questions: list[str])
def default_searches(spec: ScenarioSpec) -> list[SearchQuery]   # sans IA : une recherche par poste
def suggest_searches(spec: ScenarioSpec, past: list[SearchYield]) -> list[SearchQuery]   # IA
    # SearchQuery(label, query, why) ; SearchYield(query, collected, visited, qualified)
def search_yields(campaign: Campaign) -> list[SearchYield]
# openprospect/llm/api.py
def has_api_key() -> bool
def set_api_key(value: str) -> None
```

## Recherche (`openprospect/search/api.py`, brique 3)

```python
def build_search_url(query: str) -> str                  # requête texte vers URL « Personnes »
def validate_search_url(url: str) -> str                 # URL nettoyée, ValueError si ce n'est pas une recherche « Personnes »
```

## Sélecteurs (`openprospect/linkedin/selectors.py`)

Un seul fichier, une section par page : `GUARD` et `PROFILE` (brique 2), `SEARCH` et `COMPANY` (brique 3), `INVITE` et `CONNECTIONS` (brique 6). Chaque brique ne modifie que ses sections. Chaque sélecteur gère l'interface **en français et en anglais**.

## Tests

`tests/conftest.py` (brique 0) fournit :
- `fake_browser` : un vrai Chromium hors ligne. `open(url)` charge le fichier de `testdata/linkedin/` associé à l'URL. Toute requête réseau est bloquée.
- des fabriques : `make_account`, `make_campaign`, `make_lead`.
- `DRY_RUN=true` forcé.
