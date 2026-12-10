# Prix alimentaires et climat en RDC

[![CI](https://github.com/Jenovickbg/agri-prix-climat-rdc/actions/workflows/ci.yml/badge.svg)](https://github.com/Jenovickbg/agri-prix-climat-rdc/actions/workflows/ci.yml)

Plateforme de données de bout en bout (Capstone Big Data & Data Engineering, FASI, Université Protestante au Congo). Secteur : **agriculture**.

> **État du projet : phases 1 à 5 terminées** (cadrage, infrastructure, ingestion, Data Warehouse, modélisation dbt et tableau de bord). À venir : industrialisation et soumission (test sur clone vierge, vidéo).

| Phase | Livrable | État |
|---|---|---|
| 1. Cadrage et architecture | Fiche de cadrage, dépôt structuré | Terminé |
| 2. Infrastructure et conteneurisation | Terraform (GCS + BigQuery), `docker-compose` avec Airflow | Terminé |
| 3. Ingestion et Data Lake | DAG Airflow, Parquet dans GCS, tables brutes dans BigQuery | Terminé |
| 4. Analytics engineering | Projet dbt, schéma en étoile, tests, lignage | Terminé |
| 5. Business intelligence | Dashboard Streamlit | Terminé |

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

| Couche | Outil | Rôle dans le projet |
|---|---|---|
| 1. IaC et environnement | Terraform ; Docker Compose | Terraform crée le bucket GCS, les datasets BigQuery et active les services. Docker Compose lance Airflow 3.3.2 (LocalExecutor) et PostgreSQL |
| 2. Ingestion et orchestration | Apache Airflow | DAG `pipeline_prix_climat` : prix, météo des 216 marchés, envoi vers GCS, chargement BigQuery, contrôle des volumes, dbt |
| 3. Data Lake (Bronze) | Google Cloud Storage, Parquet | `gs://<projet>-datalake/bronze/...` : un fichier de prix par version, un fichier météo par marché |
| 4. Data Warehouse | BigQuery | `raw.food_prices` et `raw.weather_daily`, partitionnées par mois et clusterisées par `geo_id` |
| 5. Analytics engineering | dbt 1.12 | Staging, intermédiaire, schéma en étoile (faits partitionnés et clusterisés), 50 tests, lignage |
| 6. Restitution | Streamlit 1.68 | Tableau de bord interactif : 2 tuiles catégorielles, 1 tuile chronologique, filtres, constats calculés |

### Choix technologiques

- **Batch plutôt que streaming** : les sources sont publiées au mois (prix) et au jour (météo) ; un traitement par lots mensuel suffit.
- **Airflow** : orchestrateur Python, dans lequel les scripts d'ingestion du projet s'intègrent directement.
- **Parquet** : format colonnaire, compressé et typé, lu nativement par BigQuery.
- **Identifiants Google** : ceux de `gcloud auth application-default login`, montés en lecture seule dans les conteneurs. Aucune clé de compte de service n'est créée ni stockée.

## Pipeline Airflow

| DAG | Planification | Rôle |
|---|---|---|
| `pipeline_prix_climat` | le 1er de chaque mois | Pipeline principal, des sources au schéma en étoile (8 tâches, ci-dessous) |
| `preuve_optimisation_bigquery` | manuel | Mesure le gain du partitionnement et du clustering, écrit [docs/optimisation_bigquery.md](docs/optimisation_bigquery.md) |
| `verification_environnement` | manuel | Vérifie le code du projet et l'accès à GCS et BigQuery |

Tâches de `pipeline_prix_climat` :

```
ingerer_prix -> ingerer_meteo -> envoyer_vers_gcs -> charger_prix_bigquery  --> controler_volumes -> dbt_build -> dbt_docs
                                                  -> charger_meteo_bigquery -->
```

| Tâche | Rôle |
|---|---|
| `ingerer_prix` | Télécharge le ZIP des prix, vérifie son empreinte SHA-256, écrit le Parquet Bronze |
| `ingerer_meteo` | Interroge NASA POWER pour chaque marché (pauses, reprises) ; un marché déjà téléchargé est sauté |
| `envoyer_vers_gcs` | Envoie les Parquet dans le Data Lake ; un fichier identique (même MD5) n'est pas renvoyé |
| `charger_prix_bigquery`, `charger_meteo_bigquery` | Chargent les Parquet de GCS dans BigQuery en remplaçant la table (`WRITE_TRUNCATE`) |
| `controler_volumes` | Vérifie que BigQuery contient exactement les lignes des fichiers Parquet |
| `dbt_build` | Seed, modèles et 50 tests dbt ; un test en échec fait échouer la tâche |
| `dbt_docs` | Documentation et graphe de lignage (`dbt/target/static_index.html`) |

**Idempotence et reprises.** Relancer le DAG donne le même résultat sans doublon : les tables brutes et les modèles dbt sont remplacés (vérifié sur plusieurs exécutions consécutives). Chaque tâche est retentée deux fois en cas d'échec ; un échec partiel de la météo ne retélécharge que les marchés manquants.

## Modélisation dbt

![Graphe de lignage dbt](docs/lineage_dbt.png)

| Couche | Modèles | Rôle |
|---|---|---|
| Staging (vues) | `stg_food_prices`, `stg_markets`, `stg_weather_daily` | Format long (marché × mois × produit), retrait des lignes « Market Average », renommage, pluies extrêmes signalées |
| Intermédiaire (vue) | `int_weather_monthly` | Météo mensuelle, normale du mois calendaire 2007-2026, anomalies de pluie et de température |
| Dimensions | `dim_market` (216), `dim_product` (15, seed), `dim_date` (239 mois) | Axes d'analyse ; nombre de marchés par province |
| Faits | `fact_food_price` (774 360 lignes), `fact_weather_daily` (1 571 184 lignes) | Partitionnés par année, clusterisés (produit puis marché ; marché) |
| Table métier | `mart_price_climate` (774 360 lignes) | Source du dashboard : prix, météo du mois et des 1 à 3 mois précédents, volatilité sur 12 mois |

**Qualité des données : 50 tests**, tous réussis (`PASS=61 WARN=0 ERROR=0` en comptant le seed et les modèles) : `unique`, `not_null`, `relationships` (chaque fait vers ses dimensions), `accepted_values`, et 6 tests sur mesure (un seul prix par marché, produit et mois ; complétude 216 × 15 × 239 ; prix positifs ; météo plausible ; une mesure par marché et par jour ; aucune ligne perdue par les jointures du mart).

La classification des produits en `local`, `mixte` ou `souvent_importe` ([dbt/seeds/products.csv](dbt/seeds/products.csv)) est indicative ; elle sert à comparer le lien climat-prix entre produits locaux et produits souvent importés.

Documentation et lignage interactifs : après une exécution du DAG, ouvrir `dbt/target/static_index.html` dans un navigateur.

## Tableau de bord

![Évolution du prix du maïs et anomalie de pluie](docs/dashboard/evolution_prix_pluie.png)

![Inflation par province et lien pluie-prix](docs/dashboard/provinces_correlations.png)

Lancement en une ligne, après une exécution du pipeline : `docker compose up -d dashboard`, puis http://localhost:8501.

| Tuile | Type | Contenu |
|---|---|---|
| Évolution du prix et anomalie de pluie | Chronologique | Prix mensuel estimé et observé ; écart de la pluie à la normale, décalé de 0 à 3 mois |
| Inflation par province | Catégorielle | Inflation des 12 derniers mois, avec le nombre de marchés de chaque province |
| Lien pluie-prix par produit | Catégorielle | Corrélation pluie-variation des prix, 15 produits × 4 décalages, prix observés ou estimés |

Filtres : produit, provinces, période, décalage de la pluie, prix observés seulement. Deux requêtes BigQuery mises en cache une heure ; les filtres ne relancent pas de requête.

### Principaux constats

- Le prix du maïs a plus que doublé en francs congolais depuis 2017 (prix nominaux).
- Sur les 12 derniers mois, l'inflation du maïs va de +29,7 % (Sud-Ubangi) à -33,4 % (Lomami).
- Seuls 11 % des prix sont observés sur le terrain.
- **Le lien mensuel entre anomalie de pluie et variation des prix est quasi nul pour les 15 produits** (corrélations entre -0,03 et +0,05 sur les prix observés).

Détails, interprétation et limites : [docs/insights.md](docs/insights.md).

## Optimisation BigQuery

Partitionnement et clustering mesurés sur les données réelles, contre une copie sans optimisation (octets réellement traités) :

| Table | Partitionnement | Clustering | Requête par période | Requête sur un marché ou un produit, toute la période |
|---|---|---|---|---|
| `raw.weather_daily` | mois | `geo_id` | **95,0 %** | 0,8 % (75,9 % avec le clustering seul) |
| `analytics.fact_weather_daily` | année | `geo_id` | **95,0 %** | 4,3 % (76,8 % avec le clustering seul) |
| `analytics.mart_price_climate` | année | `product, province, geo_id` | **95,0 %** | 0,0 % (0,0 % avec le clustering seul) |

Le partitionnement est l'optimisation décisive pour les requêtes du projet, qui portent surtout sur des périodes. Le clustering est en place mais sans effet mesurable à ce volume : les partitions (moins de 10 Mo) sont trop petites pour être découpées en blocs. Analyse complète, justification et limites : [docs/optimisation_bigquery.md](docs/optimisation_bigquery.md).

## Correspondance avec la grille d'évaluation

| Critère | Où le vérifier |
|---|---|
| 1. Problématique et dataset | [Problématique](#problématique), [Données](#données), [dictionnaire](docs/dictionnaire_donnees.md), [qualité](docs/qualite_donnees.md) |
| 2. Cloud et IaC | [`terraform/`](terraform) : bucket GCS, datasets BigQuery et services créés par `terraform apply` |
| 3. Ingestion et orchestration | [Pipeline Airflow](#pipeline-airflow) : DAG de bout en bout, idempotence, reprises |
| 4. Data Warehouse et optimisation | [Optimisation BigQuery](#optimisation-bigquery) et [mesures détaillées](docs/optimisation_bigquery.md) |
| 5. dbt et qualité | [Modélisation dbt](#modélisation-dbt) : schéma en étoile, 50 tests, lignage |
| 6. Dashboard | [Tableau de bord](#tableau-de-bord) et [constats](docs/insights.md) |
| 7. Reproductibilité | [Reproduire le projet](#reproduire-le-projet), [Sécurité](#sécurité) |
| Bonus | CI GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)), 36 tests pytest, [Makefile](Makefile) |

## Reproduire le projet

### Prérequis

- Un projet Google Cloud (l'essai gratuit suffit)
- [Google Cloud CLI](https://cloud.google.com/sdk/docs/install), [Terraform](https://developer.hashicorp.com/terraform/install) ≥ 1.5, [Docker Desktop](https://www.docker.com/products/docker-desktop/) avec Docker Compose, Git
- Python ≥ 3.10 (uniquement pour les tests et l'exécution hors Docker)

### 1. Cloner le dépôt et se connecter à Google Cloud

```bash
git clone https://github.com/Jenovickbg/agri-prix-climat-rdc.git
cd agri-prix-climat-rdc

gcloud auth login
gcloud config set project <ID_DU_PROJET>
gcloud auth application-default login   # cocher l'accès à Google Cloud
```

### 2. Créer l'infrastructure avec Terraform

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars   # Windows : copy ; renseigner project_id
terraform init
terraform plan      # attendu : 5 to add
terraform apply
terraform output    # nom du bucket, à reporter dans .env
cd ..
```

### 3. Configurer et lancer Airflow

```bash
cp .env.example .env    # Windows : copy
# Renseigner dans .env : GCP_PROJECT_ID, GCS_BUCKET (sortie de terraform output),
# GCP_CREDENTIALS_FILE (chemin du fichier créé par gcloud auth application-default login),
# AIRFLOW_JWT_SECRET et AIRFLOW_DB_PASSWORD : deux valeurs différentes, générées par
python -c "import secrets; print(secrets.token_urlsafe(32))"

docker compose up -d --build
docker compose ps       # airflow-apiserver : healthy
```

Interface : http://localhost:8080 (accès local uniquement, sans écran de connexion).

### 4. Exécuter le pipeline

Dans Airflow, activer puis lancer `pipeline_prix_climat`, ou depuis le terminal :

```bash
make run      # ou, sans make : docker compose exec airflow-scheduler airflow dags unpause pipeline_prix_climat
              #                 docker compose exec airflow-scheduler airflow dags trigger pipeline_prix_climat
make status   # état des dernières exécutions
```

À la première exécution, la météo des 216 marchés est téléchargée (10 à 20 minutes). Vérification dans BigQuery :

```sql
SELECT COUNT(*) FROM `<ID_DU_PROJET>.raw.food_prices`;    -- 51 863
SELECT COUNT(*) FROM `<ID_DU_PROJET>.raw.weather_daily`;  -- 1 571 184
```

### 5. Ouvrir le tableau de bord

```bash
docker compose up -d dashboard   # http://localhost:8501
```

### 6. Arrêter et nettoyer

```bash
docker compose down              # arrêter Airflow (les données sont conservées)
terraform -chdir=terraform destroy   # supprimer les ressources Google Cloud
```

Avec `make`, le cycle de vie complet tient en quelques commandes : `make tf-apply`, `make up`, `make run`, `make status`, `make dashboard`, `make down`, `make tf-destroy` ; `make` seul liste toutes les commandes (voir le [Makefile](Makefile)). Sous Windows, `make` n'est pas installé par défaut : chaque commande du Makefile peut aussi être lancée directement.

### Tests

```bash
pip install -r requirements.txt -r dashboard/requirements.txt
python -m pytest -q tests
```

36 tests, sans aucun accès au cloud : lecture des sources, reprises et idempotence de l'ingestion, contrôle d'empreinte, envoi vers GCS, contrôles BigQuery, mesure d'optimisation, calculs et rendu complet du tableau de bord sur des données factices, hygiène de sécurité. Sans `dashboard/requirements.txt`, le test de rendu du tableau de bord est ignoré.

### Intégration continue

À chaque `git push`, [GitHub Actions](.github/workflows/ci.yml) vérifie sans aucun accès à Google Cloud :

| Job | Vérification |
|---|---|
| Tests pytest | Les 36 tests |
| Chargement des DAGs Airflow | Les 3 DAGs se chargent sans erreur avec Airflow 3.3.2 |
| Validation du projet dbt | `dbt parse` et `dbt ls` : 10 modèles, 1 seed, 50 tests |
| Validation Terraform | `terraform fmt -check`, `init`, `validate` |
| Configuration Docker Compose | `docker compose config` avec les variables de `.env.example` |

## Sécurité

- Aucun secret n'est versionné : `.env`, `terraform.tfvars`, l'état Terraform et les fichiers d'identifiants sont exclus par le [`.gitignore`](.gitignore).
- [`.env.example`](.env.example) et [`terraform.tfvars.example`](terraform/terraform.tfvars.example) décrivent les variables sans valeur réelle.
- Le bucket refuse tout accès public (`public_access_prevention = enforced`) ; l'interface Airflow n'écoute que sur `127.0.0.1`.
- Le mot de passe de la base PostgreSQL d'Airflow et le secret partagé des conteneurs Airflow viennent du fichier `.env` ; `docker compose` refuse de démarrer s'ils manquent. La base n'expose aucun port hors du réseau Docker.
- Les interfaces (Airflow sur le port 8080, tableau de bord sur le port 8501) n'écoutent que sur `127.0.0.1` ; Airflow n'a pas d'écran de connexion, ce qui n'est acceptable que pour cet usage local.
- Le tableau de bord n'utilise que les identifiants locaux ; une clé de compte de service n'est nécessaire que pour un hébergement en ligne, et irait alors dans les secrets Streamlit (`dashboard/.streamlit/secrets.toml`, exclu de Git).
- Ces règles sont vérifiées automatiquement par `tests/test_securite.py` : variables de `docker-compose.yml` toutes décrites dans `.env.example`, aucun mot de passe en clair, fichiers sensibles ignorés par Git, interfaces limitées à la machine locale.

## Structure du dépôt

```
├── config/                  # Sources : version, période, variables, lien et empreinte
├── dbt/                     # Projet dbt : seeds, models (staging, intermediate, marts), tests
├── orchestration/
│   ├── dags/                # DAGs Airflow
│   └── ingestion/           # Ingestion, envoi GCS, chargement BigQuery, mesures
├── terraform/               # main.tf, variables.tf, outputs.tf
├── dashboard/               # Tableau de bord Streamlit (app.py, data.py, Dockerfile)
├── docs/                    # Architecture, lignage dbt, dictionnaire, qualité, optimisation, constats
├── tests/                   # Tests pytest
├── docker-compose.yml       # Airflow 3.3.2 (avec dbt), PostgreSQL, dashboard
├── Dockerfile               # Image Airflow du projet
├── requirements.txt         # Dépendances Python des scripts et des tests (hors Docker)
├── requirements-airflow.txt # Bibliothèques ajoutées à l'image Airflow
├── .github/workflows/ci.yml # Intégration continue
├── .env.example
├── .gitignore
├── Makefile
└── README.md
```

## Limites connues

- 92 % des prix sont estimés par le modèle de la Banque mondiale ; 7,9 % sont observés sur le terrain.
- La moitié des marchés (109 sur 216) sont au Nord-Kivu, au Sud-Kivu et en Ituri.
- La météo est une moyenne sur environ 55 × 70 km autour de chaque marché, pas une mesure de station.
- Un lien statistique entre pluie et prix n'est pas une preuve de causalité.
- L'état Terraform est local au poste qui a lancé `terraform apply`.

## Outils utilisés

Le groupe s'est fait assister par l'assistant IA Claude (Anthropic) pour l'écriture d'une partie du code et de la documentation. Les commits concernés portent la mention `Co-Authored-By: Claude`.

## Équipe

Master Data Science, FASI, Université Protestante au Congo. Titulaire : Professeur Mukenze N.J.

- KABONGO KALONJI Jenovic
- KENSESE ITELA Josephat
- MUYA KABAMBA Ediria
