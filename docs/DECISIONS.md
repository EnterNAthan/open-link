# Décisions (ADR courts)

Format : une entrée par décision. On n'efface pas, on remplace par une nouvelle entrée qui annule l'ancienne.

```
## ADR-XXX : titre
Date : AAAA-MM-JJ
Statut : acceptée | remplacée par ADR-YYY | à valider
Contexte : pourquoi on se pose la question
Décision : ce qu'on fait
Conséquences : ce que ça implique, alternatives écartées
```

---

## ADR-001 : Go en langage principal
Date : 2026-12-14
Statut : remplacée par ADR-007
Contexte : on veut un outil léger, facile à installer, peu gourmand en RAM, et rapide à écrire avec Claude Code.
Décision : Go pour tout le backend (API, interface, planificateur, worker). Un seul binaire.
Conséquences : image Docker simple, faible empreinte. Rust écarté (gain marginal ici, développement plus lent). Python écarté (empreinte plus forte, mais écosystème Playwright plus mûr). La vraie consommation de RAM vient de Chromium : on la limite en ouvrant le navigateur seulement quand il y a du travail.

## ADR-002 : playwright-go pour piloter le navigateur
Date : 2026-12-14
Statut : remplacée par ADR-007
Contexte : Playwright n'a pas de binding officiel en Go. Options : `playwright-go` (communautaire, API proche de Playwright), `go-rod/rod` ou `chromedp` (CDP direct).
Décision : commencer avec `playwright-go`. L'accès au navigateur passe par une interface `linkedin.Browser` pour pouvoir changer d'implémentation.
Conséquences : si `playwright-go` pose problème (maintenance, installation des navigateurs dans l'image), basculer sur `rod` sans toucher à la logique métier.

## ADR-003 : interface en rendu serveur (templ + htmx)
Date : 2026-12-14
Statut : remplacée par ADR-007 (le rendu serveur et htmx restent)
Contexte : on veut une interface agréable pour des non-techniciens sans ajouter une chaîne Node.
Décision : `templ` pour les templates typés, `htmx` pour l'interactivité, Tailwind via le CLI standalone.
Conséquences : un seul binaire, assets embarqués avec `embed`. Une SPA reste possible plus tard si besoin.

## ADR-004 : SQLite en v1
Date : 2026-12-14
Statut : acceptée (outils Go remplacés par l'ORM Django, ADR-007)
Contexte : auto-hébergement simple, un seul compte, volume faible.
Décision : SQLite avec `modernc.org/sqlite` (pur Go, pas de CGO), mode WAL, migrations `goose`, requêtes `sqlc`.
Conséquences : pas de serveur de base à gérer. PostgreSQL à envisager pour la version hébergée multi-clients.

## ADR-005 : connexion LinkedIn par noVNC
Date : 2026-12-14
Statut : reportée à la brique 7 (connexion locale d'abord, ADR-007)
Contexte : sans extension, il faut une session LinkedIn côté serveur, sans jamais manipuler le mot de passe de l'utilisateur.
Décision : l'utilisateur se connecte lui-même dans un Chromium affiché via noVNC dans l'interface. Le profil navigateur persistant garde la session.
Conséquences : image plus lourde (Xvfb, VNC, noVNC). Alternative de secours si le flux est instable : lancer l'outil en local la première fois pour se connecter, puis copier le profil navigateur sur le serveur (documenté, moins accessible).

## ADR-006 : licence
Date : 2026-12-14
Statut : à valider
Contexte : on s'inspire d'OpenOutreach (GPLv3) pour les idées, sans reprendre son code. Le choix de licence conditionne l'offre hébergée ScaleApp.
Décision : à trancher entre AGPL-3.0 (protège contre un concurrent qui hébergerait l'outil sans partager ses modifications) et MIT (adoption maximale). Ne copier aucun code d'OpenOutreach tant que ce n'est pas tranché, et citer le projet dans le README comme inspiration.
Conséquences : à décider avant le premier commit public.

## ADR-007 : Python seul, Django et Playwright
Date : 2026-12-14
Statut : acceptée
Contexte : Nathan veut une stack simple, proche d'OpenOutreach, et tester vite sur le vrai LinkedIn.
Décision : Python 3.12, Django 5.2 LTS, htmx, SQLite, Playwright Python. Pas de Node. Exécution locale avec navigateur visible d'abord, Docker ensuite.
Conséquences : binding Playwright officiel ; auth, migrations et formulaires fournis par Django. On perd le binaire unique et la faible empreinte mémoire de Go.

## ADR-008 : source et qualification
Date : 2026-12-14
Statut : acceptée, sauf l'ordre des étapes (remplacé par ADR-013)
Contexte : il faut une source de profils et un moyen de juger un scénario comme « lead dev sans DevOps dans l'entreprise ».
Décision : recherche LinkedIn comme seule source en v1. Chaque profil retenu au pré-tri est visité, puis jugé par règles ou par IA selon la campagne. L'absence d'un poste se vérifie sur la page « Personnes » de l'entreprise.
Conséquences : un lead invité coûte deux à trois visites. Les visites, et non les invitations, limitent le débit. CSV, BetterContact et Apollo sont reportés.

## ADR-009 : 25 invitations par jour, DRY_RUN désactivé
Date : 2026-12-14
Statut : acceptée
Contexte : demande de Nathan, compte de test ancien et très actif.
Décision : 25 invitations par jour par défaut, 100 sur 7 jours glissants, `DRY_RUN=false`. Montée en charge désactivable.
Conséquences : 25 par jour tient quatre jours pleins par semaine. La validation manuelle par défaut remplace `DRY_RUN` comme garde-fou.

## ADR-010 : reprendre les idées d'OpenOutreach, pas son code
Date : 2026-12-14
Statut : acceptée
Contexte : OpenOutreach a retiré LinkedIn en juillet 2026. Son ancien code LinkedIn était sous GPLv3 ; la version actuelle est sous Apache-2.0.
Décision : réécrire son parcours d'invitation (vérifier l'état, bouton direct, menu « Plus », sans note, trois essais). Ne pas utiliser `playwright-stealth` ni l'API interne de LinkedIn.
Conséquences : la licence reste libre (ADR-006). Les agents ne copient aucun fichier d'OpenOutreach.

## ADR-011 : scénario configurable par critères, recherches générées
Date : 2026-12-14
Statut : acceptée
Contexte : l'outil doit comprendre n'importe quelle cible, pas un scénario figé.
Décision : un scénario est une liste de critères typés et modifiables. L'IA traduit un texte libre en critères et propose plusieurs recherches LinkedIn, améliorées selon leur rendement. L'utilisateur relit toujours. Saisie manuelle possible sans clé API.
Conséquences : un nouveau type de critère demande du code, mais un nouveau scénario jamais. Le type `free`, jugé par l'IA, couvre le reste.

## ADR-012 : 80 visites par jour
Date : 2026-12-14
Statut : acceptée
Contexte : les visites limitent le nombre d'invitations (ADR-008). Demande de Nathan.
Décision : 80 visites par jour par défaut, soit la borne dure existante. Les invitations restent à 25 par jour.
Conséquences : en `qualify_first` (ADR-013), environ 10 invitations par jour si un profil visité sur cinq est invité. À réévaluer après une semaine d'essai réel.

## ADR-013 : inviter d'abord, qualifier après acceptation
Date : 2026-12-14
Statut : acceptée
Contexte : qualifier avant d'inviter coûte plusieurs visites par invitation et consomme la limite mensuelle de recherche.
Décision : parcours `invite_first` par défaut. Le profil est lu pendant la visite d'invitation, avec un contrôle gratuit par règles. Verdict complet et vérification d'entreprise seulement après acceptation. `qualify_first` reste disponible par campagne.
Conséquences : jusqu'à 25 invitations par jour. Une partie ira à des personnes dont l'entreprise ne correspond pas : on ne le saura qu'après. Inviter sans lire le profil a été écarté, car trop imprécis.

## ADR-014 : limite mensuelle de recherche traitée à part
Date : 2026-12-14
Statut : acceptée
Contexte : LinkedIn limite les recherches et l'onglet « Personnes » des entreprises, avec un seuil non publié. Le compte de test a la plus petite offre Premium, qui n'est pas citée comme augmentant ce seuil.
Décision : à la limite, seules les actions de recherche s'arrêtent jusqu'au 1er du mois. Ralentissement dès l'avertissement, compteur mensuel visible, vérifications d'entreprise gardées 90 jours et plafonnées à 20 par jour.
Conséquences : seule exception à la règle « pas de reprise automatique ». Le compteur révélera le seuil réel du compte.
