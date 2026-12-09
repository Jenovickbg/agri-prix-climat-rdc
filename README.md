# Prix alimentaires et climat en RDC

Plateforme de données de bout en bout (Capstone Big Data & Data Engineering, FASI, Université Protestante au Congo). Secteur : **agriculture**.

> **État du projet : phase 1 (cadrage et architecture).** La collecte des données est écrite et testée. Les étapes suivantes (Terraform, Airflow, BigQuery, dbt, Streamlit) seront ajoutées au fil du projet.

## Problématique

Comment les variations climatiques (pluie et température) se rapportent-elles aux prix des denrées alimentaires sur les marchés de la RDC, et quelles zones faut-il surveiller en priorité ?

## Données

| | Prix alimentaires | Météo |
|---|---|---|
| Source | [Banque mondiale, Real Time Food Prices](https://microdata.worldbank.org/catalog/4490/get-microdata), version 2026-11-18 | [NASA POWER, API quotidienne](https://power.larc.nasa.gov/docs/services/api/temporal/daily/) |
| Couverture | 216 marchés, 25 provinces, janvier 2007 à novembre 2026, au mois | Les mêmes 216 marchés, du 1er janvier 2007 au 30 novembre 2026, au jour |
| Volume | 51 863 lignes ; 774 360 en format long (marché × mois × produit) | 1 571 184 lignes (marché × jour) |

Le site de la Banque mondiale refusant les téléchargements automatiques, le fichier d'origine (non modifié, empreinte SHA-256 vérifiée par le pipeline) est republié dans la [Release `donnees-2026-11-18`](https://github.com/Jenovickbg/agri-prix-climat-rdc/releases/tag/donnees-2026-11-18), avec attribution. Source : World Bank Microdata Library, COD_2021_RTFP_v02_M. Cette republication n'implique aucune approbation de la Banque mondiale.

Les deux sources se relient par le marché (`geo_id` et coordonnées) et par le mois. Détails : [dictionnaire des données](docs/dictionnaire_donnees.md) et [rapport de qualité](docs/qualite_donnees.md).

## Architecture

Traitement par lots (batch) sur Google Cloud Platform.

![Architecture du pipeline](docs/architecture.png)

| Couche | Outil | Rôle |
|---|---|---|
| 1. IaC et environnement | Terraform, Docker Compose | Créer GCS et BigQuery ; lancer Airflow et dbt de façon identique sur chaque poste |
| 2. Ingestion et orchestration | Apache Airflow | DAG idempotent : prix, puis météo des 216 marchés, chargement, dbt |
| 3. Data Lake (Bronze) | Google Cloud Storage, Parquet | Stockage brut et versionné |
| 4. Data Warehouse | BigQuery | Tables partitionnées par mois et clusterisées |
| 5. Analytics Engineering | dbt | Staging puis schéma en étoile, avec tests et lignage |
| 6. Restitution | Streamlit | Tableau de bord interactif |

## Collecte des données (déjà disponible)

Python 3.10 ou plus récent.

```bash
python -m venv .venv
# Windows : .venv\Scripts\activate     Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt

# Placer COD_RTFP_mkt_2007_2026-11-18.csv dans data/landing/, puis :
python -m orchestration.ingestion.food_prices     # prix -> Parquet
python -m orchestration.ingestion.nasa_power      # météo des 216 marchés -> Parquet (relançable)
python -m orchestration.ingestion.profile_data    # rapport docs/qualite_donnees.md
python -m pytest -q tests                         # tests
```

Mode d'emploi détaillé : [docs/collecte_donnees.md](docs/collecte_donnees.md).

Les données ne sont pas versionnées : elles sont téléchargées par le pipeline dans `data/` (exclu de Git). Les variables d'environnement sont décrites dans [`.env.example`](.env.example) ; le vrai fichier `.env` et les clés de compte de service ne sont jamais publiés.

## Structure du dépôt

```
├── config/          # Configuration des sources (version, période, variables)
├── dbt/             # Projet dbt : models/staging, models/marts, tests
├── orchestration/   # Scripts d'ingestion, puis DAGs Airflow
├── terraform/       # Manifests Terraform
├── dashboard/       # Tableau de bord Streamlit
├── docs/            # Architecture, dictionnaire des données, qualité
├── tests/           # Tests pytest
├── .env.example     # Modèle des variables d'environnement (sans secret)
├── .gitignore
├── Makefile
└── README.md
```

## Limites connues

- 92 % des prix sont estimés par le modèle de la Banque mondiale ; 7,9 % sont observés sur le terrain.
- La moitié des marchés (109 sur 216) sont au Nord-Kivu, au Sud-Kivu et en Ituri.
- La météo est une moyenne sur environ 55 × 70 km autour de chaque marché, pas une mesure de station.
- Un lien statistique entre pluie et prix n'est pas une preuve de causalité.

## Outils utilisés

Le groupe s'est fait assister par l'assistant IA Claude (Anthropic) pour l'écriture d'une partie du code et de la documentation. Les commits concernés portent la mention `Co-Authored-By: Claude`.

## Équipe

Master Data Science, FASI, Université Protestante au Congo. Titulaire : Professeur Mukenze N.J.

- KABONGO KALONJI Jenovic
- KENSESE ITELA Josephat
- MUYA KABAMBA Ediria
