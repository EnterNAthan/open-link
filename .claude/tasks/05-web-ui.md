# Brique 05 : interface

**Objectif** : tout piloter sans terminal : scénario, campagne, validation des leads, limites, pause.

**Prérequis** : brique 00 fusionnée. Les données viennent de `manage.py seed`.

**À lire** : `docs/SCOPE-V1.md`, `docs/CONTRACTS.md`, `docs/SAFETY-LIMITS.md`.

**Fichiers autorisés** : `openprospect/web/`, `config/urls.py`, `tests/web/`.

## Étapes

- [ ] **1. Base.** Templates Django, htmx servi en local, une feuille CSS écrite à la main. Pas de Node, pas de CDN. Interface en français, utilisable sur mobile.
- [ ] **2. Accès.** Création du compte admin au premier lancement seulement, puis connexion obligatoire partout. Case à cocher sur le risque LinkedIn.
- [ ] **3. Bandeau permanent** : état du compte, mode réel ou `DRY_RUN`, bouton pause. En cas de blocage : alerte rouge avec la raison, bouton « Ouvrir le navigateur » (job `login`), puis bouton « Reprendre ».
- [ ] **4. Tableau de bord** : compteurs du pipeline, jauges de `limits.usage`, 20 dernières activités, rafraîchis par htmx.
- [ ] **5. Scénario configurable.** Avec une clé API : grand champ « Décrivez la personne que vous cherchez », puis critères proposés et questions éventuelles. Dans tous les cas : liste de critères à ajouter, modifier, supprimer, marquer obligatoire ou souhaité, avec un formulaire adapté à chaque type. Signaler les critères qui coûtent une visite et ceux qui exigent l'IA. Dupliquer un scénario. Historique des versions.
- [ ] **6. Campagne et recherches** : scénario, mode de qualification, mode d'invitation, plafond de profils. Recherches proposées (`suggest_searches` avec clé, sinon `default_searches`), avec leur explication : modifier, réordonner, mettre en pause, supprimer, en ajouter une ou coller une URL. Afficher le rendement de chaque recherche et un bouton « Proposer de nouvelles recherches ». Un critère `free` en mode `rules` affiche un avertissement. Passer en `auto` demande une confirmation explicite.
- [ ] **7. Leads** : filtres par campagne, statut et score, pagination. Fiche : profil, raison, signaux, historique. Actions : valider, rejeter, conserver, supprimer, exporter en CSV. Validation groupée avec le nombre affiché.
- [ ] **8. Réglages** : limites avec leurs bornes, montée en charge, clé API (jamais réaffichée). Rappel : mettre Waalaxy et les autres outils en pause.

## Tests obligatoires

- Toute page redirige un visiteur non connecté ; la création d'admin est impossible s'il en existe un.
- Chaque action modifiante exige POST et un jeton CSRF.
- Nom de lead contenant du HTML : affiché comme texte. Export CSV : cellules commençant par `=`, `+`, `-` ou `@` neutralisées.
- Lien de profil : seulement `https://www.linkedin.com/`.
- Une limite hors bornes affiche l'erreur et n'est pas enregistrée.

## Interdits

Logique métier dans les vues : elles appellent `core.services` et les `api.py`. Modifier un modèle.

## Terminé quand

Avec les données de `seed`, on crée à la main deux scénarios différents, une campagne et ses recherches, on valide un lead, on met en pause et on reprend. Tests et ruff passent.
