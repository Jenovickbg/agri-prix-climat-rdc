"""Mesure du gain réel du partitionnement et du clustering dans BigQuery.

Principe : une copie temporaire de raw.weather_daily est créée SANS
partitionnement ni clustering. Les mêmes requêtes sont exécutées sur les deux
tables, cache désactivé, et les octets réellement traités par BigQuery sont
comparés. La copie est ensuite supprimée. Le rapport est écrit dans
docs/optimisation_bigquery.md.
"""

from __future__ import annotations

from pathlib import Path

from .common import get_logger, utc_now

log = get_logger("bq_optimisation")

# Marché d'Aba (Haut-Uele), utilisé pour les requêtes ciblant un marché.
MARKET = "gid_38700000302300000"

BENCHMARK_QUERIES = [
    {
        "nom": "Une année, tous les marchés",
        "usage": "Vue chronologique du dashboard (filtre sur une période)",
        "effet": "partitionnement",
        "sql": "SELECT geo_id, SUM(prectotcorr) AS pluie FROM `{table}` "
               "WHERE obs_date BETWEEN '2023-01-01' AND '2023-12-31' GROUP BY geo_id",
    },
    {
        "nom": "Un marché, toute la période",
        "usage": "Fiche d'un marché (filtre sur geo_id)",
        "effet": "clustering",
        "sql": "SELECT obs_date, prectotcorr, t2m FROM `{table}` "
               f"WHERE geo_id = '{MARKET}'",
    },
    {
        "nom": "Un marché, une année",
        "usage": "Analyse climat-prix d'un marché sur une saison",
        "effet": "partitionnement + clustering",
        "sql": "SELECT obs_date, prectotcorr, t2m FROM `{table}` "
               f"WHERE geo_id = '{MARKET}' AND obs_date BETWEEN '2023-01-01' AND '2023-12-31'",
    },
]


def bytes_processed(client, sql: str) -> int:
    """Exécute la requête sans cache et renvoie les octets réellement traités."""
    from google.cloud import bigquery

    job = client.query(sql, job_config=bigquery.QueryJobConfig(use_query_cache=False))
    job.result()
    return int(job.total_bytes_processed or 0)


def gain_percent(before: int, after: int) -> float:
    return 0.0 if before == 0 else 100.0 * (before - after) / before


def run_benchmark(client, optimised_table: str, plain_table: str) -> list[dict]:
    """Crée la copie non optimisée, mesure chaque requête, puis supprime la copie."""
    client.query(f"CREATE OR REPLACE TABLE `{plain_table}` AS SELECT * FROM `{optimised_table}`").result()
    try:
        results = []
        for q in BENCHMARK_QUERIES:
            plain = bytes_processed(client, q["sql"].format(table=plain_table))
            optimised = bytes_processed(client, q["sql"].format(table=optimised_table))
            results.append({**q, "sans": plain, "avec": optimised, "gain": gain_percent(plain, optimised)})
            log.info("%s : %d -> %d octets (%.1f %%)", q["nom"], plain, optimised, results[-1]["gain"])
        return results
    finally:
        client.delete_table(plain_table, not_found_ok=True)


def _mb(n: int) -> str:
    return f"{n / 1_000_000:,.2f}".replace(",", " ").replace(".", ",") + " Mo"


def write_report(results: list[dict], table_info: dict, path: Path) -> None:
    rows = "\n".join(
        f"| {r['nom']} | {r['usage']} | {r['effet']} | {_mb(r['sans'])} | {_mb(r['avec'])} | "
        f"**{r['gain']:.1f} %**".replace(".", ",") + " |"
        for r in results
    )
    text = f"""# Optimisation BigQuery : partitionnement et clustering

## Choix retenus

| Table | Partitionnement | Clustering |
|---|---|---|
| `raw.weather_daily` | par **mois** sur `obs_date` | `geo_id` |
| `raw.food_prices` | par **mois** sur `price_date` | `geo_id` |

## Justification

- **Partitionnement par mois.** Presque toutes les questions du projet portent sur une période (une saison, une année, les mois qui précèdent une hausse de prix). Une requête filtrée sur une période ne lit alors que les partitions concernées. Le mois est le bon grain : c'est celui des prix, donc celui de la jointure prix-météo ; il donne 239 partitions sur 2007-2026, alors qu'un partitionnement par jour en donnerait plus de 7 000, très petites, ce que BigQuery déconseille (et sa limite est de 10 000 partitions par table).
- **Clustering par `geo_id`.** À l'intérieur de chaque partition, les lignes sont triées par marché. Les filtres sur un marché et les jointures prix-météo, qui se font toujours par marché, lisent ainsi moins de blocs.
- **Coût.** BigQuery facture les octets lus : chaque octet évité est une économie directe et une requête plus rapide.

## Mesure du gain réel

Mesure du {utc_now()} sur `raw.weather_daily` ({table_info['rows']:,} lignes, {_mb(table_info['bytes'])}),
comparée à une copie identique **sans** partitionnement ni clustering. Cache désactivé ;
octets réellement traités, relevés par BigQuery.

| Requête | Usage | Optimisation sollicitée | Sans optimisation | Avec optimisation | Octets évités |
|---|---|---|---|---|---|
{rows}

_Rapport généré par `orchestration/ingestion/bq_optimisation.py` (DAG `preuve_optimisation_bigquery`).
BigQuery facture au minimum 10 Mo par table interrogée : à ce volume, le gain se mesure surtout en octets traités._
""".replace(f"{table_info['rows']:,}", f"{table_info['rows']:,}".replace(",", " "))
    path.write_text(text, encoding="utf-8")
    log.info("Rapport écrit : %s", path)
