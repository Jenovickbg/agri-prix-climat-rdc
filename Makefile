PYTHON ?= python
DAG ?= pipeline_prix_climat

.DEFAULT_GOAL := help

.PHONY: install ingest-prices ingest-weather data profile test tf-init tf-plan tf-apply tf-destroy up down logs run status dbt-build dbt-docs dashboard help

install:          ## Installer les dépendances Python
	$(PYTHON) -m pip install -r requirements.txt

ingest-prices:    ## Prix Banque mondiale -> Parquet Bronze
	$(PYTHON) -m orchestration.ingestion.food_prices

ingest-weather:   ## Météo NASA POWER des 216 marchés -> Parquet Bronze (relançable)
	$(PYTHON) -m orchestration.ingestion.nasa_power

profile:          ## Rapport de qualité docs/qualite_donnees.md
	$(PYTHON) -m orchestration.ingestion.profile_data

data: ingest-prices ingest-weather profile   ## Toute la couche Bronze

test:             ## Tests unitaires
	$(PYTHON) -m pytest -q tests

tf-init:          ## Terraform : télécharger le fournisseur Google
	terraform -chdir=terraform init

tf-plan:          ## Terraform : afficher ce qui sera créé (ne crée rien)
	terraform -chdir=terraform plan

tf-apply:         ## Terraform : créer le bucket GCS et les datasets BigQuery
	terraform -chdir=terraform apply

tf-destroy:       ## Terraform : tout supprimer
	terraform -chdir=terraform destroy

up:               ## Docker : construire l'image et lancer Airflow (http://localhost:8080)
	docker compose up -d --build

down:             ## Docker : arrêter Airflow
	docker compose down

run:              ## Airflow : activer et lancer le pipeline complet (DAG=... pour un autre DAG)
	docker compose exec airflow-scheduler airflow dags unpause $(DAG)
	docker compose exec airflow-scheduler airflow dags trigger $(DAG)
	@echo "Exécution lancée : suivre sur http://localhost:8080 ou avec « make status »"

status:           ## Airflow : état des dernières exécutions du DAG
	docker compose exec airflow-scheduler airflow dags list-runs $(DAG)

logs:             ## Docker : suivre les journaux d'Airflow
	docker compose logs -f airflow-apiserver airflow-scheduler airflow-dag-processor

dbt-build:        ## dbt : modèles et tests (dans le conteneur Airflow)
	docker compose exec airflow-scheduler bash -c 'cd $$DBT_PROJECT_DIR && $$DBT_BIN build'

dbt-docs:         ## dbt : documentation et lignage -> dbt/target/static_index.html
	docker compose exec airflow-scheduler bash -c 'cd $$DBT_PROJECT_DIR && $$DBT_BIN docs generate --static'

dashboard:        ## Tableau de bord Streamlit (http://localhost:8501)
	docker compose up -d --build dashboard

help:             ## Lister les commandes disponibles
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 18
