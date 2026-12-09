# Collecte des données : mode d'emploi

À lancer depuis la racine du projet, avec Python 3.10 ou plus récent.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate     Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
```

## 1. Prix (Banque mondiale)

Placer le fichier `COD_RTFP_mkt_2007_2026-11-18.csv` dans `data/landing/`, puis :

```bash
python -m orchestration.ingestion.food_prices
```

Résultat attendu : `OK : 51863 lignes, 133 colonnes, 217 marchés` (216 marchés réels plus la ligne « Market Average »).

Pour que le pipeline télécharge lui-même ce fichier, copier le lien du bouton « Télécharger » de la version 2026-11-18 sur la page de la Banque mondiale et le coller dans `food_prices.source_url` de `config/sources.yaml`.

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

## Ce qui viendra ensuite

Ces scripts sont la couche Bronze locale. À l'étape d'ingestion du guide, le DAG Airflow ou Kestra les appellera dans le même ordre (prix, puis météo) et déposera les Parquet dans Google Cloud Storage au lieu de `data/bronze/`.
