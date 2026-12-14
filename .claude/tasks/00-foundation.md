# Brique 00 : socle

**Objectif** : un projet Django qui démarre, avec tous les modèles, les contrats et des faux connecteurs. Les briques 01 à 06 peuvent ensuite avancer sans se gêner.

**Prérequis** : dépôt Git initialisé, Python 3.12.

**À lire** : `docs/ARCHITECTURE.md`, `docs/DATA-MODEL.md`, `docs/CONTRACTS.md`, `docs/SAFETY-LIMITS.md`.

**Fichiers autorisés** : tout le code, `pyproject.toml`, `.gitignore`, `.claude/settings.json` (remplacer les permissions Go et make par pytest et ruff), `.github/workflows/ci.yml`.

## Étapes

- [ ] **1. Projet.** `pyproject.toml` : `django>=5.2,<6`, `playwright`, `anthropic`, `cryptography` ; extra `dev` : `pytest`, `pytest-django`, `ruff`. `.gitignore` : ajouter `.venv/`, `__pycache__/`, `*.egg-info/`, retirer les lignes Go.
- [ ] **2. Settings.** Variables de `ARCHITECTURE.md`, lues dans l'environnement et `.env` (petit lecteur maison, pas de dépendance). Erreur claire si `APP_SECRET` manque. SQLite : WAL, `busy_timeout`, `transaction_mode=IMMEDIATE`. `USE_TZ=True`.
- [ ] **3. Modèles.** Tous ceux de `DATA-MODEL.md`, avec contraintes d'unicité, cascades, migration initiale et admin Django.
- [ ] **4. Contrats.** `core/contracts.py`, `core/registry.py`, `core/services.py` (implémentation réelle et testée).
- [ ] **5. Stubs.** Chaque fonction des briques 01 à 06 existe à son chemin définitif et lève `NotImplementedError`. Exceptions, pour que l'interface puisse avancer : `limits.usage` renvoie des valeurs fictives, `build_search_url` une URL simple, `default_searches` une recherche par poste, `create_version` enregistre sans valider, `has_api_key` renvoie `False`.
- [ ] **6. Logs.** Filtre qui masque `li_at`, `JSESSIONID`, `sk-ant-` et les en-têtes de cookie, appliqué à tous les handlers de log.
- [ ] **7. `selectors.py`** : sections vides et commentées, selon `CONTRACTS.md`.
- [ ] **8. `manage.py capture_page <nom>`.** Chromium visible et persistant (`DATA_DIR/browser/default`). L'utilisateur navigue à la main, puis valide au terminal. Anonymisation avant toute écriture dans `testdata/linkedin/<nom>.html` :
  - supprimer `script`, `code`, commentaires, `iframe`, champs cachés, images et toute URL externe ;
  - remplacer les identifiants `/in/<slug>` et `/company/<slug>`, les `urn:li:` et les noms par des valeurs fictives stables, y compris dans `aria-label`, `title` et `alt` ;
  - remplacer les autres textes par des textes fictifs, sauf les libellés d'interface d'une liste blanche FR et EN ;
  - garder intacts balises, classes, rôles et attributs `data-*` sans donnée personnelle ;
  - demander au terminal les noms à remplacer, et afficher le rappel « relire avant de commiter ».
- [ ] **9. `tests/conftest.py`** : `fake_browser`, fabriques, `DRY_RUN` forcé (voir `CONTRACTS.md`). Avec `DJANGO_ALLOW_ASYNC_UNSAFE` (leçon L-005).
- [ ] **10. `manage.py seed`** : un compte, deux scénarios très différents (dont un sans critère d'entreprise), une campagne par scénario avec plusieurs recherches, 50 leads fictifs dans tous les statuts.
- [ ] **11. CI** : ruff et pytest, avec Chromium installé.

## Tests obligatoires

- `approve_lead` refuse une personne exclue ou déjà invitée dans une autre campagne.
- `delete_lead` efface tout et crée l'exclusion ; le nom n'y figure pas.
- `enqueue` ne crée pas de doublon.
- `block_account` fixe `reduced_until` à 7 jours ; `resume_account` ne l'efface pas.
- Aucun log ne contient un secret masqué.
- Anonymisation d'une page inventée contenant nom, slug, URN, photo et JSON embarqué : aucune de ces valeurs ne reste.
- Chaque entrée du registre pointe vers une fonction qui existe.

## Interdits

Aucune logique des briques 01 à 06. Aucun accès à LinkedIn pendant les tests.

## Terminé quand

`migrate`, `seed` et `runserver` fonctionnent sur une base vide, l'admin affiche les données, tests et ruff passent.
