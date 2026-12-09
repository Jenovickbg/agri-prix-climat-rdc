"""Envoi de la couche Bronze vers Google Cloud Storage et chargement dans BigQuery.

Toutes les opérations sont idempotentes :
- l'envoi vers GCS reproduit l'arborescence locale de data/bronze/ ; un
  fichier déjà présent avec le même contenu (même empreinte MD5) n'est pas
  renvoyé, un fichier modifié est remplacé ;
- le chargement BigQuery remplace la table (WRITE_TRUNCATE) : relancer le
  pipeline ne crée jamais de doublons.

Les tables brutes sont partitionnées par mois et clusterisées par marché
(geo_id), car les requêtes filtrent sur une période et joignent par marché.
"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path

import pyarrow.parquet as pq

from .common import get_logger

log = get_logger("gcp_loader")


def gcs_object_name(local_file: Path, bronze_root: Path) -> str:
    """Nom de l'objet GCS : bronze/ suivi du chemin relatif à data/bronze/."""
    relative = local_file.resolve().relative_to(bronze_root.resolve())
    return "bronze/" + relative.as_posix()


def _md5_base64(path: Path) -> str:
    digest = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return base64.b64encode(digest.digest()).decode()


def upload_files(client, bucket_name: str, files: list[Path], bronze_root: Path) -> dict:
    """Envoie les fichiers Parquet vers le bucket. Renvoie les compteurs."""
    if not files:
        raise ValueError("Aucun fichier à envoyer : lancer d'abord l'ingestion locale")
    bucket = client.bucket(bucket_name)
    sent, unchanged = 0, 0
    for path in sorted(files):
        name = gcs_object_name(path, bronze_root)
        blob = bucket.get_blob(name)
        if blob is not None and blob.md5_hash == _md5_base64(path):
            unchanged += 1
            continue
        bucket.blob(name).upload_from_filename(str(path))
        sent += 1
    log.info("GCS gs://%s : %d envoyés, %d inchangés", bucket_name, sent, unchanged)
    return {"sent": sent, "unchanged": unchanged, "total": len(files)}


def local_row_count(files: list[Path]) -> int:
    """Nombre de lignes des fichiers Parquet, lu dans leurs métadonnées."""
    return sum(pq.ParquetFile(f).metadata.num_rows for f in files)


def load_parquet_to_bigquery(
    client,
    source_uri: str,
    table_id: str,
    partition_field: str,
    cluster_fields: list[str],
) -> int:
    """Charge des fichiers Parquet de GCS dans une table BigQuery (remplacement)."""
    from google.cloud import bigquery

    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.PARQUET,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
        time_partitioning=bigquery.TimePartitioning(
            type_=bigquery.TimePartitioningType.MONTH, field=partition_field
        ),
        clustering_fields=cluster_fields,
    )
    job = client.load_table_from_uri(source_uri, table_id, job_config=job_config)
    job.result()  # attend la fin et lève une exception en cas d'erreur
    rows = client.get_table(table_id).num_rows
    log.info("BigQuery %s : %d lignes chargées depuis %s", table_id, rows, source_uri)
    return rows


def check_row_count(client, table_id: str, expected: int) -> None:
    """Vérifie que la table BigQuery contient exactement les lignes attendues."""
    query = f"SELECT COUNT(*) AS n FROM `{table_id}`"
    actual = next(iter(client.query(query).result())).n
    if actual != expected:
        raise ValueError(f"{table_id} : {actual} lignes dans BigQuery, {expected} attendues")
    log.info("Contrôle OK : %s contient %d lignes", table_id, actual)
