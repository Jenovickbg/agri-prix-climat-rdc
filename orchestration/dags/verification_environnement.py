"""DAG de vérification de l'environnement Docker (phase 2).

À lancer à la main depuis l'interface Airflow. Il vérifie que :
1. les scripts d'ingestion du projet sont importables dans les conteneurs ;
2. les identifiants Google montés donnent accès au bucket du Data Lake ;
3. les datasets BigQuery créés par Terraform existent.

Il ne crée ni ne modifie rien.
"""

from __future__ import annotations

import os
from datetime import datetime

from airflow.sdk import dag, task


@dag(
    dag_id="verification_environnement",
    description="Vérifie le code du projet, l'accès à GCS et à BigQuery",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["phase-2", "verification"],
)
def verification_environnement():
    @task
    def verifier_code_projet() -> str:
        from orchestration.ingestion import common, food_prices, nasa_power  # noqa: F401

        cfg = common.load_config()
        version = cfg["food_prices"]["version"]
        print(f"Code du projet importé ; version des prix : {version}")
        print(f"Paramètres NASA POWER : {cfg['nasa_power']['parameters']}")
        return version

    @task
    def verifier_gcs() -> str:
        from google.cloud import storage

        name = os.environ["GCS_BUCKET"]
        client = storage.Client(project=os.environ["GCP_PROJECT_ID"])
        bucket = client.lookup_bucket(name)
        if bucket is None:
            raise RuntimeError(f"Bucket introuvable ou inaccessible : {name}")
        print(f"Bucket accessible : gs://{bucket.name} ({bucket.location})")
        return bucket.name

    @task
    def verifier_bigquery() -> list[str]:
        from google.cloud import bigquery

        project = os.environ["GCP_PROJECT_ID"]
        client = bigquery.Client(project=project)
        found = []
        for key in ("BQ_DATASET_RAW", "BQ_DATASET_ANALYTICS"):
            ds = client.get_dataset(f"{project}.{os.environ[key]}")
            print(f"Dataset accessible : {ds.dataset_id} ({ds.location})")
            found.append(ds.dataset_id)
        return found

    verifier_code_projet() >> [verifier_gcs(), verifier_bigquery()]


verification_environnement()
