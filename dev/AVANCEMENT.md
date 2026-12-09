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
| `.github/workflows/garde.yml`, `garde/` | source : la garde (workflow exigé, script, configurations, exceptions, approbateurs, épingles des outils) ; mode d'emploi `garde/README.md` |
| `garde/cases/`, `garde/tests/` | source : cas d'attaque publics et tests de la garde |
| `.github/workflows/check.yml` | source : Check du dépôt (job `check`) |
| `.github/workflows/common-check.yml` | source : contrôle commun réutilisable (règle 4 : gitleaks, actionlint, zizmor), appelé par le `check` de chaque dépôt à une empreinte |
| `renovate-config.json` | source : préréglage Renovate commun de l'org (règle 5) |
| `renovate.json` | source : configuration Renovate de ce dépôt (étend le préréglage) |
| `kit/` | source : kit de départ des dépôts (`template/` copié à la création, dont l'appel du contrôle commun, modèle de licence, tests de `pret.sh` et du motif de `check`) ; mode d'emploi `kit/README.md` |
| `CONTRIBUTING.md` | source : note d'org sur les contributions (règle 2) |

## Lignes

| ID | Ligne | P | Qui | Coût | Lot | Statut |
|---|---|---|---|---|---|---|
| GH-3 | Lot 0.4b : source du plugin `garde`, texte du bloc `<!-- garde -->`, `kit/` (dont `pret.sh` repris après la voie D, et la manière de versionner ce dépôt), préréglage Renovate (règle 5), workflows réutilisables (règles 4 et 7) | P1 | Claude | ≈ 1 j | — | en cours (09/12 15:13) : découpé en 5 PR (critères : `/mnt/project-files/github/remise-a-plat/lot-0.4b/criteres.md`) ; A préréglage Renovate et `renovate.json` de ce dépôt (PR #4) ; B kit, `pret.sh` et note sur les contributions (PR #5) ; C contrôle commun réutilisable `.github/workflows/common-check.yml` et appel du kit (PR #6) ; reste D plugin `garde`, texte du bloc, GH-14, GH-17 et GH-19 (sensible), E réutilisables Version, Image, Livraison (sensible) |
| GH-4 | Essais décisifs du lot 2 (après les gestes 3, 4 et 5 du propriétaire ; dépôts d'essai ajoutés au fil) : 4-E1 ter, 4-E2, 4-E19, dans cet ordre ; rapport `essais-decisifs.md` dans le dossier de conception | P0 | Claude | ≈ 2 h | — | ouvert : attend la fusion de la PR #3 et la séance 1b ; 4-E1 ter confirme aussi que `GITHUB_WORKFLOW_REF` et `GITHUB_WORKFLOW_SHA` valent `job.workflow_ref` et `job.workflow_sha` dans un workflow exigé (la garde s'y fie ; sinon source refusée, garde rouge partout) |
| GH-5 | Lot 5, semaine à blanc : 4-E5 dans les deux dépôts pilotes du plan avec 4-E8, 4-E16 (sur ce dépôt, sous `garde-essai`, PR jamais fusionnées), 4-E17, 4-E18, 4-E18 bis, 9-E7, 5-E2, 5-E4, 4-E3 ; G5 rejoué pour clore 4-E15 | P1 | Claude | ≈ 1 semaine | — | ouvert : après GH-4, le lot 3 et le sous-lot 0.7 |
| GH-6 | Lot 7 : règle de la garde « auteur = correcteur, au moins jugée » (carte 9) | P2 | Claude | ≈ 1 h | — | ouvert : après les lots 4 et 6 et le geste 14 bis ; tombe si 4-E1 ter échoue (lot 2, « Décision ») |
| GH-7 | Renovate sur ce dépôt (geste 14 du propriétaire, lot 1b) : vérifier tableau de bord ou branche `renovate/` ; préréglage et `renovate.json` posés par la PR #4 (pas de PR d'accueil attendue) | P2 | Claude | ≈ 15 min | — | ouvert : attend le geste 14 |
| GH-8 | Lot P sur ce dépôt : règle 2 (fichiers du `kit/` absents), règle 4 (le `check` appelle le contrôle commun), règle 7 (changie et CHANGELOG `## vX.Y.Z (date)`) ; critères du lot P du plan | P2 | Claude | ≈ 1 h | — | ouvert : après le lot 3, GH-3 et le lot C |
| GH-9 | Garde : audits zizmor en ligne (jeton) et contrôle des empreintes d'actions contre leurs étiquettes, reportés de la v1 ; les audits en ligne repèrent aussi les commits imposteurs | P2 | Claude | ≈ 2 h | — | ouvert : après GH-5 ; PR sensible |
| GH-10 | Garde : fichiers lancés par les jobs à droits repérés par heuristique (README, « Limits ») ; à revoir si un rejeu ou un cas trouve un lancement non lu ; barrière durable : sous-lot 0.7 du plan (jobs à droits sans code du dépôt) | P2 | Claude | ≈ 30 min par revue | — | veille : jusqu'au sous-lot 0.7 |
| GH-11 | Contrôle commun (règle 4) sans `passation.sh --strict` : le script des skills cite un prénom, il est git-ignoré dans les dépôts publics et aucune CI ne l'a ; il faut un script sans prénom, publiable, avant de l'ajouter au réutilisable | P2 | Claude | ≈ 30 min après le script | — | ouvert : attend un `passation.sh` publiable (fil des skills, prévenu le 09/12) |
| GH-12 | Préréglage : `config:recommended` ignore `**/tests/**` ; les dépôts qui suivent un `package.json` sous `tests/` (deux dépôts relevés, dans `dev/tests/`) le surchargent par `ignorePaths` dans leur `renovate.json` au lot P | P3 | Claude | ≈ 10 min par dépôt | — | ouvert : à dire aux fils de ces dépôts au lot P |
| GH-13 | `pret.sh` du kit écrit avant l'essai de la voie D dans le dépôt pilote du plan (sous-lot 0.3, qui le reprend du kit) : à revoir sur les mesures de cet essai (collisions, relance du juge et liste des check-runs après relance, passage en prête par REST, messages réels des refus de fusion) et sur 4-E19 ; reste connu : une PR passée en prête à la main avant `pret.sh` garde un check exigé sauté en brouillon compté réussi (lire l'heure de l'événement `ready_for_review` si besoin) | P2 | Claude | ≈ 30 min | — | ouvert : après le sous-lot 0.3 et GH-4 |
| GH-14 | Garde : le préréglage `renovate-config.json` n'est pas gardé (G7 ne lit que le fichier Renovate du dépôt, et le préréglage n'est pas dans la logique de la garde) : une PR de ce dépôt qui baisse son délai serait ordinaire et fusionnée au vert pour toute l'org ; lui appliquer le plancher de G7 (délai baissé bloqué, autre changement jugé), avec un cas d'attaque public | P1 | Claude | ≈ 1 h | — | ouvert : dans la PR D du lot 0.4b (sensible) |
| GH-15 | Binaires de la garde (`garde/tools.env` : gitleaks, actionlint, versions et SHA-256) non suivis par Renovate : personne ne les fait monter ; poser un gestionnaire Renovate (regex, sans fusion seule, empreinte recalculée par une session) ou une revue mensuelle | P3 | Claude | ≈ 30 min | — | ouvert |
| GH-16 | Deux dépôts relevés le 09/12 ont un `automergeSchedule` sans `platformAutomerge: false` : la fusion par la plateforme ne suit pas cet horaire ; le préréglage pose `platformAutomerge: false`, donc réglé quand ils l'étendent (lot P) ; d'ici là, à dire à leurs fils | P2 | Claude | ≈ 10 min | — | ouvert : signalé au coordinateur le 09/12 |
| GH-17 | Garde : zizmor (audit `self-repository`) bloque un appel local `./…`, et actionlint 1.7.12, dernière version, refuse la forme `$/…` que GitHub recommande depuis juillet 2026 (seule forme compatible avec l'épinglage exigé) : un dépôt qui appelle sa propre action ou son réutilisable est bloqué dans les deux cas ; accepter `$/` dans la configuration actionlint de la garde (motif d'erreur ignoré, avec cas d'attaque), puis faire appeler le contrôle commun par le `check` de ce dépôt en `$/` (premier essai du réutilisable en CI, puis à chaque PR) et retirer l'étape d'outils en double | P2 | Claude | ≈ 45 min | — | ouvert : dans la PR D du lot 0.4b (sensible) ; à retirer quand actionlint connaîtra `$/` |
| GH-18 | Garde : actionlint lance le shellcheck et le pyflakes de l'image du runner, sans épingle : leur version change avec l'image, et un rejeu local sans shellcheck est moins strict que la CI ; épingler shellcheck (empreinte) dans `install-tools.sh` et le passer à actionlint | P3 | Claude | ≈ 30 min | — | ouvert : PR sensible (outils de la garde) |
| GH-19 | Plugin `garde` (PR D) : son crochet sur `git push` ne voit pas la poussée faite dans `tools/pret.sh` ; le crochet doit aussi viser `tools/pret.sh`, ou `pret.sh` lancer lui-même l'analyse de la garde avant de pousser quand les outils sont là | P2 | Claude | ≈ 20 min | — | ouvert : dans la PR D du lot 0.4b (sensible) |
