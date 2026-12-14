# Brique 07 : intégration et livraison

**Objectif** : un pipeline complet, essayé sur le vrai compte, puis installable par un non-technicien.

**Prérequis** : briques 00 à 06 fusionnées, tests verts sur la branche principale.

**Fichiers autorisés** : tout le projet. Corrections minimales dans le code des autres briques.

## Étapes

- [ ] **1. Test de bout en bout hors ligne** avec `fake_browser` : deux scénarios différents (dont un avec critère d'entreprise), dans les deux parcours : `invite_first` (recherche, validation par lot, contrôle, invitation, acceptation simulée, qualification, vérification d'entreprise) et `qualify_first`. Aucune fonction de brique simulée. Supprimer les stubs restants.
- [ ] **2. Essai réel, mené par Nathan.** Autres outils en pause. À chaque palier, noter le résultat dans le journal de `TODO.md` :
  1. connexion seule ;
  2. une recherche et 3 profils, comparés à l'œil avec LinkedIn ;
  3. une vérification d'entreprise avec DevOps et une sans ;
  4. une invitation, vérifiée dans LinkedIn ;
  5. une journée à 5, puis passage à 25 si aucun signal ;
  6. après une semaine : invitations, refus au contrôle, acceptations, taux de qualification et recherches du mois, pour décider des plafonds.
- [ ] **3. Corriger** chaque écart avec une capture anonymisée et un test de régression.
- [ ] **4. Purge quotidienne** des leads de plus de 180 jours, sauf `keep`.
- [ ] **5. Docker** : image unique (web, worker, Chromium, Xvfb, VNC, noVNC), `docker-compose.yml`, volume `data`, utilisateur non root. noVNC accessible seulement après connexion à l'application et seulement pendant un job `login`. Port lié à `127.0.0.1` par défaut. Si ce flux est instable, s'arrêter et proposer une ADR.
- [ ] **6. Docs** : README (présentation, avertissement, installation, captures, RAM mesurée) et `docs/DEPLOY.md` pour un agent, HTTPS compris.
- [ ] **7. Installation de zéro** en suivant seulement `DEPLOY.md`.

## Interdits

Relever une borne pour accélérer l'essai. Un agent ne lance jamais une action sur le vrai LinkedIn.

## Terminé quand

Les critères de fin de `docs/SCOPE-V1.md` sont remplis et la licence est choisie (ADR-006).
