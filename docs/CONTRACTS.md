# Contrats entre briques

La brique 0 écrit ce fichier en code, avec de faux connecteurs. Les briques 1 à 6 s'y conforment. **Aucune brique ne change un contrat seule** : elle s'arrête et le signale.

## Types (`openprospect/core/contracts.py`)

```python
class BlockedError(Exception):
    """LinkedIn asks for a human. reason is a BlockReason."""
    def __init__(self, reason: BlockReason, detail: str = ""): ...

class SearchLimitReached(Exception):
    """Monthly commercial use limit. Not a sanction: only search jobs stop."""

class SkipLead(Exception):
    """This lead cannot be processed. Not a technical error."""

class BlockReason(StrEnum):
    CAPTCHA = "captcha"
    CHECKPOINT = "checkpoint"
    LOGGED_OUT = "logged_out"
    RESTRICTED = "restricted"
    INVITE_LIMIT = "invite_limit"
    REPEATED_ERRORS = "repeated_errors"
    PAGE_CHANGED = "page_changed"  # a page no longer reads as expected (brique 08)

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
| `check_company` | `openprospect.search.handlers.check_company` | oui | `profile_view` + `company_check` | 3 |
| `qualify` | `openprospect.qualify.handlers.qualify` | non | aucune | 4 |
| `send_invite` | `openprospect.invites.handlers.send_invite` | oui | `profile_view`, puis `invite` avant le clic | 6 |
| `check_acceptances` | `openprospect.invites.handlers.check_acceptances` | oui | `profile_view` | 6 |

`login` ignore l'état du compte et les horaires : c'est l'utilisateur qui agit. `qualify` ignore horaires et quotas.

Payloads : `search_page` `{"source_id": 1}` ; `check_company` `{"criterion_id": "c4"}` avec `lead_id` ; `qualify` utilise `lead_id` ; `check_acceptances` et `login` `{}`.

## Enchaînement

Un handler **retourne** les jobs suivants, le worker les crée. Seuls les services ci-dessous en créent directement.

| Handler | Retourne |
|---|---|
| `search_page` | `qualify_first` : un `visit_profile` par lead retenu. `invite_first` : rien par lead (il appelle `approve_lead` si `invite_mode=auto`). Dans les deux cas, la page suivante, ou la source suivante si celle-ci est finie |
| `visit_profile` | `qualify` |
| `qualify` | `check_company` pour le premier critère d'entreprise non vérifié, sinon rien (en `qualify_first`, il appelle `approve_lead` si qualifié et `invite_mode=auto`) |
| `check_company` | `qualify` |
| `check_acceptances` | un `qualify` par lead accepté dont le verdict est `none` |
| `send_invite`, `login` | rien |

## Limites (`openprospect/limits/api.py`, brique 1)

```python
def can_run(account: Account, kind: str, now: datetime) -> Decision
    # Decision(allowed: bool, reason: str, retry_at: datetime | None)
def record(account: Account, action: str, now: datetime) -> None   # une action d'ActionLog, pas un kind
def next_delay(account: Account, rng: random.Random) -> timedelta
def usage(account: Account, now: datetime) -> list[Usage]
    # Usage(name: str, used: int, limit: int, hard_max: int)
def monthly_usage(account: Account, now: datetime) -> MonthlyUsage
    # MonthlyUsage(searches: int, company_checks: int, warning_at, paused_until, resets_at)
def next_monthly_reset(now: datetime) -> datetime   # le 1er à minuit, America/Los_Angeles
def update_limits(account: Account, values: dict) -> None   # ValueError hors bornes
    # une valeur None supprime la clé (retour au défaut) ; les clés absentes sont conservées
```

Le worker appelle `record` **avant** le handler pour chaque action du registre, sauf `invite` : un crash compte l'action. `send_invite` appelle lui-même `record(account, "invite", now)` **juste avant le clic d'envoi**, car un profil refusé au contrôle ne doit pas consommer d'invitation. Rien n'est enregistré comme `invite` en `DRY_RUN`.

### Limite mensuelle de recherche

- `SearchLimitReached` : le worker appelle `pause_searches`. `can_run` refuse alors `search_page`, `check_company` et `visit_profile` jusqu'au 1er du mois suivant. **`send_invite`, `check_acceptances` et `qualify` continuent.** Pas de compte bloqué, pas de plafond réduit, pas d'essai compté. Reprise automatique à la date.
- Exception : levée pendant `send_invite` ou `check_acceptances`, elle est inattendue et vaut un blocage (`RESTRICTED`).
- Avertissement seul : `Browser.check()` appelle `mark_search_warning` et continue. `can_run` divise par deux les plafonds journaliers de `search_page` et `company_check` jusqu'à la remise à zéro.

## Contrôle de lecture (`openprospect/linkedin/readcheck.py`, brique 08)

```python
def seen(account: Account, element: str, ok: bool) -> None
    # ok : compteur à zéro. Sinon +1 ; au seuil, compteur à zéro puis BlockedError(PAGE_CHANGED)
