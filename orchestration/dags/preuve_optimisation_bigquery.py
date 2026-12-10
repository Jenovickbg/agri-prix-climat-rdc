"""DAG de preuve : mesure le gain du partitionnement et du clustering BigQuery.

À lancer à la main, après pipeline_prix_climat (les tables dbt doivent exister).
Il mesure raw.weather_daily, analytics.fact_weather_daily et
analytics.mart_price_climate, puis écrit docs/optimisation_bigquery.md,
à versionner dans Git.
"""

from __future__ import annotations

import os
from datetime import datetime

from airflow.sdk import dag, task


@dag(
    dag_id="preuve_optimisation_bigquery",
    description="Compare les octets lus sans optimisation, avec clustering seul, et sur les tables du projet",
    schedule=None,
    start_date=datetime(2026, 1, 1),
    catchup=False,
    tags=["phase-4", "bigquery", "optimisation"],
)
def preuve_optimisation_bigquery():
    @task
    def mesurer_et_rediger_rapport() -> list[dict]:
        from google.cloud import bigquery

        from orchestration.ingestion.bq_optimisation import TABLE_SPECS, run_benchmark, write_report
        from orchestration.ingestion.common import PROJECT_ROOT

        project = os.environ["GCP_PROJECT_ID"]
        client = bigquery.Client(project=project)
        measures = []
        for spec in TABLE_SPECS:
            env_name, default = spec["dataset_env"]
            dataset = os.environ.get(env_name, default)
            table_id = f"{project}.{dataset}.{spec['table']}"
            info = client.get_table(table_id)
            partitions = len(list(client.list_partitions(table_id)))
            results = run_benchmark(
                client,
                table_id,
                plain_table=f"{project}.{dataset}._bench_{spec['table']}_sans_optimisation",
                cluster_table=f"{project}.{dataset}._bench_{spec['table']}_cluster_seul",
                cluster_by=spec["cluster_by"],
                queries=spec["queries"],
            )
            measures.append({
                "spec": spec,
                "table_id": table_id,
                "info": {"rows": info.num_rows, "bytes": info.num_bytes, "partitions": partitions},
                "results": results,
            })

        write_report(measures, PROJECT_ROOT / "docs" / "optimisation_bigquery.md")
        return [
            {"table": m["table_id"], "gains": [round(r["gain"], 1) for r in m["results"]]}
            for m in measures
        ]

    mesurer_et_rediger_rapport()


preuve_optimisation_bigquery()
