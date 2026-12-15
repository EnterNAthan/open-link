# Brique 02 : navigateur et profil

**Objectif** : ouvrir Chromium, laisser l'utilisateur se connecter, détecter tout blocage, lire un profil.

**Prérequis** : brique 00 fusionnée ; captures `profile_*` dans `testdata/linkedin/`. Sans elles, faire les étapes 1 à 4 et s'arrêter.

**À lire** : `docs/SAFETY-LIMITS.md` (sections 3, 4 et 7), `docs/CONTRACTS.md`, leçons L-001, L-002, L-005.

**Fichiers autorisés** : `openprospect/linkedin/{browser,guard,human,handlers,profile,urls}.py`, sections `GUARD` et `PROFILE` de `selectors.py`, `tests/linkedin/`, `testdata/linkedin/guard_*.html`.

## Étapes

- [x] **1. `browser.py`** : implémente le protocole `Browser`. `launch_persistent_context`, `headless=False`, configuration standard de Playwright. Timeouts explicites. Message clair si le profil est déjà utilisé par un autre processus.
- [x] **2. `human.py`** : pauses avant clic, défilement par paliers irréguliers, temps de lecture de 8 à 25 s selon la longueur de la page. `rng` et `sleep` injectés pour que les tests soient instantanés.
- [x] **3. `guard.py`** : appelée après chaque navigation et chaque clic. Détecte chaque `BlockReason`, par l'URL (`/checkpoint/`, `/login`, `/authwall`) puis par le texte visible FR et EN. Elle ne clique jamais. Limite mensuelle de recherche : `SearchLimitReached`. Simple avertissement d'approche : `mark_search_warning`, sans interrompre. Éviter les faux positifs : le mot « captcha » dans le résumé d'un profil n'est pas un blocage.
- [x] **4. Handler `login`** : ouvre LinkedIn, attend jusqu'à 10 min que l'utilisateur atteigne son fil, passe le compte en `connected`. Ne lit aucun champ du formulaire. Sert aussi à résoudre un blocage à la main : dans ce cas, le compte reste `blocked` jusqu'au clic « Reprendre ».
- [x] **5. `profile.py`** : `parse_profile(page) -> ProfileData`. Rôles ARIA et texte visible d'abord, classes générées en dernier recours. Champ absent : chaîne vide. Nom introuvable : erreur, car la page n'est pas celle attendue.
- [x] **6. Handler `visit_profile`** (parcours `qualify_first` seulement) : ouvre, lit, extrait, enregistre le lead en `extracted`, retourne `qualify`. Profil 404 : `SkipLead`. Déjà en relation ou invitation en attente : `SkipLead`. Redirection vers un autre identifiant : mettre à jour `public_id`, ou `SkipLead` si le doublon existe.

## Tests obligatoires

- Chaque `BlockReason`, la limite mensuelle et son avertissement sur des pages simulées, FR et EN ; aucun blocage sur les captures normales.
- Extraction de chaque capture `profile_*`, dont l'état de relation.
- `login` expire proprement et ne lit jamais le champ mot de passe.

## Interdits

`playwright-stealth`, empreinte modifiée, faux user-agent, proxy, résolution de CAPTCHA. API interne de LinkedIn. Tout accès à LinkedIn par l'agent.

## Terminé quand

Tests et ruff passent. Le compte rendu donne à Nathan la procédure exacte pour essayer la connexion et un profil réel.
