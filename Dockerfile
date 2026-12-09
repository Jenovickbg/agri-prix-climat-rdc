# Image Airflow du projet : image officielle + bibliothèques des scripts d'ingestion.
FROM apache/airflow:3.3.2-python3.12

ARG AIRFLOW_VERSION=3.3.2
ARG PYTHON_VERSION=3.12

COPY requirements-airflow.txt /tmp/requirements-airflow.txt

# Les contraintes officielles d'Airflow garantissent des versions compatibles
# entre elles et empêchent pip de modifier la version d'Airflow.
RUN pip install --no-cache-dir \
      "apache-airflow==${AIRFLOW_VERSION}" \
      -r /tmp/requirements-airflow.txt \
      --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt"
