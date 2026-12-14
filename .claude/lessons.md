# Leçons

Ce fichier évite de refaire deux fois la même erreur. Claude Code le lit au début de chaque session.

Ajouter une leçon quand :
- une correction de Nathan révèle une mauvaise habitude ;
- un bug a pris du temps et sa cause n'était pas évidente ;
- une bibliothèque ou LinkedIn se comporte de façon inattendue.

Format :

```
## L-XXX : titre court
Date : AAAA-MM-JJ
Contexte : ce qui s'est passé
Règle : ce qu'il faut faire désormais (une phrase actionnable)
```

---

## L-001 : un seul fichier pour les sélecteurs LinkedIn
Date : 2026-12-14
Contexte : LinkedIn modifie souvent son DOM et ses classes CSS. Des sélecteurs éparpillés rendent chaque changement long à corriger.
Règle : tout sélecteur va dans `openprospect/linkedin/selectors.py`, de préférence basé sur des rôles ARIA ou du texte visible plutôt que sur des classes générées.

## L-002 : jamais de vrai LinkedIn dans les tests automatisés
Date : 2026-12-14
Contexte : un test qui touche le vrai site consomme les quotas du compte et peut déclencher une vérification.
Règle : les tests utilisent `testdata/linkedin/*.html` (anonymisés). Les essais réels sont manuels, une seule invitation d'abord.

## L-003 : les limites sont décidées hors du worker
Date : 2026-12-14
Contexte : mélanger règles de rythme et actions navigateur rend les limites impossibles à tester.
Règle : le worker exécute, `openprospect/limits` décide. Le délai entre deux actions vient de `limits`. Les micro-pauses dans une page vivent dans `openprospect/linkedin/human.py`.

## L-004 : rester dans le périmètre v1
Date : 2026-12-14
Contexte : les fonctionnalités de messages et de relances sont tentantes mais hors v1.
Règle : si une idée sort de `SCOPE-V1.md`, la noter dans une section « Idées v2 » de `TODO.md` et ne pas la coder.

## L-005 : Playwright synchrone et ORM Django
Date : 2026-12-14
Contexte : l'API synchrone de Playwright fait tourner une boucle asyncio dans le thread. Django refuse alors les appels à l'ORM (`SynchronousOnlyOperation`).
Règle : le processus `run_worker` et les tests avec navigateur définissent `DJANGO_ALLOW_ASYNC_UNSAFE=true`. Jamais le processus web.
