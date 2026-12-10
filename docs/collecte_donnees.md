# Collecte des données : mode d'emploi

À lancer depuis la racine du projet, avec Python 3.10 ou plus récent.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate     Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
```

## 1. Prix (Banque mondiale)

Le fichier est téléchargé automatiquement depuis la [Release GitHub du dépôt](https://github.com/Jenovickbg/agri-prix-climat-rdc/releases/tag/donnees-2026-11-18) (empreinte SHA-256 vérifiée), sauf s'il est déjà présent dans `data/landing/` :

```bash
python -m orchestration.ingestion.food_prices
```

Résultat attendu : `OK : 51863 lignes, 133 colonnes, 217 marchés` (216 marchés réels plus la ligne « Market Average »).

Le site de la Banque mondiale refuse les téléchargements automatiques (erreur 500) : c'est pourquoi le ZIP d'origine, non modifié, est republié dans la Release, avec attribution. Le lien et l'empreinte attendue sont dans `config/sources.yaml`.

## 2. Météo (NASA POWER)

Essai sur 3 marchés :

```bash
python -m orchestration.ingestion.nasa_power --limit 3
```

Puis les 216 marchés (environ 10 à 20 minutes, selon la connexion) :

```bash
python -m orchestration.ingestion.nasa_power
```

Si la connexion coupe ou si des marchés échouent, **relancer simplement la même commande** : les marchés déjà téléchargés sont sautés.

## 3. Rapport de qualité

```bash
python -m orchestration.ingestion.profile_data
```

Met à jour `docs/qualite_donnees.md`. La section météo doit afficher `Marchés téléchargés : 216 / 216` et environ 1 571 184 lignes.

## 4. Tests

```bash
python -m pytest -q tests
```

Avec `make` installé, `make data` enchaîne les étapes 1 à 3 et `make test` lance les tests.

## Dans le pipeline

Ce mode d'emploi sert au développement et au diagnostic. En exploitation, ces mêmes scripts sont appelés par le
DAG Airflow `pipeline_prix_climat` (prix, puis météo), qui envoie ensuite les Parquet dans Google Cloud Storage,
les charge dans BigQuery et lance dbt : voir le [README](../README.md).
