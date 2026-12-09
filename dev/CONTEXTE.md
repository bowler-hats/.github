> Handover notes for maintainers, kept in French on purpose.

# Contexte — .github

À jour du 09/12/2026 (aucune version publiée : la manière de versionner arrive avec le kit, GH-3).

## Objet
Dépôt public `.github` de l'org `bowler-hats` : profil de l'org (`profile/`), politique de sécurité par défaut (`SECURITY.md`) et, par les PR suivantes, les pièces communes du système de règles des dépôts : la garde exigée sur chaque PR par un ruleset d'org (`garde.yml`, son script, ses configurations, ses cas d'attaque publics), le Check du dépôt (job `check`), puis la source du plugin `garde`, le texte du bloc `<!-- garde -->`, le kit de départ (`kit/`), le préréglage Renovate et les workflows réutilisables.

## Savoir
- Plan de pose du système de règles (lots 0.2, 0.4a, 0.4b, 2, 5, 7 ; corrections finales, qui priment) : `/mnt/project-files/github/remise-a-plat/plan-de-pose.md` (09/12) ; vérifié 09/12/2026
- Relevé de l'état des dépôts avant pose (CI, secrets, jobs à droits) : `/mnt/project-files/github/remise-a-plat/releve-pose.md` (09/12) ; vérifié 09/12/2026
- Garde, G1 à G11, niveaux, juge, verrou (section v7.1 en fin, qui prime) : `/mnt/project-files/github/remise-a-plat/cartes/carte-4-v7.md` (08/12) ; vérifié 09/12/2026
- Dépendances (G10) et correcteur : `/mnt/project-files/github/remise-a-plat/cartes/carte-5-finale.md` (08/12), `/mnt/project-files/github/remise-a-plat/cartes/carte-9-declencheur-design.md` (09/12) ; vérifié 09/12/2026
- Consignes de session et de fusion : `CLAUDE.md` (09/12) ; vérifié 09/12/2026

## Décisions
- Dépôt public : anglais, neutre (ni prénom, ni nom de dépôt privé, ni numéro de compte), messages de commit et corps de PR compris. Ces notes restent en français (lues par `passation.sh`).
- Toute modification passe par une PR fusionnée en squash ; jamais de poussée directe sur `main`, depuis lequel les rulesets d'org exigeront la garde (gestes 4 et 5 du plan, puis lot 6).
- Les sessions fusionnent au vert après relecture neuve, sauf une PR sensible (capacité nouvelle : droit d'écriture, `id-token`, secret, `secrets: inherit`, environnement, `runs-on` calculé, déclencheur à risque ; ou garde : workflow, script, configurations, exceptions, cas d'attaque, source du plugin), qui attend le mot du propriétaire dans le fil qui fusionne (décision du propriétaire du 08/12, carte 4).
- Réglages d'org, rulesets, environnements, secrets, variables et Console Claude : gestes du propriétaire. Tant que le dépôt n'a pas de check, la relecture neuve tient lieu de vert.
- Outils de passation (`dev/outils/passation.sh`, `dev/outils/verifier-memoires.sh`, `dev/outils/hooks/`) posés à chaque session depuis les skills et ignorés par git : le script de référence cite un prénom, interdit dans ce dépôt public.
