> Closed lines of the maintainer backlog, kept in French on purpose.

# Registre d'avancement — lignes closes

Lignes fermées de `dev/AVANCEMENT.md`, déplacées ici par la PR qui les ferme, plus récentes en tête ; un identifiant n'existe qu'une fois sur les deux fichiers. Un sujet qui revient prend une ligne nouvelle au registre, qui cite l'ancienne.

## Lignes

| ID | Ligne | P | Qui | Coût | Lot | Statut |
|---|---|---|---|---|---|---|
| GH-30 | Garde : le juge rendait « unreadable answer » trois fois sur toute PR jugée ou sensible (PR #12 et #14) : `max_tokens` 1024 mangé par la réflexion adaptative, toujours active, de `claude-opus-5-5` | P1 | Claude | ≈ 30 min | — | fait 10/12 : PR #15 ; arrivé : `garde/README.md` (juge : schéma JSON, place pour la réflexion, raison d'arrêt) |
| GH-19 | Plugin `garde` (PR D) : son crochet sur `git push` ne voit pas la poussée faite dans `tools/pret.sh` ; le crochet doit aussi viser `tools/pret.sh`, ou `pret.sh` lancer lui-même l'analyse de la garde avant de pousser quand les outils sont là | P2 | Claude | ≈ 20 min | — | fait 09/12 : PR #7 ; arrivé : `garde/hooks/garde_hook.py` (`pret.sh` reconnu comme une poussée de la branche courante) |
| GH-14 | Garde : le préréglage `renovate-config.json` n'est pas gardé (G7 ne lit que le fichier Renovate du dépôt, et le préréglage n'est pas dans la logique de la garde) : une PR de ce dépôt qui baisse son délai serait ordinaire et fusionnée au vert pour toute l'org ; lui appliquer le plancher de G7 (délai baissé bloqué, autre changement jugé), avec un cas d'attaque public | P1 | Claude | ≈ 1 h | — | fait 09/12 : PR #7 ; arrivé : `garde/README.md` (G7, préréglage tenu à son plancher ; cas `garde/cases/preset-*.yml`) |
| GH-2 | Garde v1 (lot 0.4a du plan de pose) : `.github/workflows/garde.yml` exigé depuis `main`, lecture de ses fichiers à `job.workflow_sha` et contrôle de `job.workflow_ref`, outils (gitleaks, actionlint, zizmor), affaiblissements, noyau, classement ordinaire / jugée / sensible, juge par l'API (WIF), verrou `Owner-approval`, cas d'attaque publics ; Check du dépôt sous un job `check` | P0 | Claude | ≈ 1 j | — | fait 09/12 : PR #3 ; arrivé : `garde/README.md` |
| GH-1 | Consignes de session (lot 0.2 du plan de pose) : `CLAUDE.md` en anglais (PR exigée, fusion au vert par la session sauf PR sensible, mot du propriétaire), notes de passation (`dev/`, `passation.conf`) | P1 | Claude | ≈ 1 h | — | fait 09/12 : PR #2 ; arrivé : `CLAUDE.md` |
