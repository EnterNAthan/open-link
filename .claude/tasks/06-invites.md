# Brique 06 : invitations

**Objectif** : envoyer une demande de relation sans note, une seule fois par personne, et savoir si elle est vraiment partie.

**Prérequis** : brique 00 fusionnée ; captures `profile_*`, `invite_modal` et `connections`. Sans elles, s'arrêter.

**À lire** : `docs/SAFETY-LIMITS.md`, `docs/CONTRACTS.md`, ADR-010, leçons L-001 et L-002.

**Fichiers autorisés** : `openprospect/invites/`, sections `INVITE` et `CONNECTIONS` de `selectors.py`, `tests/invites/`.

`parse_profile` (brique 02) et `precheck` (brique 04) sont écrites en parallèle : les simuler dans les tests. La brique 07 les branche.

## Parcours de `send_invite`

- [ ] **1. Revérifier en base** : invitation toujours `queued`, personne non exclue, campagne active. Sinon, terminer sans ouvrir la page.
- [ ] **2. Ouvrir et lire le profil**, puis vérifier que c'est la bonne personne (identifiant dans l'URL).
- [ ] **3. Lire l'état** dans l'en-tête du profil uniquement. Les suggestions de la page ont aussi des boutons « Se connecter » : en cliquer un inviterait la mauvaise personne.
  - En attente : marquer `sent`, sans rien cliquer (cas d'une reprise après crash).
  - Déjà en relation : lead `skipped`, sans qualification.
- [ ] **3 bis. Contrôler avant d'inviter**, seulement si `Lead.profile` était vide. Extraire le profil, l'enregistrer et appliquer `precheck`, dans la même transaction.
  - `not_met` : lead `skipped` avec la raison, invitation `failed`, aucun clic.
  - `unknown` : continuer si un humain a validé (`invite_mode=manual`) ; en `auto`, lead `skipped` avec la raison.
  - Profil déjà lu : un humain ou `qualify` a déjà décidé, ne pas recontrôler.
- [ ] **4. Trouver « Se connecter »** : bouton direct, sinon menu « Plus ». Le libellé accessible doit correspondre au nom du lead quand il contient un nom.
- [ ] **5. `DRY_RUN`** : s'arrêter avant le clic sur « Se connecter », car certains profils envoient l'invitation sans fenêtre. Invitation `dry_run` ; le lead revient à `collected` (`invite_first`) ou `evaluated` (`qualify_first`), pour pouvoir être validé de nouveau en mode réel.
- [ ] **6. Enregistrer `invite`** avec `limits.record`, **cliquer**, puis « Envoyer sans note » si la fenêtre apparaît. Si LinkedIn demande l'email de la personne : fermer et `SkipLead`.
- [ ] **7. Vérifier** : limite d'invitations détectée, `BlockedError(INVITE_LIMIT)` ; état « En attente » visible, `sent` ; sinon recharger **une fois**. Toujours pas confirmé : `unconfirmed`, avec alerte. **Jamais de nouvel essai automatique après un clic d'envoi.**
- [ ] **8. Bouton absent** : nouvel essai un autre jour, `invite_failed` après 3 essais.

## `check_acceptances`

- [ ] **9.** Lire la première page des relations récentes. Passer en `accepted` les leads invités qui y figurent, et retourner un `qualify` pour ceux dont le verdict est `none`. Une seule page par jour.

## Tests obligatoires

- Bouton direct, menu « Plus », fenêtre sans note, déjà invité, déjà en relation.
- Page avec suggestions : seul le bouton de l'en-tête est cliqué.
- Contrôle négatif : aucun clic, aucune action `invite` enregistrée, profil conservé.
- Contrôle inconnu : invité en manuel, écarté en automatique.
- Lead écarté puis approuvé par un humain : invité sans nouveau contrôle.
- Acceptation : un seul `qualify` créé, même si la page est relue le lendemain.
- `DRY_RUN` : aucun clic d'envoi, vérifié par un compteur dans la page de test.
- Crash simulé après l'envoi, puis reprise : aucune seconde invitation.
- Limite atteinte : `BlockedError`. Non confirmé : aucun nouvel essai.
- Chaque cas en français et en anglais.

## Interdits

`click(force=True)`. Cliquer un bouton hors de l'en-tête, du menu « Plus » ou de la fenêtre. Ajouter une note. Copier le code d'OpenOutreach. Accès à LinkedIn par l'agent.

## Terminé quand

Tests et ruff passent. Le compte rendu donne la procédure du premier envoi réel : une personne choisie par Nathan, validée à la main, vérifiée dans LinkedIn.
