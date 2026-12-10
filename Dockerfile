# Image Airflow du projet : image officielle + bibliothèques d'ingestion + dbt.
FROM apache/airflow:3.3.2-python3.12

ARG AIRFLOW_VERSION=3.3.2
ARG PYTHON_VERSION=3.12
ARG DBT_CORE_VERSION=1.12.8
ARG DBT_BIGQUERY_VERSION=1.12.5

COPY requirements-airflow.txt /tmp/requirements-airflow.txt

# Les contraintes officielles d'Airflow garantissent des versions compatibles
# entre elles et empêchent pip de modifier la version d'Airflow.
RUN pip install --no-cache-dir \
      "apache-airflow==${AIRFLOW_VERSION}" \
      -r /tmp/requirements-airflow.txt \
      --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"

# dbt dans un environnement Python séparé, pour éviter tout conflit de
# dépendances avec Airflow. Appelé par le DAG via /home/airflow/dbt-venv/bin/dbt.
RUN python -m venv /home/airflow/dbt-venv \
 && PIP_USER=false /home/airflow/dbt-venv/bin/pip install --no-cache-dir \
      "dbt-core==${DBT_CORE_VERSION}" "dbt-bigquery==${DBT_BIGQUERY_VERSION}"
