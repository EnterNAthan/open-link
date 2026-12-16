# Plan de la v1

Objectif : décrire n'importe quelle cible, obtenir les bonnes recherches LinkedIn, inviter les bons profils, qualifier ceux qui acceptent.

Chaque brique a son plan et sa session. Une brique est cochée ici quand elle est fusionnée et que les tests passent sur la branche principale.

## Briques

| Fait | Brique | Dépend de | Branche |
|---|---|---|---|
| [x] | [00 Socle](00-foundation.md) | rien | `feat/00-foundation` |
| [x] | **Captures LinkedIn** (Nathan, voir plus bas) | 00 | aucune |
| [x] | [01 Limites et worker](01-limits-worker.md) | 00 | `feat/01-limits-worker` |
| [x] | [02 Navigateur et profil](02-browser-profile.md) | 00, captures | `feat/02-browser-profile` |
| [x] | [03 Recherche et entreprise](03-search-company.md) | 00, captures | `feat/03-search-company` |
| [x] | [04 Scénario et qualification](04-scenario-qualify.md) | 00 | `feat/04-scenario-qualify` |
| [x] | [05 Interface](05-web-ui.md) | 00 | `feat/05-web-ui` |
| [x] | [06 Invitations](06-invites.md) | 00, captures | `feat/06-invites` |
| [x] | [08 Contrôle de lecture](08-read-check.md) | 00 à 06 | `feat/08-read-check` |
| [ ] | [07 Intégration et livraison](07-integration-delivery.md) | toutes | `feat/07-integration` |

Ordre : **00 seule**, puis les captures, puis **01 à 06 en parallèle**, puis **08 seule**, puis **07 seule**. 01, 04 et 05 peuvent démarrer sans attendre les captures.

## Lancer une brique

Les commandes Git sont lancées par Nathan :

```bash
git worktree add ../open-link-01 -b feat/01-limits-worker
cd ../open-link-01
claude --model sonnet --effort medium
```

Puis, dans la session : `/next-task 01`. Chaque worktree a son propre `.venv` et son propre `data/`.

## Captures LinkedIn (après la brique 00)

Les agents n'ont pas accès à LinkedIn. Sans vraies pages, ils inventeraient les sélecteurs. `python manage.py capture_page <nom>` ouvre un navigateur : on se connecte, on affiche la page à la main, on valide dans le terminal. La commande enregistre une version anonymisée, **à relire avant de la commiter**.

| Nom | Page à afficher |
|---|---|
| `profile_connect` | profil avec bouton « Se connecter » visible |
| `profile_more` | profil où « Se connecter » est dans le menu « Plus », menu ouvert |
| `profile_pending` | profil déjà invité, en attente |
| `profile_connected` | relation de premier niveau |
| `invite_modal` | fenêtre ouverte après « Se connecter », sans envoyer |
| `search_results` | recherche « Personnes », page 1 |
| `search_empty` | recherche sans résultat |
| `company_found` | recherche « devops » lancée depuis l'onglet « Personnes » d'une entreprise (LinkedIn renvoie vers la recherche filtrée sur elle), avec résultats |
| `company_none` | même page, sans résultat |
| `connections` | liste de mes relations |
| `company_people` | onglet « Personnes » d'une entreprise, avant toute recherche |

CAPTCHA, vérification et restriction ne se provoquent pas : les tests utilisent des pages simulées.

## Compte rendu attendu de chaque agent

```
Changements : <fichiers + intention>
Tests       : <commande + résultat réel>
Non couvert : <ce qui n'a pas été traité>
Risque      : <ce qui pourrait casser>
Leçons      : <à ajouter à lessons.md, ou aucune>
Commit      : <message prêt à copier>
```

## Idées v2

- Sources : CSV, BetterContact, Apollo, auteurs et commentateurs de posts LinkedIn.
- Brief par profil et premier message après acceptation.
- Helm chart et template Coolify.

## Journal

- 2026-12-16 | 08 | commitée, 820 tests verts ; reste à fusionner dans main
- 2026-12-15 | 02, 03, 06 | fusionnées, 777 tests verts ; ajout de la brique 08, à faire avant la 07
- 2026-12-14 | cadrage | création du CLAUDE.md, des docs de cadrage et du plan
- 2026-12-14 | cadrage | parcours « inviter d'abord » par défaut, limite mensuelle de recherche traitée à part
- 2026-12-14 | cadrage | scénario configurable par critères, recherches proposées par l'IA, 80 visites par jour
- 2026-12-14 | cadrage | passage à Python et Django, découpage en 8 briques, contrats entre briques