def check_landing(page: Page, kind: str) -> None
    # après `open` : kind in profile | search | company | connections ; sinon PAGE_CHANGED tout de suite
```

- Éléments suivis : `profile_experience`, `profile_headline`, `search_page`, `connections`, `company_search`. Chacun a un seuil (3) et la capture à refaire, dans le tableau `ELEMENTS`.
- Compteur dans `Setting`, clé `read_misses:<account_id>:<element>`. À appeler hors de toute transaction.
- Chaque handler appelle `seen` avant d'enregistrer ce qu'il a lu. Le message d'alerte ne contient jamais de nom de personne.
- Un profil introuvable (`/404` ou texte connu) reste un `SkipLead`, pas un blocage.

## Services partagés (`openprospect/core/services.py`, brique 0)

```python
def enqueue(account, kind, lead=None, payload=None, run_after=None) -> Job  # pas de doublon pending/running
def start_campaign(campaign) -> None          # crée le search_page de la première source ; les suivantes passent dans l'ordre de `position`
def approve_lead(lead, by_human: bool) -> Invitation   # exclusions, double invitation, puis send_invite
    # relance une Invitation `failed` ou `dry_run` existante ; ne touche jamais à `sent`, `unconfirmed`, `accepted`
def approve_leads(leads) -> list[Invitation]           # validation humaine par lot
    # n'écrit aucun verdict : approuver une carte ne qualifie pas la personne
def reject_lead(lead, reason: str) -> None             # avant envoi : lead `skipped`, verdict inchangé
def set_verdict(lead, verdict: str, reason: str) -> None   # avis humain, Qualification `human`, statut inchangé
def delete_lead(lead) -> None                 # cascade + Exclusion
def is_excluded(public_id: str) -> bool
def already_invited(public_id: str) -> bool
def pause_account(account) -> None
def block_account(account, reason, detail) -> None     # alerte + blocked_at + reduced_until
def pause_searches(account, until) -> None    # limite mensuelle : recherches seules, avec alerte
def mark_search_warning(account) -> None      # une alerte par mois
def resume_account(account) -> None           # action humaine uniquement
def log_activity(account, message, level="info", lead=None) -> None
```

## Qualification et clé API (brique 4)

```python
# openprospect/qualify/api.py
def prescreen(card: SearchCard, spec: ScenarioSpec) -> bool   # SearchCard(full_name, headline, location, profile_url)
def precheck(profile: ProfileData, spec: ScenarioSpec) -> Precheck
    # Precheck(result: "met" | "not_met" | "unknown", reason: str)
    # critères obligatoires gratuits seulement : ni entreprise, ni `free`, ni IA
def create_version(scenario: Scenario, spec: dict, threshold: int) -> ScenarioVersion   # ValueError si invalide
def draft_spec(description: str) -> Draft      # IA. Draft(spec: dict, questions: list[str])
def default_searches(spec: ScenarioSpec) -> list[SearchQuery]   # sans IA : une recherche par poste
def suggest_searches(spec: ScenarioSpec, past: list[SearchYield]) -> list[SearchQuery]   # IA
    # SearchQuery(label, query, why) ; SearchYield(query, collected, invited, accepted, qualified)
def search_yields(campaign: Campaign) -> list[SearchYield]
def requalify_pending(campaign: Campaign) -> int   # bouton de l'interface (brique 5) : nombre de jobs créés
    # leads au verdict `none` dont la qualification a échoué (alerte IA ou job `failed`), sans doublon,
    # hors leads `skipped` et avis humains
def titles_key(criterion: Criterion) -> str   # CompanyCheck.titles_key, pour check_company (brique 3) et qualify
    # company_url du CompanyCheck : Lead.company_url, sinon profile.current_position.company_url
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
