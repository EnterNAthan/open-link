# Limites et sécurité

Ce document fixe les garde-fous de l'outil. Ils protègent le compte LinkedIn de l'utilisateur, ses données et celles de ses prospects. **Toute modification passe par Nathan et par une entrée dans `DECISIONS.md`.**

## 1. Le risque, dit clairement

Automatiser des actions sur LinkedIn est contraire à ses conditions d'utilisation. Le compte peut être averti, limité ou restreint. L'outil :
- l'affiche dans le README et à l'onboarding (case à cocher « j'ai compris ») ;
- recommande de ne pas l'utiliser sur un compte dont l'activité professionnelle dépend entièrement ;
- applique des limites prudentes par défaut.

## 2. Plafonds

Les valeurs réglables dans l'interface restent **dans les bornes codées en dur** (`openprospect/limits/bounds.py`). Le code refuse toute valeur hors bornes.

| Action | Défaut | Borne max (dure) |
|---|---|---|
| Invitations par jour | 25 | 25 |
| Invitations sur 7 jours glissants | 100 | 100 |
| Visites par jour (profils et entreprises) | 80 | 80 |
| Pages de recherche par jour | 10 | 20 |
| Vérifications d'entreprise par jour | 20 | 40 |
| Actions par heure (tous types) | 12 | 20 |

Une invitation compte aussi comme une visite, car le profil est ouvert. Une vérification d'entreprise aussi.

Montée en charge (`Account.warmup`, activée par défaut) : plafond d'invitations de 5, 8, 10, 13, 16, 19 puis 22 par jour sur les 7 premiers jours. L'utilisateur peut la désactiver pour un compte déjà très actif.

**Les quotas ne voient que les actions de cet outil.** Si un autre outil (Waalaxy...) ou l'utilisateur invite avec le même compte, les volumes s'additionnent. Mettre les autres outils en pause pendant l'utilisation.

## 3. Rythme

- **Plages horaires** : uniquement les jours ouvrés, par défaut 9 h à 12 h et 14 h à 18 h dans le fuseau configuré.
- **Délais aléatoires** entre deux actions : par défaut 45 à 180 secondes, plus une pause longue (10 à 30 minutes) toutes les 8 à 12 actions.
- **Pas d'action la nuit ni le week-end**, sauf réglage explicite.
- Une seule action à la fois par compte.

Ces règles imitent un rythme d'usage raisonnable. Elles ne cherchent pas à masquer l'automatisation : **pas de falsification d'empreinte navigateur, pas de rotation de proxys, pas de résolution de CAPTCHA.**

## 4. Arrêt automatique

Le worker s'arrête et passe le compte en `blocked` dès qu'il détecte :
- un CAPTCHA ou une page de vérification (« security verification », « let's do a quick security check »...) ;
- une demande de reconnexion ou une session expirée ;
- un avertissement ou une restriction de compte ;
- le message de limite hebdomadaire d'invitations atteinte ;
- 3 erreurs consécutives inexpliquées ;
- une page qui ne se lit plus comme prévu (`page_changed`) : un même élément illisible 3 fois de suite (expériences ou titre du profil, page de recherche, liste des relations, recherche dans une entreprise), une adresse inattendue après une navigation, ou une fenêtre inconnue par-dessus un profil avant d'inviter. Aucune invitation n'est cliquée dans ce cas.

Ensuite : alerte rouge dans l'interface, entrée `alert` dans le journal, aucune reprise automatique. C'est l'utilisateur qui vérifie son compte et clique « Reprendre ». Après un blocage, les plafonds sont réduits de moitié pendant 7 jours.

### Réparer un arrêt `page_changed`

L'alerte donne l'élément et la capture à refaire. L'outil ne devine rien et ne répare pas seul :
1. refaire la capture indiquée (`python manage.py capture_page <nom>`), relire l'anonymisation ;
2. corriger `openprospect/linkedin/selectors.py` ;
3. relancer les tests (`python -m pytest`) ;
4. cliquer « Reprendre » : le job bloqué repart, son compteur est déjà à zéro.

Les deux premiers profils mal lus avant l'alerte sont déjà enregistrés : à revoir. Limites connues : un avertissement inconnu affiché dans une page normale (hors fenêtre) reste invisible, et un champ lu au mauvais endroit (titre et lieu inversés) n'est pas détecté.

### Cas à part : la limite mensuelle de recherche

[LinkedIn limite](https://www.linkedin.com/help/linkedin/answer/a564226) les recherches de profils et les consultations de l'onglet « Personnes » des entreprises. Le seuil exact n'est pas publié. Il revient à zéro le 1er du mois, à minuit heure du Pacifique. Premium Career n'est pas cité parmi les offres qui l'augmentent.

Ce n'est pas une sanction :
- **Avertissement** : plafonds journaliers de recherche et de vérification divisés par deux jusqu'à la remise à zéro.
- **Limite atteinte** : recherches, vérifications et visites de qualification en pause jusqu'au 1er. Les invitations déjà validées continuent. Reprise automatique, sans plafond réduit.
- **Économie** : pas de nouvelle recherche tant que 100 leads attendent dans la campagne ; vérifications d'entreprise gardées 90 jours.
- Ne jamais chercher à contourner cette limite.

## 5. Mode DRY_RUN

- **Désactivé par défaut** (ADR-009). Toujours activé dans les tests automatisés.
- Activé, il exécute toute la chaîne sauf le clic final et enregistre l'invitation avec le statut `dry_run`.
- L'interface affiche le mode en cours.
- Garde-fou principal : `invite_mode=manual` par défaut. Rien ne part sans validation humaine.

## 6. Tests

- Aucun test automatisé ne se connecte au vrai LinkedIn.
- Le parsing et la détection des blocages sont testés sur des pages enregistrées dans `testdata/linkedin/`, **anonymisées** (noms, photos, URL remplacés).
- Premier test réel : une seule invitation, validée à la main et vérifiée dans LinkedIn. Le volume augmente ensuite.

## 7. Secrets

- Le mot de passe LinkedIn n'est jamais saisi dans l'outil : connexion dans le navigateur uniquement.
- Profil navigateur, base SQLite, clés : dans `DATA_DIR`, exclu de Git.
- Clé API LLM chiffrée en base avec `APP_SECRET`.
- Les logs et le journal d'activité ne contiennent jamais de cookie, token ou clé. Un test vérifie qu'aucun log ne contient `li_at` ou `JSESSIONID`.
- L'interface web est protégée par un compte admin (mot de passe haché, bcrypt ou argon2). noVNC n'est accessible que derrière cette authentification.

## 8. Données personnelles (RGPD)

L'utilisateur de l'outil est responsable du traitement des données de ses prospects. L'outil l'aide à être conforme :
- minimisation : seulement les champs utiles à la qualification ;
- date de collecte sur chaque lead ;
- suppression d'un lead en un clic (cascade) ;
- purge automatique, une fois par jour par le worker, après la durée de conservation (défaut 180 jours, variable `LEAD_RETENTION_DAYS`). Les leads marqués `keep` restent. L'expiration n'ajoute pas d'exclusion : la personne peut être retrouvée par une recherche ultérieure ;
- export CSV d'un lead pour répondre à une demande d'accès ;
- une personne supprimée n'est plus ni collectée ni invitée (liste d'exclusion hachée) ;
- les données de profil envoyées au LLM (mode IA seulement) sont limitées à l'extraction (pas d'URL de photo, pas de coordonnées).

Ce document n'est pas un avis juridique : à faire valider avant toute offre hébergée.
