"""DAG de preuve : mesure le gain du partitionnement et du clustering BigQuery.

À lancer à la main, après pipeline_prix_climat. Il écrit le rapport
docs/optimisation_bigquery.md, à versionner dans Git.
"""

from __future__ import annotations

import os
from datetime import datetime

from airflow.sdk import dag, task


@dag(
    dag_id="preuve_optimisation_bigquery",
    description="Compare les octets lus avec et sans partitionnement/clustering",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["phase-3", "bigquery", "optimisation"],
)
def preuve_optimisation_bigquery():
    @task
    def mesurer_et_rediger_rapport() -> list[dict]:
        from google.cloud import bigquery

        from orchestration.ingestion.bq_optimisation import run_benchmark, write_report
        from orchestration.ingestion.common import PROJECT_ROOT

        project = os.environ["GCP_PROJECT_ID"]
        raw = os.environ.get("BQ_DATASET_RAW", "raw")
        table = f"{project}.{raw}.weather_daily"
        client = bigquery.Client(project=project)

        info = client.get_table(table)
        results = run_benchmark(client, table, f"{project}.{raw}._bench_weather_sans_optimisation")
        write_report(results, {"rows": info.num_rows, "bytes": info.num_bytes},
                     PROJECT_ROOT / "docs" / "optimisation_bigquery.md")
        return [{k: r[k] for k in ("nom", "sans", "avec", "gain")} for r in results]

    mesurer_et_rediger_rapport()


preuve_optimisation_bigquery()
