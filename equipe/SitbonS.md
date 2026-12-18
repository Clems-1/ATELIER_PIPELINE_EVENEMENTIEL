# Fiche individuelle — @SitbonS

> Copiez ce fichier en `equipe/<votre-login>.md` (séquence 0) et complétez-le au fil de l'atelier.
> Cette fiche compte dans votre note individuelle : soyez précis et honnête.

## Rôle(s)

CI & Ops

## Ce que j'ai livré

| PR | Titre | Issue fermée |
|---|---|---|
| #7 | chore(team): add SitbonS as CI & Ops | Refs #1 |
| #23 | feat(ops): scrape api and worker with dns_sd | #20 |
| #24 | feat(ops): provision pipeline dashboard with 10 panels | #21 |
| #25 | ci(ci): add build, trivy scan, e2e and ghcr push jobs | #22 |
| #27 | docs(docs): answer CI & Ops questions | #26 |
| #29 | fix(worker): add missing final newline (ruff W292) | #28 |

## Les reviews que j'ai faites

| PR relue | Ce que j'ai vérifié / proposé |
|---|---|
| #  | |

## Une difficulté rencontrée et comment je l'ai résolue

Pour mon inscription (0.3), ma première commande `sed` aurait cassé `EQUIPE.md` : dans le remplacement, `&` est remplacé par le texte trouvé (« CI & Ops » devenait « CI <motif> Ops »), et `.` sans `*` ne prenait qu'un caractère, donc `@LOGIN_OPS` restait et `hygiene` aurait refusé la PR. Corrigé avec `\&` et `.*`, puis vérifié avec `git diff --cached` et `./scripts/verifie-inscription.sh` avant le commit.

Côté CI : le job `push` est sauté sur les PR, et la boucle d'origine de `ci-ok` exigeait `success` partout, donc `ci-ok` aurait été rouge sur toutes les PR. J'ai séparé `push`, qui a le droit d'être `skipped`.

## Ce que j'ai appris d'un autre rôle

## Score `./scripts/check.sh <mon rôle>` en fin d'atelier

```text
(collez la sortie ici)
```
