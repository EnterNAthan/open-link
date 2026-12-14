# CLAUDE.md

Ce fichier est lu par Claude Code au début de chaque session. Il donne le contexte, les règles et la façon de travailler sur ce projet.

> Nom de travail : **open-prospect** (à renommer plus tard, un simple rechercher/remplacer suffit).

## 1. Le projet en une phrase

Une machine de prospection LinkedIn **open source, auto-hébergée et accessible aux non-techniciens** : on décrit sa cible, l'outil trouve et qualifie des profils, puis envoie des demandes de relation à un rythme raisonnable. Le tout pilotable depuis une interface web, installable en une commande ou en demandant à Claude de le déployer.

Contexte complet : `docs/VISION.md`.

## 2. Objectif actuel : la v1

La v1 couvre **uniquement** :
1. le scénario de cible (ICP), **entièrement configurable** : texte libre, traduit en critères modifiables. Aucun métier ni scénario en dur dans le code ou les prompts ;
2. la génération de recherches LinkedIn adaptées à la cible, puis la collecte des profils ;
3. l'envoi des demandes de relation, avec limites strictes et contrôle du profil au moment d'inviter ;
4. la qualification des profils, par règles ou par IA, après acceptation (défaut) ou avant invitation, selon la campagne ;
5. un tableau de bord web pour suivre tout ça.

Hors v1 (ne pas coder, même si c'est tentant) : autres sources (CSV, BetterContact, Apollo), messages après acceptation, relances, email, multi-comptes, version hébergée multi-clients. Détail : `docs/SCOPE-V1.md`.

## 3. Stack (décisions dans `docs/DECISIONS.md`)

- **Python 3.12 seul**, pas de Node.
- **Django 5.2 LTS** : interface (templates + htmx), ORM, migrations, authentification admin.
- **Base** : SQLite en mode WAL.
- **Navigateur** : Playwright Python (API synchrone), Chromium visible en mode persistant.
- **LLM** : SDK Anthropic, pour comprendre la cible, proposer les recherches et qualifier en mode IA. L'outil reste utilisable sans clé, avec saisie manuelle.
- **Connexion LinkedIn** : l'utilisateur se connecte lui-même dans le navigateur ouvert par l'outil. L'outil ne voit et ne stocke jamais le mot de passe.
- **Livraison** : en local d'abord, puis image Docker avec noVNC (brique 7).

Architecture : `docs/ARCHITECTURE.md`. Modèle de données : `docs/DATA-MODEL.md`. Interfaces entre briques : `docs/CONTRACTS.md`.

## 4. Comment on travaille

La v1 est découpée en briques. Chaque brique a un plan dans `.claude/tasks/` et sa propre session. L'index et l'ordre sont dans `.claude/tasks/TODO.md`.

1. **Au début de chaque session** : lis `.claude/tasks/TODO.md`, le plan de ta brique, `docs/CONTRACTS.md` et `.claude/lessons.md`.
2. **Reste dans ta brique** : ne modifie que les fichiers listés dans « Fichiers autorisés ». Si un contrat ou un modèle doit changer, arrête-toi et signale-le.
3. **Avant de coder** : écris un mini-plan (3 à 8 lignes). Le plan de brique vaut accord, sauf point ambigu ou lié à la sécurité.
4. **Code, puis teste** : les tests et le lint doivent passer.
5. **Coche les étapes dans le plan de ta brique**, pas dans `TODO.md` (mis à jour à la fusion).
6. **Leçon non évidente** : propose-la dans ton compte rendu. Elle est ajoutée à `.claude/lessons.md` à la fusion. Ce fichier remplace ici tout dossier `.claude/lessons/`.
7. **Git** : ne commite pas, ne pousse pas. Termine par un message de commit prêt à copier.
8. **Toute décision d'architecture** va dans `docs/DECISIONS.md` (format ADR court).

Commandes disponibles : `/next-task`, `/lesson`, `/status` (voir `.claude/commands/`).

## 5. Règles non négociables

Ces règles protègent le compte LinkedIn de l'utilisateur et ses données. Elles sont détaillées dans `docs/SAFETY-LIMITS.md`. **Ne jamais les assouplir sans demande explicite de Nathan.**

- **Limites dures dans le code** (pas seulement en config) : plafond d'invitations par jour et par semaine, plages horaires, délais aléatoires entre actions. Les valeurs par défaut sont prudentes.
- **Arrêt immédiat** si LinkedIn affiche un CAPTCHA, une vérification de sécurité, un avertissement ou une limite d'invitations : le worker se met en pause, l'interface affiche une alerte, et c'est l'humain qui reprend. **Ne jamais tenter de contourner un CAPTCHA ou une vérification.**
- **Bouton pause global** toujours visible dans l'interface.
- **`DRY_RUN=false` par défaut** : les invitations partent vraiment. La protection vient du mode `manual` par défaut : rien ne part sans validation humaine. Les tests automatisés forcent `DRY_RUN=true`.
- **Les tests ne touchent jamais le vrai LinkedIn** : on teste le parsing sur des pages HTML enregistrées dans `testdata/` (anonymisées).
- **Aucun secret dans Git ni dans les logs** : cookies, profil navigateur, clés API. Le dossier `data/` est dans `.gitignore`.
- **Données personnelles** : chaque lead a une date de collecte, la suppression d'un lead efface tout ce qui le concerne, et une durée de conservation est configurable.

## 6. Conventions de code

- Code, noms et commentaires en **anglais**. Docs de cadrage et interface en **français** (i18n prévue plus tard).
- **Tous les sélecteurs LinkedIn dans un seul fichier** (`openprospect/linkedin/selectors.py`). LinkedIn change son DOM souvent : un seul endroit à corriger.
- Annotations de type sur les fonctions publiques. Logs avec le module `logging`, jamais `print`.
- Petites fonctions testables. Le worker navigateur ne contient pas de logique métier : il exécute des actions décidées ailleurs.
- Pas de dépendance ajoutée sans raison écrite dans le commit.

## 7. Commandes utiles

```bash
python -m venv .venv                        # puis .venv/Scripts/Activate.ps1 sous PowerShell
pip install -e ".[dev]"
python -m playwright install chromium

python manage.py migrate
python manage.py runserver                  # interface
python manage.py run_worker                 # worker, dans un second terminal

python -m pytest                            # tous les tests
python -m pytest tests/limits -k weekly     # un dossier, un test
ruff check .
```

(Disponibles une fois la brique 0 terminée.)

## 8. Ce qu'il ne faut pas faire

- Ajouter des fonctionnalités hors v1.
- Monter les limites par défaut pour « aller plus vite ».
- Coder une technique de contournement de détection (empreinte navigateur falsifiée, résolution de CAPTCHA, rotation de proxys). Le rythme humain vient des limites et des délais, pas de la dissimulation.
- Scraper massivement : on ne visite que les profils nécessaires à la qualification.
