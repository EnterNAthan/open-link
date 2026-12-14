---
description: Mener une brique de la v1 à partir de son plan
---

Brique demandée : $ARGUMENTS (exemple : `02`). Sans argument, prends la première brique non cochée de `TODO.md` dont les dépendances sont cochées.

1. Lis `CLAUDE.md`, `.claude/lessons.md`, `.claude/tasks/TODO.md`, `docs/CONTRACTS.md`, puis le plan de la brique.
2. Vérifie que les prérequis du plan sont remplis. Sinon, arrête-toi et dis ce qui manque.
3. Présente un mini-plan (3 à 8 lignes). N'attends ma validation que si un point est ambigu ou touche à `docs/SAFETY-LIMITS.md`.
4. Suis les étapes dans l'ordre et coche-les dans le plan de la brique. Ne modifie que les fichiers autorisés.
5. Lance `python -m pytest` et `ruff check .`.
6. Termine par le compte rendu demandé dans `TODO.md`, avec un message de commit prêt à copier. Ne commite pas.
