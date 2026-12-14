# Vision

## Le problème

Les outils de prospection LinkedIn (Waalaxy, lemlist, Expandi...) sont des SaaS payants, facturés par mois et par compte, qui gardent vos données de prospects chez eux.

Les alternatives open source existent (OpenOutreach, LinkedGrow, Omentir...), mais elles sont pensées pour des développeurs : ligne de commande, configuration à la main, peu ou pas d'interface. Un freelance, une agence ou une petite équipe commerciale ne peut pas les utiliser sans technicien.

## Ce qu'on construit

Un outil de prospection LinkedIn :
- **open source** (code public, licence à confirmer, voir `DECISIONS.md`) ;
- **auto-hébergé** : vos données et votre session restent sur votre serveur ;
- **accessible** : une vraie interface web, aucun terminal nécessaire au quotidien ;
- **facile à installer**, de trois façons :
  1. demander à Claude « déploie ce projet » (guide de déploiement lisible par un agent dans le repo) ;
  2. un clic sur un PaaS (Coolify, Dokploy, Railway) ou `docker compose up` ;
  3. la version hébergée par ScaleApp, pour ceux qui ne veulent rien gérer (après la v1).

## Le pipeline cible

```
Profiling de cible (ICP)  ->  Collecte de profils  ->  Qualification  ->  Invitation  ->  (v2) Brief et message
```

## Pour qui

- Freelances et petites agences qui prospectent en B2B.
- Fondateurs de startups qui font leur prospection eux-mêmes.
- Premier utilisateur : Nathan, pour ScaleApp (CTO et fondateurs de SaaS).

## Ce qui nous différencie

- L'accessibilité (interface, installation guidée par Claude), pas l'automatisation elle-même.
- La simplicité : Python seul, une base SQLite, une petite machine suffit.
- La prudence par défaut : limites strictes, arrêt au moindre signal de LinkedIn.
- Les données chez soi : argument souveraineté.

## Contexte

Le projet est aussi un épisode de la série de contenu « 1 jour, 1 app » de Nathan (refaire un SaaS payant en open source avec Claude Code) et une vitrine pour ScaleApp (open source + infogérance). Chaque étape peut être filmée : garder des commits lisibles et des démos reproductibles.

## Risques assumés

L'automatisation d'actions sur LinkedIn est contraire aux conditions d'utilisation de LinkedIn. Le compte peut être restreint. L'outil le dit clairement dans le README et l'interface, et réduit ce risque par des limites prudentes. Voir `SAFETY-LIMITS.md`.
