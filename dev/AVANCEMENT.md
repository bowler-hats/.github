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

## Lignes

| ID | Ligne | P | Qui | Coût | Lot | Statut |
|---|---|---|---|---|---|---|
| GH-3 | Lot 0.4b : source du plugin `garde`, texte du bloc `<!-- garde -->`, `kit/` (dont `pret.sh` repris après la voie D, et la manière de versionner ce dépôt), préréglage Renovate (règle 5), workflows réutilisables (règles 4 et 7) | P1 | Claude | ≈ 1 j | — | ouvert : après GH-2 |
| GH-4 | Essais décisifs du lot 2 (après les gestes 3, 4 et 5 du propriétaire ; dépôts d'essai ajoutés au fil) : 4-E1 ter, 4-E2, 4-E19, dans cet ordre ; rapport `essais-decisifs.md` dans le dossier de conception | P0 | Claude | ≈ 2 h | — | ouvert : attend la fusion de la PR #3 et la séance 1b ; 4-E1 ter confirme aussi que `GITHUB_WORKFLOW_REF` et `GITHUB_WORKFLOW_SHA` valent `job.workflow_ref` et `job.workflow_sha` dans un workflow exigé (la garde s'y fie ; sinon source refusée, garde rouge partout) |
| GH-5 | Lot 5, semaine à blanc : 4-E5 dans les deux dépôts pilotes du plan avec 4-E8, 4-E16 (sur ce dépôt, sous `garde-essai`, PR jamais fusionnées), 4-E17, 4-E18, 4-E18 bis, 9-E7, 5-E2, 5-E4, 4-E3 ; G5 rejoué pour clore 4-E15 | P1 | Claude | ≈ 1 semaine | — | ouvert : après GH-4, le lot 3 et le sous-lot 0.7 |
| GH-6 | Lot 7 : règle de la garde « auteur = correcteur, au moins jugée » (carte 9) | P2 | Claude | ≈ 1 h | — | ouvert : après les lots 4 et 6 et le geste 14 bis ; tombe si 4-E1 ter échoue (lot 2, « Décision ») |
| GH-7 | Renovate sur ce dépôt (geste 14 du propriétaire, lot 1b) : vérifier tableau de bord ou branche `renovate/` ; le préréglage vient avec GH-3 | P2 | Claude | ≈ 15 min | — | ouvert : attend le geste 14 |
| GH-8 | Lot P sur ce dépôt : règle 2 (fichiers du `kit/` absents), règle 4 (le `check` appelle le contrôle commun), règle 5 (`renovate.json` avec l'`extends` du préréglage), règle 7 (changie et CHANGELOG `## vX.Y.Z (date)`) ; critères du lot P du plan | P2 | Claude | ≈ 1 h | — | ouvert : après le lot 3, GH-3 et le lot C |
| GH-9 | Garde : audits zizmor en ligne (jeton) et contrôle des empreintes d'actions contre leurs étiquettes, reportés de la v1 ; les audits en ligne repèrent aussi les commits imposteurs | P2 | Claude | ≈ 2 h | — | ouvert : après GH-5 ; PR sensible |
| GH-10 | Garde : fichiers lancés par les jobs à droits repérés par heuristique (README, « Limits ») ; à revoir si un rejeu ou un cas trouve un lancement non lu ; barrière durable : sous-lot 0.7 du plan (jobs à droits sans code du dépôt) | P2 | Claude | ≈ 30 min par revue | — | veille : jusqu'au sous-lot 0.7 |
