# Brique 03 : recherche et entreprise

**Objectif** : trouver des profils par la recherche LinkedIn, et vérifier si une entreprise a déjà certains postes.

**Prérequis** : brique 00 fusionnée ; captures `search_*` et `company_*`. Sans elles, faire l'étape 1 et s'arrêter.

**À lire** : `docs/CONTRACTS.md`, `docs/DATA-MODEL.md`, leçons L-001 et L-002.

**Fichiers autorisés** : `openprospect/search/`, sections `SEARCH` et `COMPANY` de `selectors.py`, `tests/search/`.

## Étapes

- [x] **1. `api.py`** : `build_search_url` encode une requête texte en recherche « Personnes ». Le lieu n'est pas un filtre d'URL, car LinkedIn attend un identifiant interne : il est filtré au pré-tri, ou par une URL collée avec ses filtres. `validate_search_url` n'accepte que `https://www.linkedin.com/search/results/people/`.
- [x] **2. Lecture d'une page** : `parse_search(page) -> list[SearchCard]`. URL de profil normalisée, sans paramètres. Les cartes anonymes (« Utilisateur LinkedIn ») sont ignorées.
- [x] **3. Handler `search_page`.** Ignore les personnes exclues, déjà invitées ou déjà dans la campagne. Crée les leads, applique `prescreen` (brique 04, simulée dans les tests), passe les refusés en `skipped`. Suite selon `Campaign.flow` et `invite_mode` (voir « Enchaînement » dans `CONTRACTS.md`). Met à jour `next_page` et `collected_count` dans la même transaction. Chaque lead garde sa `source`. Source `done` si la page est vide ou le plafond atteint : passer alors à la suivante par `position`, en ignorant celles en pause.
- [x] **4. Distinguer « aucun résultat » et « page illisible ».** Le premier termine la source. Le second est une erreur.
- [x] **5. Handler `check_company`.** Traite le critère `criterion_id` de la version courante du scénario : `company_has_title`, `company_lacks_title` ou `company_size`. Il constate les faits (`found`, `not_found`, `unknown`, effectif) ; c'est `qualify` qui en tire le verdict. Réutilise un `CompanyCheck` de moins de 90 jours. Sinon, parcours constaté sur LinkedIn le 15/12/2026 :
  1. Ouvrir `<company_url>/people/` (capture `company_people`). Y lire `member_count` (« 2,721 associated members »). Pour `company_size`, s'arrêter là.
  2. Saisir les postes dans « Search associated members by keyword », reliés par `OR`, chacun entre guillemets, puis Entrée.
  3. LinkedIn **redirige** vers la recherche de personnes filtrée sur l'entreprise (captures `company_found` et `company_none`) : `/search/results/people/?keywords=devops&origin=COMPANY_PAGE_CANNED_SEARCH&currentCompany=["1508"]` (valeur encodée dans l'URL). Lire cette seule page de résultats avec `parse_search`.
  - Le numéro interne de l'entreprise n'est connu qu'après la redirection : passer par le champ, ne jamais le deviner.
  - **Vérifier que l'URL finale contient un `currentCompany` non vide.** Sinon la recherche porte sur tout LinkedIn : résultat `unknown`.
  - `found` : au moins un membre dont le titre visible contient un des postes.
  - `not_found` : la page filtrée indique clairement zéro résultat.
  - `unknown` : pas de page entreprise, effectif masqué (pour `company_size`), résultats sans titre correspondant, filtre absent, ou doute.
  - `titles_key` vient de `openprospect.qualify.api`, et `company_url` suit la règle de `CONTRACTS.md` : sinon `qualify` ne retrouve pas le résultat et redemande la vérification.

## Tests obligatoires

- Extraction de `search_results` ; `search_empty` termine la source ; page inattendue en erreur.
- Relancer la même page ne crée aucun doublon.
- `invite_first` manuel : leads `collected`, aucun job par lead. `invite_first` automatique : `approve_lead` appelé. `qualify_first` : un `visit_profile` par lead.
- Requête avec guillemets, `OR`, accents et `&` correctement encodée.
- Deux sources : la seconde démarre quand la première finit ; une source en pause est sautée.
- Les trois résultats de `check_company` ; le cache évite toute navigation.
- Redirection sans `currentCompany` : `unknown`, même si des profils correspondent.
- Plusieurs postes : une seule saisie avec `OR`. `company_size` : aucune saisie.
- URL refusées : autre domaine, recherche d'entreprises, `javascript:`.

## Interdits

Deviner un identifiant géographique. Ouvrir les profils depuis la recherche. Accès à LinkedIn par l'agent.

## Terminé quand

Tests et ruff passent, et une source simulée de 3 pages se termine avec les bons leads.

## Décisions et état (session du 2026-12-15)

- Étapes 1 à 5 faites. 598 tests et `ruff check .` passent. Le test final (source simulée de 3 pages) est `test_a_three_page_source_ends_with_the_right_leads`.
- `collected_count` compte aussi les leads écartés au pré-tri : le plafond borne les cartes lues.
- Un lead déjà présent, exclu ou déjà invité ne compte pas. Les cartes anonymes sont ignorées.
- Page de recherche illisible : `UnreadablePage` (le worker réessaie, puis compte l'erreur). Page entreprise illisible : `unknown`.
- `check_company` suit le parcours constaté le 15/12/2026 : ouvrir `<entreprise>/people/`, lire `member_count` (enregistré pour tous les critères), puis pour les postes cliquer dans « Search associated members by keyword » (trouvé par nom accessible, FR et EN), saisir `"A" OR "B"` avec `press_sequentially`, Entrée, attendre la redirection, `browser.check()`, lire la page. `company_size` : aucune saisie.
- URL finale hors `/search/results/people/` ou sans `currentCompany` non vide : `unknown`, même si des profils correspondent. Même résultat si le champ est absent ou si la redirection n'arrive pas.
- `public_id_of` retourne l'identifiant décodé (`unquote`) ; `profile_url` reste encodée.
- La clé du `CompanyCheck` est `company_url` telle que stockée sur le lead (pas normalisée), sinon `qualify` ne retrouverait pas le contrôle.
