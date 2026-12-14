# Modèle de données (v1)

SQLite via l'ORM Django. Dates en UTC. Tous les modèles et toutes les migrations sont dans `openprospect/core/`. **Seule la brique 0 crée des migrations** : une autre brique qui a besoin d'un champ s'arrête et le signale.

`created_at` est présent partout. Le compte admin utilise `django.contrib.auth`.

| Modèle | Champs | Notes |
|---|---|---|
| **Account** | `label`, `status`, `browser_profile_dir`, `connected_at`, `warmup` (bool), `blocked_at`, `block_reason`, `reduced_until`, `search_warning_at`, `search_paused_until`, `limits` (JSON) | `status` : `disconnected`, `connected`, `paused`, `blocked`. Un seul compte en v1. `limits` : réglages de l'utilisateur, toujours dans les bornes dures |
| **Scenario** | `name`, `description` | la cible, en texte libre, telle que l'utilisateur la décrit |
| **ScenarioVersion** | `scenario`, `number`, `spec` (JSON), `threshold` (70) | immuable : modifier crée une version |
| **Campaign** | `name`, `account`, `scenario`, `flow`, `validation_mode`, `invite_mode`, `status` | `flow` : `invite_first` (défaut) ou `qualify_first`. `validation_mode` : `rules` (défaut) ou `ai`. `invite_mode` : `manual` (défaut) ou `auto`. `status` : `active`, `paused`, `archived` |
| **Source** | `campaign`, `label`, `query`, `search_url`, `origin`, `position`, `max_profiles`, `next_page`, `collected_count`, `status` | une recherche LinkedIn. `origin` : `ai`, `default`, `user`. `position` : ordre de passage. `status` : `pending`, `running`, `paused`, `done`, `failed` |
| **Lead** | `campaign`, `source`, `profile_url`, `public_id`, `full_name`, `headline`, `location`, `company_name`, `company_url`, `profile` (JSON), `status`, `status_reason`, `verdict`, `keep` (bool), `collected_at` | unique (`campaign`, `public_id`). `source` : la recherche qui l'a trouvé, pour mesurer son rendement. `verdict` : `none` (défaut), `qualified`, `unsure`, `rejected` |
| **CompanyCheck** | `company_url`, `titles_key`, `result`, `match_count`, `member_count`, `checked_at` | `result` : `found`, `not_found`, `unknown`. Unique (`company_url`, `titles_key`) |
| **Qualification** | `lead`, `scenario_version`, `mode`, `score`, `verdict`, `reason`, `signals` (JSON), `model` | historique. `mode` : `rules`, `ai`, `human` |
| **Invitation** | `lead` (OneToOne), `account`, `status`, `error`, `sent_at`, `accepted_at` | `status` : `queued`, `sent`, `dry_run`, `unconfirmed`, `failed`, `accepted` |
| **Job** | `account`, `lead` (nullable), `kind`, `payload` (JSON), `status`, `attempts`, `run_after`, `started_at`, `last_error` | `status` : `pending`, `running`, `done`, `failed`, `cancelled` |
| **ActionLog** | `account`, `action`, `at` | une ligne par action : permet les quotas horaires, journaliers et sur 7 jours glissants. `action` : `search_page`, `profile_view`, `company_check`, `invite` |
| **ActivityLog** | `account`, `lead` (cascade), `level`, `message` | `level` : `info`, `warn`, `alert`. Jamais de secret |
| **Exclusion** | `public_id_hash` (unique), `reason` | personnes à ne plus collecter ni inviter. Hash HMAC avec `APP_SECRET`, sans nom |
| **Setting** | `key`, `value` | clé API chiffrée |

## Statut et verdict d'un lead

`status`, la position dans le parcours :

```
invite_first   : collected -> invite_queued -> invited -> accepted
qualify_first  : collected -> extracted -> evaluated -> invite_queued -> invited -> accepted

vers skipped        : pré-tri ou contrôle négatif, profil inaccessible, déjà en relation, refus humain
vers invite_failed  : invitation impossible
```

`verdict`, l'avis sur la cible : écrit par `qualify` ou par un humain. En `invite_first`, il reste `none` jusqu'à l'acceptation. `qualify` ne change jamais le statut d'un lead déjà invité ou accepté.

Un humain peut toujours approuver un lead `skipped` ou changer un verdict. Approuver une invitation n'écrit pas de verdict : sinon la qualification après acceptation ne se lancerait jamais.

Leads que `approve_lead` accepte :

| | Humain | Automatique (`invite_mode=auto`) |
|---|---|---|
| `invite_first` | `collected`, `skipped`, `invite_failed`, `invite_queued` | `collected` |
| `qualify_first` | `extracted`, `evaluated`, `skipped`, `invite_failed`, `invite_queued` | `evaluated` avec verdict `qualified` |

## Schéma `ScenarioVersion.spec`

Un scénario est une **liste de critères configurables**. Aucun métier, aucun lieu et aucun scénario n'est codé en dur.

```json
{
  "summary": "Lead devs en France dont l'entreprise n'a pas de DevOps",
  "criteria": [
    {"id": "c1", "kind": "title", "label": "Lead développeur", "values": ["Lead Developer", "Lead Dev", "Tech Lead"], "required": true},
    {"id": "c2", "kind": "location", "label": "En France", "values": ["France"], "required": true},
    {"id": "c3", "kind": "profile_excludes", "label": "Pas de freelance", "values": ["freelance"], "required": true},
    {"id": "c4", "kind": "company_lacks_title", "label": "Pas de DevOps", "values": ["DevOps", "SRE"], "required": true},
    {"id": "c5", "kind": "free", "label": "Produit SaaS", "values": ["L'entreprise semble éditer un SaaS"], "required": false}
  ]
}
```

| `kind` | Rempli si | Coût |
|---|---|---|
| `title` | le poste **actuel** correspond à une des valeurs | aucun |
| `location` | le lieu correspond | aucun |
| `profile_contains` | une des valeurs figure dans le profil | aucun |
| `profile_excludes` | aucune des valeurs n'y figure | aucun |
| `company_has_title` | un membre visible de l'entreprise a ce poste | 1 visite |
| `company_lacks_title` | aucun membre visible n'a ce poste | 1 visite |
| `company_size` | effectif entre `min` et `max` (remplacent `values`) | 1 visite |
| `free` | question libre, jugée par l'IA sur le contenu du profil | IA |

`required: true` est éliminatoire. `false` ne joue que sur le score. Au moins un critère `title` est obligatoire, car il sert à construire les recherches.

Ce scénario n'est qu'un exemple. Autres cas à couvrir par la même structure : « fondateurs d'agences web à Lyon », « DRH d'entreprises de 50 à 200 personnes », « CTO dont l'entreprise a déjà un SRE ».

## Schéma `Lead.profile`

```json
{
  "full_name": "", "headline": "", "location": "", "about": "",
  "current_position": {"title": "", "company": "", "company_url": "", "since": ""},
  "experiences": [{"title": "", "company": "", "period": ""}],
  "connection": "none | pending | connected | unknown",
  "extracted_at": ""
}
```

Pas de photo, pas de coordonnées.

## Règles

- **Pas de double invitation** : une personne déjà invitée dans une autre campagne est ignorée (`public_id`).
- **Suppression** : supprimer un lead efface en cascade ses qualifications, invitation, jobs et journal, puis ajoute une `Exclusion`.
- **Conservation** : purge des leads de plus de 180 jours, sauf `keep=true`.
