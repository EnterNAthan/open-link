# Brique 01 : limites et worker

**Objectif** : décider quand une action est permise, et exécuter les jobs un par un sans jamais dépasser un plafond.

**Prérequis** : brique 00 fusionnée.

**À lire** : `docs/SAFETY-LIMITS.md` (en entier), `docs/CONTRACTS.md`.

**Fichiers autorisés** : `openprospect/limits/`, `openprospect/worker/`, `openprospect/core/management/commands/run_worker.py`, `tests/limits/`, `tests/worker/`.

## Étapes

- [ ] **1. `limits/bounds.py`** : défauts et bornes dures de `SAFETY-LIMITS.md`, en constantes.
- [ ] **2. `limits/api.py`**, logique pure. `now` et `rng` sont toujours injectés. `can_run` vérifie, dans cet ordre : état du compte, jours et horaires, plafond horaire, pause mensuelle des recherches, plafond journalier, plafond sur 7 jours glissants. Il renvoie `retry_at`.
  - Jour : calculé dans le fuseau configuré. Changement d'heure géré.
  - Le plafond horaire compte une action par job (heure glissante).
  - Si le compte est en montée en charge : 5, 8, 10, 13, 16, 19, 22.
  - Après un blocage : tous les plafonds divisés par deux (arrondi inférieur, minimum 1) jusqu'à `reduced_until`.
  - `send_invite` exige de la place en visites **et** en invitations.
  - Limite mensuelle : règles de `CONTRACTS.md`. Mois compté de remise à zéro à remise à zéro, dans le fuseau `America/Los_Angeles`.
  - Les valeurs lues dans `Account.limits` sont bornées à nouveau à la lecture.
- [ ] **3. Délais.** 45 à 180 s entre deux actions, pause de 10 à 30 min toutes les 8 à 12 actions.
- [ ] **4. Prise de job** atomique. Priorité : `login`, `qualify`, `send_invite`, `check_company`, `visit_profile`, `search_page`, `check_acceptances`.
- [ ] **5. Boucle `run_worker`.** Un seul worker à la fois (verrou fichier dans `DATA_DIR`). Pour chaque job : `can_run`, `record`, handler, création des jobs retournés, délai. Les campagnes en pause sont ignorées. Un `search_page` attend tant que sa campagne a au moins 100 leads `collected` ou `invite_queued`.
- [ ] **6. Erreurs.**
  - `BlockedError` : `block_account`, job remis en attente, navigateur fermé, plus aucune action.
  - `SearchLimitReached` : `pause_searches` jusqu'à `next_monthly_reset`, job remis en attente sans compter d'essai. Pendant `send_invite` ou `check_acceptances` : `block_account(RESTRICTED)`.
  - `SkipLead` : lead `skipped` avec la raison, job terminé.
  - Autre : 3 essais avec attente croissante. Trois erreurs inexpliquées **consécutives**, tous jobs confondus : `block_account(REPEATED_ERRORS)`.
- [ ] **7. Reprise.** Au démarrage, un job `running` redevient `pending`. Pour `send_invite`, c'est sûr : son handler vérifie d'abord si l'invitation est déjà partie.
- [ ] **8. Navigateur.** Ouvert à la demande, fermé après 10 min sans job navigateur. Pause et arrêt (Ctrl+C) pris en compte en moins de 2 s, même pendant un délai.
- [ ] **9. `check_acceptances`** : créé au plus une fois par jour s'il existe des invitations envoyées.

## Tests obligatoires

- La 26e invitation du jour et la 101e sur 7 jours glissants sont refusées, avec le bon `retry_at`.
- 12 h 30, samedi et 18 h 01 refusés ; changement d'heure de mars et d'octobre.
- Une valeur hors bornes est refusée à l'écriture et ignorée à la lecture.
- Simulation de 30 jours avec handlers factices : aucun plafond dépassé.
- Limite mensuelle atteinte : recherches refusées, invitations toujours permises, reprise le 1er à minuit heure du Pacifique. Cas de décembre à janvier.
- Avertissement : plafonds de recherche divisés par deux, ceux des invitations inchangés.
- 100 leads en attente : aucune recherche lancée ; à 99, elle repart.
- Après `BlockedError`, aucun handler navigateur n'est appelé avant `resume_account`.
- Deux workers lancés : le second refuse de démarrer.

## Interdits

Relever une borne. Importer Playwright dans `limits/`. Implémenter un handler.

## Terminé quand

Le worker traite une file de handlers factices sur base réelle, s'arrête et reprend sans perte, tests et ruff passent.
