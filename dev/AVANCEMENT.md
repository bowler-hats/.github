> Maintainer backlog, kept in French on purpose.

# Registre d'avancement — .github

À jour du 09/12/2026.

Seule liste de ce qui reste à faire, à vérifier, à décider ou à surveiller (skill `passation`). Une ligne ne disparaît jamais : `fait JJ/MM : PR #N ; arrivé : <lieu>` (tant que ce dépôt n'a pas de versions), `abandonné : raison` ou `fusionné → ID`, et la PR qui la ferme la déplace en tête de `dev/AVANCEMENT-clos.md`. Pas de table des lots : chaque PR tient lieu de lot.

Légende. P0 sécurité ou perte, P1 fausse un résultat ou une décision, P2 fiabilité, P3 confort, P4 à l'occasion, V veille.

## Carte des fichiers

| Fichier | Rôle |
|---|---|
| `dev/AVANCEMENT.md` | source : seule liste de ce qui reste à faire |
| `dev/AVANCEMENT-clos.md` | archive : lignes closes du registre, plus récentes en tête |
| `dev/CONTEXTE.md` | source : objet, savoir, décisions |
| `CLAUDE.md`, `SECURITY.md`, `profile/` | source : consignes de session, politique de sécurité par défaut, profil de l'org |
| `passation.conf`, `.gitignore` | source : outillage de passation |
| `.github/workflows/garde.yml`, `garde/` | source : la garde (workflow exigé, script, configurations, exceptions, approbateurs, épingles des outils, bloc `<!-- garde -->` dans `garde/claude-block.md`, source du plugin `garde` : `garde/.claude-plugin/`, `garde/hooks/`) ; mode d'emploi `garde/README.md` |
| `.claude-plugin/marketplace.json` | source : place de marché des plugins de l'org (plugin `garde`, source `./garde`) |
| `garde/cases/`, `garde/tests/` | source : cas d'attaque publics et tests de la garde |
| `.github/workflows/check.yml` | source : Check du dépôt (job `check` : `common` et `version` en `$/`, `tests`) |
| `.github/workflows/release.yml` | source : version de ce dépôt après fusion (étiquette et version GitHub, `version.yml`) |
| `.github/workflows/version-check.yml`, `.github/workflows/version-plan.yml`, `.github/workflows/version.yml`, `.github/workflows/image-build.yml`, `.github/workflows/image-scan.yml`, `.github/workflows/image.yml`, `.github/workflows/deliver.yml`, `release/` | source : réutilisables Version, Image, Livraison (règle 7) et leurs scripts, appelés par chaque dépôt à une empreinte ; sensibles pour la garde (`SHARED`) ; mode d'emploi `release/README.md` |
| `.changie.yaml`, `.changes/`, `CHANGELOG.md`, `tools/` | source : versions de ce dépôt (copies du kit pour `.changie.yaml`, `tools/changie.sh`, `tools/pret.sh` ; `tools/pret.conf` propre : chemins non livrés) |
| `.github/workflows/common-check.yml` | source : contrôle commun réutilisable (règle 4 : gitleaks, actionlint, zizmor), appelé par le `check` de chaque dépôt à une empreinte |
| `renovate-config.json` | source : préréglage Renovate commun de l'org (règle 5) |
| `renovate.json` | source : configuration Renovate de ce dépôt (étend le préréglage) |
| `kit/` | source : kit de départ des dépôts (`template/` copié à la création, dont l'appel du contrôle commun et de la version, `release.yml`, modèle de licence, tests de `pret.sh`, du motif de `check` et des copies de ce dépôt) ; mode d'emploi `kit/README.md` |
| `CONTRIBUTING.md` | source : note d'org sur les contributions (règle 2) |

## Lignes

| ID | Ligne | P | Qui | Coût | Lot | Statut |
|---|---|---|---|---|---|---|
| GH-4 | Essais décisifs du lot 2 (après les gestes 3, 4 et 5 du propriétaire ; dépôts d'essai ajoutés au fil) : 4-E1 ter, 4-E2, 4-E19, dans cet ordre ; rapport `essais-decisifs.md` dans le dossier de conception | P0 | Claude | ≈ 2 h | — | ouvert : attend la fusion de la PR #3 et la séance 1b ; 4-E1 ter confirme aussi que `GITHUB_WORKFLOW_REF` et `GITHUB_WORKFLOW_SHA` valent `job.workflow_ref` et `job.workflow_sha` dans un workflow exigé (la garde s'y fie ; sinon source refusée, garde rouge partout) |
| GH-5 | Lot 5, semaine à blanc : 4-E5 dans les deux dépôts pilotes du plan avec 4-E8, 4-E16 (sur ce dépôt, sous `garde-essai`, PR jamais fusionnées), 4-E17, 4-E18, 4-E18 bis, 9-E7, 5-E2, 5-E4, 4-E3 ; G5 rejoué pour clore 4-E15 | P1 | Claude | ≈ 1 semaine | — | ouvert : après GH-4, le lot 3 et le sous-lot 0.7 |
| GH-6 | Lot 7 : règle de la garde « auteur = correcteur, au moins jugée » (carte 9) | P2 | Claude | ≈ 1 h | — | ouvert : après les lots 4 et 6 et le geste 14 bis ; tombe si 4-E1 ter échoue (lot 2, « Décision ») |
| GH-7 | Renovate sur ce dépôt (geste 14 du propriétaire, lot 1b) : vérifier tableau de bord ou branche `renovate/` ; préréglage et `renovate.json` posés par la PR #4 (pas de PR d'accueil attendue) | P2 | Claude | ≈ 15 min | — | ouvert : attend le geste 14 |
| GH-8 | Lot P sur ce dépôt : règle 2 (fichiers du `kit/` absents), règle 4 (le `check` appelle le contrôle commun), règle 7 (changie et CHANGELOG `## vX.Y.Z (date)`) ; critères du lot P du plan | P2 | Claude | ≈ 30 min | — | ouvert : règles 4 et 7 posées par la PR #16 (contrôle commun et version en `$/`, changie, `tools/pret.sh`, `release.yml`) ; reste la règle 2 (fichiers du `kit/` absents), après le lot 3 et le lot C |
| GH-9 | Garde : audits zizmor en ligne (jeton) et contrôle des empreintes d'actions contre leurs étiquettes, reportés de la v1 ; les audits en ligne repèrent aussi les commits imposteurs | P2 | Claude | ≈ 2 h | — | ouvert : après GH-5 ; PR sensible |
| GH-10 | Garde : fichiers lancés par les jobs à droits repérés par heuristique (README, « Limits ») ; à revoir si un rejeu ou un cas trouve un lancement non lu ; barrière durable : sous-lot 0.7 du plan (jobs à droits sans code du dépôt) | P2 | Claude | ≈ 30 min par revue | — | veille : jusqu'au sous-lot 0.7 |
| GH-11 | Contrôle commun (règle 4) sans `passation.sh --strict` : le script des skills cite un prénom, il est git-ignoré dans les dépôts publics et aucune CI ne l'a ; il faut un script sans prénom, publiable, avant de l'ajouter au réutilisable | P2 | Claude | ≈ 30 min après le script | — | ouvert : attend un `passation.sh` publiable (fil des skills, prévenu le 09/12) |
| GH-12 | Préréglage : `config:recommended` ignore `**/tests/**` ; les dépôts qui suivent un `package.json` sous `tests/` (deux dépôts relevés, dans `dev/tests/`) le surchargent par `ignorePaths` dans leur `renovate.json` au lot P | P3 | Claude | ≈ 10 min par dépôt | — | ouvert : à dire aux fils de ces dépôts au lot P |
| GH-13 | `pret.sh` du kit écrit avant l'essai de la voie D dans le dépôt pilote du plan (sous-lot 0.3, qui le reprend du kit) : à revoir sur les mesures de cet essai (collisions, relance du juge et liste des check-runs après relance, passage en prête par REST, messages réels des refus de fusion) et sur 4-E19 ; reste connu : une PR passée en prête à la main avant `pret.sh` garde un check exigé sauté en brouillon compté réussi (lire l'heure de l'événement `ready_for_review` si besoin) | P2 | Claude | ≈ 30 min | — | ouvert : après le sous-lot 0.3 et GH-4 |
| GH-15 | Binaires de la garde (`garde/tools.env` : gitleaks, actionlint, versions et SHA-256) non suivis par Renovate, ni l'image Trivy des `image*.yml` (`TRIVY_IMAGE`, même valeur dans les trois, tenue par un test, version et empreinte) : personne ne les fait monter ; poser un gestionnaire Renovate (regex, sans fusion seule, empreinte recalculée par une session) ou une revue mensuelle | P3 | Claude | ≈ 30 min | — | ouvert |
| GH-16 | Deux dépôts relevés le 09/12 ont un `automergeSchedule` sans `platformAutomerge: false` : la fusion par la plateforme ne suit pas cet horaire ; le préréglage pose `platformAutomerge: false`, donc réglé quand ils l'étendent (lot P) ; d'ici là, à dire à leurs fils | P2 | Claude | ≈ 10 min | — | ouvert : signalé au coordinateur le 09/12 |
| GH-18 | Garde : actionlint lance le shellcheck et le pyflakes de l'image du runner, sans épingle : leur version change avec l'image, et un rejeu local sans shellcheck est moins strict que la CI ; épingler shellcheck (empreinte) dans `install-tools.sh` et le passer à actionlint | P3 | Claude | ≈ 30 min | — | ouvert : PR sensible (outils de la garde) |
| GH-20 | Garde : les deux motifs ignorés de `garde/config/actionlint.yaml` (forme `$/` de GitHub, GH-17) sont à retirer quand actionlint la connaîtra ; à chaque montée d'actionlint (GH-15), essayer sans eux | V | Claude | ≈ 10 min | — | veille : actionlint 1.7.12 ne la connaît pas (09/12) ; tant qu'ils restent, actionlint ne contrôle ni l'existence ni les entrées d'un réutilisable appelé en `$/` (la CI du dépôt appelant le voit à l'exécution) |
| GH-21 | Voie courte du `check` (décision 3 bis : quand seul le numéro a changé depuis le dernier vert, Check prend une voie courte) : ni le kit ni les réutilisables ne l'ont ; aujourd'hui le commit de version relance tout le `check` | P3 | Claude | ≈ 1 h | — | ouvert : à poser dans le motif du kit quand un dépôt pilote mesure le coût du double passage |
| GH-22 | Versions immuables : réglage de l'organisation « immutable releases » à activer par le propriétaire (geste de réglage) ; tant qu'il est coupé, une version publiée par `version.yml` peut être modifiée, et le job `release` le signale par un avertissement (champ `immutable` de la version) | P2 | propriétaire | ≈ 2 min | — | ouvert : à vérifier sur la première version publiée (v0.1.0 de ce dépôt) |
| GH-23 | PR Renovate qui touchent un chemin livré : le contrôle de version les laisse rouges tant que `tools/pret.sh` n'a pas écrit leur commit de version, donc elles ne fusionnent pas seules (décision 3 bis : une session les finit) ; à revoir si leur nombre pèse (un workflow qui écrirait ce commit pour les PR de Renovate) | P3 | Claude | ≈ 1 h | — | ouvert : à mesurer sur le premier dépôt pilote |
| GH-24 | Réutilisables, cas rares relevés par la relecture de la PR E : le `release` d'un dépôt étiquette même si le `check` du push a échoué (la PR, à jour avec sa base, était verte) ; `deliver` relancé sur un ancien run réécrit une version plus ancienne (en avance rapide) ; la concurrence `version-release` peut remplacer un run en attente ; en `pull_request`, `base.sha` d'une relance peut être périmé (seule « branche à jour » le couvre) ; `deliver` accepte toute branche existante autre que la branche par défaut (une branche de pages serait remplacée, en avance rapide) | P3 | Claude | ≈ 1 h | — | ouvert : à traiter avec le premier dépôt qui publie |
| GH-25 | Garde : la règle `SHARED` ne couvre pas les fichiers du kit que lisent les réutilisables (`kit/template/tools/pret.conf`, `NOT_DELIVERED` de repli de `version-check.sh` ; `kit/template/.changie.yaml` et `kit/template/.changes/header.tpl.md`, comparés à l'adoption) : leur changement n'est que « jugé » | P2 | Claude | ≈ 30 min | — | ouvert : PR de garde, après la PR #16 |
| GH-26 | Adoption de changie par un dépôt dont le `CHANGELOG.md` a déjà des versions : elle se fait dans une PR qui ne livre rien, avec `.changes/vX.Y.Z.md` de sa dernière version, sinon le contrôle refuse (« not above ») ; à écrire dans la marche du lot P et dans le kit | P2 | Claude | ≈ 20 min | — | ouvert : au lot P |
