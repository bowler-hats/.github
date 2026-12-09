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

## Lignes

| ID | Ligne | P | Qui | Coût | Lot | Statut |
|---|---|---|---|---|---|---|
| GH-2 | Garde v1 (lot 0.4a du plan de pose) : `.github/workflows/garde.yml` exigé depuis `main`, lecture de ses fichiers à `job.workflow_sha` et contrôle de `job.workflow_ref`, outils (gitleaks, actionlint, zizmor), affaiblissements, noyau, classement ordinaire / jugée / sensible, juge par l'API (WIF), verrou `Owner-approval`, cas d'attaque publics ; Check du dépôt sous un job `check` | P0 | Claude | ≈ 1 j | — | ouvert : prérequis de la séance 1b (geste 5) |
| GH-3 | Lot 0.4b : source du plugin `garde`, texte du bloc `<!-- garde -->`, `kit/` (dont `pret.sh` repris après la voie D, et la manière de versionner ce dépôt), préréglage Renovate (règle 5), workflows réutilisables (règles 4 et 7) | P1 | Claude | ≈ 1 j | — | ouvert : après GH-2 |
| GH-4 | Essais décisifs du lot 2 (après les gestes 3, 4 et 5 du propriétaire ; dépôts d'essai ajoutés au fil) : 4-E1 ter, 4-E2, 4-E19, dans cet ordre ; rapport `essais-decisifs.md` dans le dossier de conception | P0 | Claude | ≈ 2 h | — | ouvert : attend GH-2 fusionné et la séance 1b |
| GH-5 | Lot 5, semaine à blanc : 4-E5 dans les deux dépôts pilotes du plan avec 4-E8, 4-E16 (sur ce dépôt, sous `garde-essai`, PR jamais fusionnées), 4-E17, 4-E18, 4-E18 bis, 9-E7, 5-E2, 5-E4, 4-E3 ; G5 rejoué pour clore 4-E15 | P1 | Claude | ≈ 1 semaine | — | ouvert : après GH-4, le lot 3 et le sous-lot 0.7 |
| GH-6 | Lot 7 : règle de la garde « auteur = correcteur, au moins jugée » (carte 9) | P2 | Claude | ≈ 1 h | — | ouvert : après les lots 4 et 6 et le geste 14 bis ; tombe si 4-E1 ter échoue (lot 2, « Décision ») |
| GH-7 | Renovate sur ce dépôt (geste 14 du propriétaire, lot 1b) : vérifier tableau de bord ou branche `renovate/` ; le préréglage vient avec GH-3 | P2 | Claude | ≈ 15 min | — | ouvert : attend le geste 14 |
| GH-8 | Lot P sur ce dépôt : règle 2 (fichiers du `kit/` absents), règle 4 (le `check` appelle le contrôle commun), règle 5 (`renovate.json` avec l'`extends` du préréglage), règle 7 (changie et CHANGELOG `## vX.Y.Z (date)`) ; critères du lot P du plan | P2 | Claude | ≈ 1 h | — | ouvert : après le lot 3, GH-3 et le lot C |
