"""DAG principal : ingestion des prix et de la météo, Data Lake, puis BigQuery.

Étapes :
  1. prix Banque mondiale  -> Parquet local (data/bronze/food_prices/)
  2. météo NASA POWER      -> Parquet local (data/bronze/nasa_power/), 216 marchés
  3. envoi des Parquet vers le Data Lake (gs://<bucket>/bronze/...)
  4. chargement dans BigQuery : raw.food_prices et raw.weather_daily
     (partitionnées par mois, clusterisées par geo_id)
  5. contrôle : BigQuery contient exactement les lignes des fichiers Parquet
  6. dbt build : seed, modèles staging, intermédiaires et marts (schéma en
     étoile, tables partitionnées et clusterisées), puis tous les tests
  7. dbt docs generate : documentation et graphe de lignage

Idempotence : relancer le DAG donne le même résultat, sans doublon
(fichiers déjà téléchargés sautés, objets GCS identiques non renvoyés,
tables BigQuery et modèles dbt remplacés). Chaque tâche est retentée en cas d'échec.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from airflow.sdk import dag, task

DEFAULT_ARGS = {
    "owner": "groupe-agriculture",
    "retries": 2,
    "retry_delay": timedelta(minutes=2),
}


def _settings() -> dict:
    """Chemins et noms communs aux tâches (lus dans la config et le .env)."""
    from orchestration.ingestion.common import load_config, project_path

    cfg = load_config()
    project = os.environ["GCP_PROJECT_ID"]
    bronze = project_path(cfg["paths"]["bronze"])
    version = cfg["food_prices"]["version"]
    period = f"{cfg['nasa_power']['start']}_{cfg['nasa_power']['end']}"
    raw = os.environ.get("BQ_DATASET_RAW", "raw")
    return {
        "project": project,
        "bucket": os.environ["GCS_BUCKET"],
        "bronze": bronze,
        "prices_dir": bronze / "food_prices" / f"version={version}",
        "weather_dir": bronze / "nasa_power" / f"period={period}",
        "prices_table": f"{project}.{raw}.food_prices",
        "weather_table": f"{project}.{raw}.weather_daily",
    }


@dag(
    dag_id="pipeline_prix_climat",
    description="Prix alimentaires (Banque mondiale) et météo (NASA POWER) vers GCS et BigQuery",
    schedule="@monthly",
    start_date=datetime(2026, 12, 1),
    catchup=False,
    max_active_runs=1,
    default_args=DEFAULT_ARGS,
    tags=["phase-3", "ingestion", "agriculture"],
)
def pipeline_prix_climat():
    @task
    def ingerer_prix() -> str:
        from orchestration.ingestion import food_prices

        return str(food_prices.run())

    @task(execution_timeout=timedelta(hours=2))
    def ingerer_meteo() -> None:
        from orchestration.ingestion import nasa_power

        if nasa_power.run() != 0:
            # Échec partiel : la tâche est retentée et ne refait que les marchés manquants.
            raise RuntimeError("Des marchés NASA POWER ont échoué")

    @task
    def envoyer_vers_gcs() -> dict:
        from google.cloud import storage

        from orchestration.ingestion.gcp_loader import upload_files

        s = _settings()
        files = list(s["prices_dir"].glob("*.parquet")) + list(s["weather_dir"].glob("*.parquet"))
        client = storage.Client(project=s["project"])
        return upload_files(client, s["bucket"], files, s["bronze"])

    @task
    def charger_prix_bigquery() -> int:
        from google.cloud import bigquery

        from orchestration.ingestion.gcp_loader import gcs_object_name, load_parquet_to_bigquery

        s = _settings()
        file = next(s["prices_dir"].glob("*.parquet"))
        uri = f"gs://{s['bucket']}/{gcs_object_name(file, s['bronze'])}"
        client = bigquery.Client(project=s["project"])
        return load_parquet_to_bigquery(client, uri, s["prices_table"], "price_date", ["geo_id"])

    @task
    def charger_meteo_bigquery() -> int:
        from google.cloud import bigquery

        from orchestration.ingestion.gcp_loader import gcs_object_name, load_parquet_to_bigquery

        s = _settings()
        folder = gcs_object_name(s["weather_dir"], s["bronze"])
        uri = f"gs://{s['bucket']}/{folder}/*.parquet"
        client = bigquery.Client(project=s["project"])
        return load_parquet_to_bigquery(client, uri, s["weather_table"], "obs_date", ["geo_id"])

    @task
    def controler_volumes() -> None:
        from google.cloud import bigquery

        from orchestration.ingestion.gcp_loader import check_row_count, local_row_count

        s = _settings()
        client = bigquery.Client(project=s["project"])
        check_row_count(client, s["prices_table"],
                        local_row_count(list(s["prices_dir"].glob("*.parquet"))))
        check_row_count(client, s["weather_table"],
                        local_row_count(list(s["weather_dir"].glob("*.parquet"))))

    @task.bash(cwd="/opt/airflow/project/dbt")
    def dbt_build() -> str:
        # Crée les tables puis lance les tests ; un test en échec fait échouer la tâche.
        return '"$DBT_BIN" build --project-dir "$DBT_PROJECT_DIR" --profiles-dir "$DBT_PROFILES_DIR"'

    @task.bash(cwd="/opt/airflow/project/dbt")
    def dbt_docs() -> str:
        # Documentation et graphe de lignage : dbt/target/static_index.html
        return '"$DBT_BIN" docs generate --static --project-dir "$DBT_PROJECT_DIR" --profiles-dir "$DBT_PROFILES_DIR"'

    # La météo lit la liste des marchés dans le fichier des prix : elle vient après.
    envoi = envoyer_vers_gcs()
    ingerer_prix() >> ingerer_meteo() >> envoi
    controle = controler_volumes()
    envoi >> [charger_prix_bigquery(), charger_meteo_bigquery()] >> controle
    controle >> dbt_build() >> dbt_docs()


pipeline_prix_climat()
