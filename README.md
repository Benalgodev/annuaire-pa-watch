# annuaire-pa-watch

[![Veille](https://github.com/Benalgodev/annuaire-pa-watch/actions/workflows/watch.yml/badge.svg)](https://github.com/Benalgodev/annuaire-pa-watch/actions)

Chaque lundi, une GitHub Action récupère les deux **listes officielles** publiées par la DGFiP (plateformes agréées immatriculées, et opérateurs en attente des tests d'interopérabilité), les fusionne en CSV et inscrit dans `CHANGELOG.md` ce qui a changé : nouvelles plateformes, retraits, passage d'une liste à l'autre.

## Pourquoi

Une entreprise doit choisir sa plateforme agréée et un éditeur ERP doit savoir avec quelles plateformes il interopère. La liste évolue au fil des immatriculations ; personne n'en garde l'historique. Ce dépôt en est le journal.

## Comment ça marche

Le dépôt applique le principe du *git scraping* : chaque passage du robot enregistre l'état de la liste dans un commit signé `github-actions[bot]`. L'historique Git devient l'historique de la liste. `git log -p data/plateformes.csv` montre qui est entré, sorti ou a changé de statut, et à quelle date, sans base de données.

```
impots.gouv.fr ──▶ watch/fetch.py ──▶ data/*.csv + CHANGELOG.md ──▶ commit du robot
   (lundi 6h17)     détection du fichier, normalisation, diff
```

Les commits du robot sont des données. Le code est versionné à part, dans des commits signés par l'auteur.

## Données

- `data/plateformes.csv` : dernière version des deux listes ; la colonne `Liste` indique l'origine
- `data/meta.json` : date de capture et fichiers sources
- `CHANGELOG.md` : historique des changements

Les fichiers officiels ne contiennent ni SIREN ni numéro d'immatriculation : une plateforme est suivie par son nom commercial. Un changement de nom apparaît donc comme un retrait et un ajout.

Source : impots.gouv.fr. Les données restent celles de l'administration ; ce dépôt n'en modifie pas le contenu.
