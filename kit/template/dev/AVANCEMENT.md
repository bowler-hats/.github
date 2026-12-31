> Maintainer backlog, kept in French on purpose.

# Registre d'avancement — <nom du dépôt>

À jour du <JJ/MM/AAAA>.

Seule liste de ce qui reste à faire, à vérifier, à décider ou à surveiller (skill `passation`). Une ligne ne disparaît jamais : `fait JJ/MM : PR #N`, `abandonné : raison` ou `fusionné → ID`, et la PR qui la ferme la déplace en tête de `dev/AVANCEMENT-clos.md`. Pas de table des lots : chaque PR tient lieu de lot.

Légende. P0 sécurité ou perte, P1 fausse un résultat ou une décision, P2 fiabilité, P3 confort, P4 à l'occasion, V veille.

## Carte des fichiers

| Fichier | Rôle |
|---|---|
| `dev/AVANCEMENT.md` | source : seule liste de ce qui reste à faire |
| `dev/AVANCEMENT-clos.md` | archive : lignes closes du registre, plus récentes en tête |
| `dev/CONTEXTE.md` | source : objet, savoir, décisions |
| `CLAUDE.md`, `README.md` | source : consignes de session, présentation |
| `CHANGELOG.md`, `.changes/`, `.changie.yaml` | source : versions (changie) |
| `.github/workflows/` | source : contrôle et publication (appels aux workflows communs) |
| `tools/pret.sh`, `tools/pret.conf`, `tools/changie.sh` | source : mise en file, version et fusion d'une PR (kit de l'org) |
| `passation.conf`, `.gitignore`, `.npmrc`, `.claude/settings.json`, `renovate.json` | source : outillage |

## Lignes

| ID | Ligne | P | Qui | Coût | Lot | Statut |
|---|---|---|---|---|---|---|
