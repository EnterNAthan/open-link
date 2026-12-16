# Brique 08 : contrôle de lecture

**Objectif** : quand LinkedIn change une page, l'outil s'arrête et dit laquelle, au lieu de continuer avec des données vides.

**Prérequis** : briques 00 à 06 fusionnées. À faire **avant la 07**, donc avant le premier essai réel.

**À lire** : `docs/SAFETY-LIMITS.md` (section 4), `docs/CONTRACTS.md`, leçons L-001 à L-003.

**Fichiers autorisés** : `openprospect/linkedin/{readcheck,handlers}.py`, `openprospect/search/{handlers,parse}.py`, `openprospect/invites/handlers.py`, `openprospect/core/contracts.py` (une valeur de `BlockReason`) et sa migration, `openprospect/web/labels.py`, `docs/CONTRACTS.md`, `docs/SAFETY-LIMITS.md`, les tests correspondants.

## Ce qui manque aujourd'hui

Les pages franchement cassées lèvent déjà une erreur. Ces cas passent inaperçus :

| Cas | Effet actuel |
|---|---|
| Expériences ou titre du profil introuvables | profil enregistré presque vide, qualification faussée |
| Cartes de recherche présentes, mais aucun nom lisible | l'outil passe à la page suivante, sans fin, et consomme le quota |
| Aucun lien dans la page des relations | « personne n'a accepté » |
| Champ de recherche ou redirection d'entreprise absents | `unknown` gardé 90 jours |
| Fenêtre inattendue par-dessus le profil | aucune vérification avant le clic |

## Principe

Un élément absent une fois est normal : un profil peut n'avoir aucune expérience. **Absent plusieurs fois de suite**, c'est la page qui a changé. Une lecture réussie remet le compteur à zéro.

```python
# openprospect/linkedin/readcheck.py
def seen(account, element: str, ok: bool) -> None
    # ok : compteur à zéro. Sinon +1 ; au seuil, compteur à zéro puis
    # BlockedError(BlockReason.PAGE_CHANGED, message)
```

- Un seul tableau dans ce fichier : élément, nom en français, capture à refaire, seuil.
- Compteur dans `Setting`, clé `read_misses:<account_id>:<element>`. Aucun nouveau modèle.
- Appeler `seen` **hors de toute transaction** : sinon l'exception annule le compteur.
- Message type : « Expériences illisibles sur 3 profils de suite. LinkedIn a peut-être changé cette page. Capture à refaire : `profile_connect`. » Jamais de nom de personne.

| Élément | Raté quand | Seuil | Capture |
|---|---|---|---|
| `profile_experience` | aucune expérience lue | 3 | `profile_connect` |
| `profile_headline` | titre du profil vide | 3 | `profile_connect` |
| `search_page` | page de recherche illisible | 3 | `search_results` |
| `connections` | aucun lien de profil | 3 | `connections` |
| `company_search` | champ absent, pas de redirection, filtre absent ou résultats illisibles | 3 | `company_people` |

## Étapes

- [ ] **1. `BlockReason.PAGE_CHANGED = "page_changed"`**, son libellé dans `labels.py`, et la migration créée par `makemigrations` (choix du champ `block_reason` seulement, aucune donnée touchée). Le bandeau affiche déjà le détail de l'alerte. Le worker sait déjà traiter `BlockedError` : ne pas le modifier.
- [ ] **2. `readcheck.py`** avec ses tests.
- [ ] **3. Profil**, dans `visit_profile` et `send_invite` : appeler `seen` juste après `parse_profile`, **avant** d'enregistrer le profil, d'appliquer `precheck` et de cliquer. `parse_profile` reste sans accès à la base.
- [ ] **4. Recherche** : des cartes présentes, aucune lisible et aucune anonyme (texte `SEARCH_ANONYMOUS_NAME` dans la carte) donnent `UnreadablePage`. Même erreur si au moins 3 cartes sont lues et qu'aucune n'a de titre. Une page entièrement anonyme reste normale. Dans les deux cas rien n'est enregistré et `next_page` ne bouge pas. Appeler `seen` avant de lever l'erreur.
- [ ] **5. Relations** : aucun lien de profil dans la liste compte comme un raté, puis lève une erreur. Le worker réessaie déjà.
- [ ] **6. Entreprise** : distinguer deux `unknown`.
  - Résultats lus mais aucun poste correspondant (`match_count` à 0) : normal, gardé 90 jours, comme aujourd'hui.
  - Échec technique (`match_count` vide, hors `company_size`) : enregistrer `unknown` comme aujourd'hui, sinon `qualify` redemanderait la vérification sans fin, et compter un raté. Au seuil, supprimer les `CompanyCheck` de ce type datant de moins de 7 jours, puis bloquer.
  - Un effectif masqué n'est pas un raté.
- [ ] **7. Page inattendue** : après `open`, si l'adresse finale n'est pas du type demandé (`/in/`, `/search/results/people`, `/company/` ou `/school/`, `/mynetwork/`), bloquer **tout de suite** avec `PAGE_CHANGED` et le chemin sans paramètres. C'est peut-être un avertissement inconnu. Exception : profil introuvable (`/404` ou texte connu), qui donne `SkipLead` dans `visit_profile` **et** dans `send_invite`.
- [ ] **8. Avant le clic d'invitation** : si une fenêtre (`INVITE_DIALOG`) est déjà visible, ne pas cliquer et lever une erreur. Le menu « Plus » n'est pas une fenêtre. L'action `invite` ne doit pas être enregistrée.
- [ ] **9. Docs** : `PAGE_CHANGED` dans `CONTRACTS.md` et dans la liste d'arrêts de `SAFETY-LIMITS.md`. Décrire la réparation : refaire la capture, corriger `selectors.py`, relancer les tests, cliquer « Reprendre ».

## Tests obligatoires

- Deux ratés, une réussite, deux ratés : pas de blocage. Trois ratés de suite : blocage, avec le nom de la capture dans l'alerte.
- Le compteur survit à un redémarrage du worker. Les compteurs de deux éléments sont indépendants.
- Au troisième profil sans expérience : profil non enregistré, **aucun clic**, job toujours en attente.
- Pour chaque capture réelle : aucun raté et aucun blocage (pas de fausse alerte).
- Recherche : sélecteur de nom cassé donne une erreur et `next_page` inchangé ; page anonyme acceptée.
- Entreprise : trois échecs techniques bloquent et effacent ces résultats ; trois « aucun poste correspondant » ne bloquent pas.
- Adresse inattendue : blocage immédiat. Profil 404 : lead écarté, sans blocage, dans les deux handlers.
- Fenêtre inattendue sur le profil : aucun clic, aucune action `invite` enregistrée.
- Avec le vrai `Worker` : après « Reprendre », le job bloqué repart.

## Interdits

- Visite ou recherche supplémentaire sur LinkedIn pour contrôler.
- Réparer seul : deviner un nouveau sélecteur, demander à l'IA où cliquer.
- Relever un plafond ou reprendre automatiquement.

## Limites connues

- Les deux premiers profils mal lus sont déjà enregistrés quand l'alerte tombe. Le message invite à les revoir.
- Un avertissement inconnu affiché dans une page normale, hors fenêtre, reste invisible.
- Un champ lu au mauvais endroit (titre et lieu inversés) n'est pas détecté.

## Terminé quand

Les tests ci-dessus et toute la suite passent, `ruff check .` est propre, et `makemigrations --check` ne trouve rien.
