# Architecture

## Vue d'ensemble

Un projet Django, une base SQLite, **deux processus** :

```
 Interface web (manage.py runserver)        Worker (manage.py run_worker)
 Django + htmx                              une seule action à la fois
        |                                          |
        |  lit, valide, crée des jobs              |  demande à `limits` si l'action est permise
        +----------------> SQLite <----------------+  puis appelle le handler du job
                                                   |
                                      Playwright, Chromium visible, profil persistant
```

Les deux processus ne communiquent que par la base.

## Du besoin aux recherches

```
texte libre -> critères (IA) -> relecture -> recherches LinkedIn (IA) -> relecture -> pipeline
```

L'IA comprend la cible et propose, l'utilisateur corrige. Sans clé API, les critères se remplissent à la main et l'outil crée une recherche par poste. Chaque recherche affiche son rendement (trouvés, qualifiés), ce qui permet à l'IA d'en proposer de meilleures.

## Pipeline

Deux parcours, au choix pour chaque campagne (`Campaign.flow`).

**`invite_first` (défaut)** : une seule visite par personne, qualification après acceptation.

```
search_page -> validation -> send_invite (lit le profil, contrôle gratuit, invite)
            -> check_acceptances -> qualify -> [check_company -> qualify]
```

**`qualify_first`** : pour une petite cible précise. Deux visites par personne invitée.

```
search_page -> visit_profile -> qualify -> [check_company -> qualify] -> validation -> send_invite
```

1. `search_page` lit une page de résultats et crée les leads. Un pré-tri sur la carte écarte les profils clairement hors cible.
2. La validation est humaine et par lot (`invite_mode=manual`, défaut) ou automatique (`auto`).
3. `send_invite` ouvre le profil. S'il n'a jamais été lu, il l'enregistre et applique `precheck` : les critères obligatoires gratuits, par règles, sans IA. Hors cible : pas d'invitation. Sinon, il invite sans note et vérifie que l'invitation est partie.
4. `qualify` donne un verdict complet, par règles ou par IA. Il se rejoue sans revisiter le profil.
5. `check_company` ne tourne que si le scénario a un critère d'entreprise et si le profil a passé les autres critères. Résultat gardé 90 jours par entreprise et par jeu de postes.

Le **statut** d'un lead dit où il en est. Son **verdict** dit s'il correspond à la cible. Les deux sont indépendants.

## Dossiers

```
config/                    settings et urls Django
openprospect/core/         modèles, migrations, contrats, services partagés
openprospect/limits/       plafonds, horaires, délais (logique pure)
openprospect/worker/       boucle, prise de job, reprise après crash
openprospect/linkedin/     navigateur, garde, sélecteurs, pages (profil, recherche, entreprise, invitation)
openprospect/search/       handlers de collecte et de vérification d'entreprise
openprospect/qualify/      règles, IA, handler de qualification
openprospect/llm/          client Anthropic et clé API
openprospect/invites/      handlers d'invitation et d'acceptation
openprospect/web/          vues, templates, assets
tests/<brique>/            tests de chaque brique
testdata/linkedin/         pages HTML anonymisées
data/                      (gitignoré) base, profil navigateur, captures
```

Les signatures entre briques sont dans `CONTRACTS.md`.

## Principes

- **Une action navigateur à la fois** par compte.
- **`limits` décide, le worker exécute.** Aucun handler ne connaît les plafonds. `send_invite` enregistre seulement l'action `invite` juste avant le clic.
- **Toute navigation passe par `browser.open()`**, qui appelle la garde. Aucun handler n'appelle `page.goto()`.
- **On lit la page visible.** Pas d'appel à l'API interne de LinkedIn.
- **Le LLM n'est appelé que par la brique `qualify`** (critères, recherches, verdict), jamais par un handler navigateur. On peut requalifier sans revisiter.
- **Les jobs sont en base** et survivent à un redémarrage.
- **Le navigateur s'ouvre quand il y a du travail** et se ferme après une période d'inactivité.

## Connexion LinkedIn

- **En local (v1)** : le worker ouvre un Chromium visible. L'utilisateur se connecte lui-même. Le profil persistant garde la session. L'outil ne lit ni ne stocke le mot de passe.
- **En Docker (brique 7)** : même flux, affiché par noVNC derrière l'authentification de l'application.

## Configuration

| Variable | Défaut | Rôle |
|---|---|---|
| `DATA_DIR` | `./data` | base, profil navigateur |
| `DRY_RUN` | `false` | `true` : tout sauf le clic final |
| `APP_SECRET` | requis | `SECRET_KEY` Django et chiffrement des secrets en base |
| `ANTHROPIC_API_KEY` | vide | requise pour comprendre le texte libre, proposer les recherches et le mode IA ; saisissable dans l'interface |
| `LLM_MODEL` | `claude-sonnet-5-5` | modèle utilisé pour tous ces usages |
| `TZ` | `Europe/Paris` | plages horaires |
