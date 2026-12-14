# Brique 00 : socle

**Objectif** : un projet Django qui démarre, avec tous les modèles, les contrats et des faux connecteurs. Les briques 01 à 06 peuvent ensuite avancer sans se gêner.

**Prérequis** : dépôt Git initialisé, Python 3.12.

**À lire** : `docs/ARCHITECTURE.md`, `docs/DATA-MODEL.md`, `docs/CONTRACTS.md`, `docs/SAFETY-LIMITS.md`.

**Fichiers autorisés** : tout le code, `pyproject.toml`, `.gitignore`, `.claude/settings.json` (remplacer les permissions Go et make par pytest et ruff), `.github/workflows/ci.yml`.

## Étapes

- [x] **1. Projet.** `pyproject.toml` : `django>=5.2,<6`, `playwright`, `anthropic`, `cryptography` ; extra `dev` : `pytest`, `pytest-django`, `ruff`. `.gitignore` : ajouter `.venv/`, `__pycache__/`, `*.egg-info/`, retirer les lignes Go.
- [x] **2. Settings.** Variables de `ARCHITECTURE.md`, lues dans l'environnement et `.env` (petit lecteur maison, pas de dépendance). Erreur claire si `APP_SECRET` manque. SQLite : WAL, `busy_timeout`, `transaction_mode=IMMEDIATE`. `USE_TZ=True`.
- [x] **3. Modèles.** Tous ceux de `DATA-MODEL.md`, avec contraintes d'unicité, cascades, migration initiale et admin Django.
- [x] **4. Contrats.** `core/contracts.py`, `core/registry.py`, `core/services.py` (implémentation réelle et testée).
- [x] **5. Stubs.** Chaque fonction des briques 01 à 06 existe à son chemin définitif et lève `NotImplementedError`. Exceptions, pour que l'interface puisse avancer : `limits.usage` et `limits.monthly_usage` renvoient des valeurs fictives, `build_search_url` une URL simple, `default_searches` une recherche par poste, `create_version` enregistre sans valider, `has_api_key` renvoie `False`.
- [x] **6. Logs.** Filtre qui masque `li_at`, `JSESSIONID`, `sk-ant-` et les en-têtes de cookie, appliqué à tous les handlers de log.
- [x] **7. `selectors.py`** : sections vides et commentées, selon `CONTRACTS.md`.
- [x] **8. `manage.py capture_page <nom>`.** Chromium visible et persistant (`DATA_DIR/browser/default`). L'utilisateur navigue à la main, puis valide au terminal. Anonymisation avant toute écriture dans `testdata/linkedin/<nom>.html` :
  - supprimer `script`, `code`, commentaires, `iframe`, champs cachés, images et toute URL externe ;
  - remplacer les identifiants `/in/<slug>` et `/company/<slug>`, les `urn:li:` et les noms par des valeurs fictives stables, y compris dans `aria-label`, `title` et `alt` ;
  - remplacer les autres textes par des textes fictifs, sauf les libellés d'interface d'une liste blanche FR et EN ;
  - garder intacts balises, classes, rôles et attributs `data-*` sans donnée personnelle ;
  - demander au terminal les noms à remplacer, et afficher le rappel « relire avant de commiter ».
- [x] **9. `tests/conftest.py`** : `fake_browser`, fabriques, `DRY_RUN` forcé (voir `CONTRACTS.md`). Avec `DJANGO_ALLOW_ASYNC_UNSAFE` (leçon L-005).
- [x] **10. `manage.py seed`** : un compte, deux scénarios très différents (dont un sans critère d'entreprise), une campagne par scénario (une `invite_first`, une `qualify_first`) avec plusieurs recherches, 50 leads fictifs couvrant tous les statuts et tous les verdicts.
- [x] **11. CI** : ruff et pytest, avec Chromium installé.

## Mise à jour du 2026-12-14 (ADR-013 et ADR-014)

À appliquer si la brique a démarré avant ces décisions. `docs/DATA-MODEL.md` et `docs/CONTRACTS.md` font foi. La migration initiale n'étant pas fusionnée, la **régénérer** au lieu d'en ajouter une.

- [x] `Account` : `search_warning_at`, `search_paused_until`.
- [x] `Campaign.flow` : `invite_first` (défaut), `qualify_first`.
- [x] `Lead.verdict` : `none` (défaut), `qualified`, `unsure`, `rejected`. `Lead.status` : retirer `qualified`, `unsure` et `rejected`, ajouter `evaluated`.
- [x] `ActionLog.action` : `company_check`.
- [x] `contracts.py` : `SearchLimitReached`, `Precheck`, `MonthlyUsage` ; retirer `BlockReason.SEARCH_LIMIT` ; `SearchYield(query, collected, invited, accepted, qualified)`.
- [x] `registry.py` : `check_company` compte `profile_view` et `company_check` ; `check_acceptances` compte `profile_view`.
- [x] `services.py` : `approve_leads`, `set_verdict`, `pause_searches`, `mark_search_warning`. `approve_lead` suit le tableau de `DATA-MODEL.md` et **n'écrit plus de verdict**. `reject_lead` met le lead en `skipped`.
- [x] Stubs : `limits.record(account, action, now)`, `limits.monthly_usage` (fictif), `limits.next_monthly_reset`, `qualify.precheck`.
- [x] `seed` : une campagne par parcours, tous les statuts et tous les verdicts.

## Tests obligatoires

- `approve_lead` : chaque case du tableau de `DATA-MODEL.md`, et le verdict reste `none` en `invite_first`.

- `approve_lead` refuse une personne exclue ou déjà invitée dans une autre campagne.
- `delete_lead` efface tout et crée l'exclusion ; le nom n'y figure pas.
- `approve_leads` sur un lot contenant une personne exclue : les autres sont validées, elle est signalée.
- `pause_searches` ne change ni `status`, ni `reduced_until` du compte.
- `enqueue` ne crée pas de doublon.
- `block_account` fixe `reduced_until` à 7 jours ; `resume_account` ne l'efface pas.
- Aucun log ne contient un secret masqué.
- Anonymisation d'une page inventée contenant nom, slug, URN, photo et JSON embarqué : aucune de ces valeurs ne reste.
- Chaque entrée du registre pointe vers une fonction qui existe.

## Interdits

Aucune logique des briques 01 à 06. Aucun accès à LinkedIn pendant les tests.

## Terminé quand

`migrate`, `seed` et `runserver` fonctionnent sur une base vide, l'admin affiche les données, tests et ruff passent.
