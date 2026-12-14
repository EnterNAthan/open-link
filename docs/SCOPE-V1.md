# Périmètre de la v1

Objectif : **qualifier des profils et envoyer automatiquement des demandes de relation**, avec un tableau de bord pour suivre le tout. Rien d'autre.

## Dans la v1

### 1. Connexion du compte LinkedIn
- Bouton « Connecter LinkedIn » : un navigateur visible s'ouvre, l'utilisateur se connecte lui-même. L'outil ne voit jamais le mot de passe.
- Le profil navigateur est conservé dans `DATA_DIR` (hors Git).
- Indicateur d'état : connecté, déconnecté, en pause, bloqué.

### 2. Scénario de cible, entièrement configurable
- L'utilisateur décrit sa cible **en texte libre**. L'IA la traduit en critères et pose une question si un point est flou.
- Chaque critère se modifie, s'ajoute, se supprime, et se marque obligatoire ou souhaité. Types : poste, lieu, mots présents ou absents, poste présent ou absent dans l'entreprise, effectif, question libre.
- Aucun scénario n'est codé en dur. « Des lead devs dont l'entreprise n'a pas de DevOps » n'est qu'un exemple.
- Sans clé API, tout se remplit à la main.
- Chaque modification crée une version. Une qualification garde la version utilisée.

### 3. Collecte
- **Recherche LinkedIn « Personnes »** uniquement : l'IA propose plusieurs recherches adaptées à la cible (synonymes, français et anglais, variantes de postes). L'utilisateur les modifie, en ajoute ou colle une URL avec ses filtres.
- **Rendement par recherche** : trouvés, invités, acceptés, qualifiés. L'IA s'en sert pour proposer de meilleures recherches.
- Pré-tri sur la carte de résultat, avant toute visite.
- Plafond par source, dédoublonnage, reprise à la page atteinte.

### 4. Deux parcours, au choix pour chaque campagne
- **Inviter d'abord** (défaut) : une seule visite. Le profil est lu au moment d'inviter, et un contrôle gratuit (poste actuel, lieu, mots exclus) évite d'inviter hors cible. La qualification complète a lieu après l'acceptation.
- **Qualifier avant** : visite, qualification complète, puis invitation. Plus précis, plus lent, plus coûteux en visites.
- Qualification par **règles** (défaut, sans IA) ou par **IA** (score, raison, signaux).
- Si un critère porte sur l'entreprise, recherche des postes concernés parmi ses membres LinkedIn. « Aucun trouvé » est un indice, pas une preuve : certains profils sont invisibles.
- Verdict `qualified`, `unsure` ou `rejected`, modifiable à la main.

### 5. Invitations
- Mode **manuel** (défaut), avec validation par lot depuis la liste, ou **automatique**.
- **Sans note**. Vérification que l'invitation est bien partie.
- Suivi léger des acceptations, qui déclenche la qualification en parcours « inviter d'abord ».

### 6. Tableau de bord
- Compteurs du pipeline, jauges des limites, compteur mensuel de recherches, journal d'activité.
- Liste des leads filtrable, fiche détaillée avec raison du verdict.
- Bouton pause global, alertes visibles.

### 7. Installation
- En local d'abord. Puis `docker compose up -d` avec noVNC.
- Onboarding : avertissement LinkedIn, compte admin, connexion, premier scénario.
- `docs/DEPLOY.md` lisible par un agent.

## Hors v1 (plus tard)

- Autres sources : import CSV, BetterContact, Apollo, posts LinkedIn.
- Note d'invitation personnalisée.
- Messages après acceptation, séquences, relances.
- Brief par profil pour la rédaction du premier message (v2, prioritaire ensuite).
- Email et enrichissement.
- Plusieurs comptes LinkedIn, équipes, rôles.
- Version hébergée multi-clients.
- Helm chart et GitOps (fin de v1 si le temps le permet, sinon v1.1).

## Critères de fin de v1

- Un utilisateur non technique installe l'outil, connecte son compte, décrit son scénario, lance la recherche et voit en fin de journée des invitations envoyées dans les limites, puis des leads qualifiés au fil des acceptations.
- Tous les tests passent, `DRY_RUN` fonctionne, l'arrêt sur CAPTCHA est testé.
- RAM au repos mesurée et notée dans le README (hors Chromium et avec Chromium).
