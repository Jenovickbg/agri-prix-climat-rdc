"""Mesure du gain réel du partitionnement et du clustering dans BigQuery.

Principe : deux copies temporaires de raw.weather_daily sont créées,
- l'une SANS partitionnement ni clustering (référence),
- l'autre AVEC clustering par geo_id mais SANS partitionnement,
puis les mêmes requêtes sont exécutées sur ces copies et sur la table du projet
(partitionnée par mois et clusterisée par geo_id), cache désactivé. Les octets
réellement traités par BigQuery sont comparés, les copies sont supprimées et
le rapport est écrit dans docs/optimisation_bigquery.md.
"""

from __future__ import annotations

from pathlib import Path

from .common import get_logger, utc_now

log = get_logger("bq_optimisation")

# Marché d'Aba (Haut-Uele), utilisé pour les requêtes ciblant un marché.
MARKET = "gid_38700000302300000"
CLUSTER_DOC = "https://cloud.google.com/bigquery/docs/clustered-tables"
PARTITION_DOC = "https://cloud.google.com/bigquery/docs/partitioned-tables"

BENCHMARK_QUERIES = [
    {
        "nom": "Une année, tous les marchés",
        "usage": "Vue chronologique du dashboard",
        "sql": "SELECT geo_id, SUM(prectotcorr) AS pluie FROM `{table}` "
               "WHERE obs_date BETWEEN '2023-01-01' AND '2023-12-31' GROUP BY geo_id",
    },
    {
        "nom": "Un marché, toute la période",
        "usage": "Fiche d'un marché",
        "sql": "SELECT obs_date, prectotcorr, t2m FROM `{table}` "
               f"WHERE geo_id = '{MARKET}'",
    },
    {
        "nom": "Un marché, une année",
        "usage": "Analyse climat-prix d'un marché sur une saison",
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


def run_benchmark(client, optimised_table: str, plain_table: str, cluster_table: str) -> list[dict]:
    """Crée les deux copies, mesure chaque requête sur les trois tables, puis supprime les copies."""
    try:
        client.query(
            f"CREATE OR REPLACE TABLE `{plain_table}` AS SELECT * FROM `{optimised_table}`"
        ).result()
        client.query(
            f"CREATE OR REPLACE TABLE `{cluster_table}` CLUSTER BY geo_id "
            f"AS SELECT * FROM `{optimised_table}`"
        ).result()
        results = []
        for q in BENCHMARK_QUERIES:
            plain = bytes_processed(client, q["sql"].format(table=plain_table))
            clustered = bytes_processed(client, q["sql"].format(table=cluster_table))
            optimised = bytes_processed(client, q["sql"].format(table=optimised_table))
            results.append({
                **q,
                "sans": plain,
                "cluster": clustered,
                "avec": optimised,
                "gain_cluster": gain_percent(plain, clustered),
                "gain": gain_percent(plain, optimised),
            })
            log.info("%s : %d / %d / %d octets", q["nom"], plain, clustered, optimised)
        return results
    finally:
        for t in (plain_table, cluster_table):
            client.delete_table(t, not_found_ok=True)


def _mb(n: float) -> str:
    return f"{n / 1_000_000:,.2f}".replace(",", " ").replace(".", ",") + " Mo"


def _pct(x: float) -> str:
    return f"{x:.1f} %".replace(".", ",")


def _int(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def write_report(results: list[dict], table_info: dict, path: Path) -> None:
    by_name = {r["nom"]: r for r in results}
    period, market = by_name["Une année, tous les marchés"], by_name["Un marché, toute la période"]
    partition_mb = table_info["bytes"] / max(table_info["partitions"], 1)

    rows = "\n".join(
        f"| {r['nom']} | {r['usage']} | {_mb(r['sans'])} | {_mb(r['cluster'])} ({_pct(r['gain_cluster'])}) "
        f"| {_mb(r['avec'])} (**{_pct(r['gain'])}**) |"
        for r in results
    )

    if market["gain_cluster"] >= 50:
        cluster_finding = (
            f"Sur une table **non partitionnée** de {_mb(table_info['bytes'])}, le clustering par `geo_id` "
            f"évite {_pct(market['gain_cluster'])} des octets pour la requête « un marché, toute la période » : "
            "il est donc efficace dès que les blocs de données sont assez gros."
        )
    else:
        cluster_finding = (
            f"Même sur la table entière ({_mb(table_info['bytes'])}), le clustering seul n'évite que "
            f"{_pct(market['gain_cluster'])} des octets pour la requête « un marché, toute la période » : "
            "à ce volume, son effet reste limité."
        )

    text = f"""# Optimisation BigQuery : partitionnement et clustering

## Choix retenus

| Table | Partitionnement | Clustering |
|---|---|---|
| `raw.weather_daily` | par **mois** sur `obs_date` | `geo_id` |
| `raw.food_prices` | par **mois** sur `price_date` | `geo_id` |

## Mesure du gain réel

Mesure du {utc_now()} sur `raw.weather_daily` : {_int(table_info['rows'])} lignes, {_mb(table_info['bytes'])},
{table_info['partitions']} partitions mensuelles (environ {_mb(partition_mb)} chacune).

Les mêmes requêtes sont exécutées, cache désactivé, sur trois versions des mêmes données ; les octets
sont ceux réellement traités par BigQuery. Entre parenthèses : octets évités par rapport à la version
sans optimisation.

| Requête | Usage | Sans optimisation | Clustering seul (`geo_id`) | Partition mensuelle + clustering (table du projet) |
|---|---|---|---|---|
{rows}

## Analyse

1. **Le partitionnement est très efficace.** Une requête limitée à une année ne lit que les 12 partitions
   concernées : {_pct(period['gain'])} d'octets évités. C'est le motif principal des requêtes du projet
   (périodes, saisons, mois précédant une hausse de prix).
2. **Le clustering dépend de la taille des blocs.** Selon la documentation de BigQuery, les tables ou
   partitions de plus de 64 Mo ont probablement intérêt à être mises en cluster ; en dessous,
   l'amélioration est généralement négligeable ([documentation]({CLUSTER_DOC})).
   - {cluster_finding}
   - Dans la table du projet, chaque partition mensuelle ne pèse qu'environ {_mb(partition_mb)} : elle tient
     dans un seul bloc, que le clustering ne peut pas découper. D'où le faible gain du clustering à
     l'intérieur des partitions ({_pct(market['gain'])} sur la requête « un marché, toute la période »).

## Justification du choix final

- **On garde le partitionnement mensuel** parce qu'il produit le gain mesuré le plus fort sur les requêtes
  les plus fréquentes du projet. Le mois est aussi le grain des prix, donc celui de la jointure prix-météo :
  239 partitions sur 2007-2026, contre plus de 7 000 en partitionnement journalier (limite BigQuery : 10 000).
- **Pourquoi pas le clustering seul ?** Il est préférable pour les requêtes sur un marché sur toute la période,
  mais il n'aide pas les requêtes par période, qui dominent le projet, ni même celles sur un marché pendant une
  saison, où la table du projet lit beaucoup moins. De plus, BigQuery ne peut estimer le coût d'une
  requête sur une table seulement clusterisée qu'après son exécution, alors que le partitionnement permet une
  estimation précise avant ([documentation]({CLUSTER_DOC})).
- **Limite assumée :** la documentation de BigQuery recommande des partitions plus volumineuses que les nôtres
  ([documentation]({PARTITION_DOC})). À ce volume, le partitionnement par mois élimine pourtant efficacement
  les données hors période, comme le montre la mesure.
- **On garde le clustering par `geo_id`**, car il ne coûte rien, sert les filtres et les jointures par marché,
  et deviendra efficace dès que les partitions dépasseront 64 Mo (nouvelles variables, nouveaux marchés, pas
  horaire). Les tables dbt seront conçues avec cette même contrainte de taille en tête.
- **Coût :** BigQuery facture les octets lus ; chaque octet évité est une économie directe. BigQuery facture
  toutefois au minimum 10 Mo par table interrogée, si bien qu'à ce volume le gain se mesure surtout en
  octets traités.

_Rapport généré par `orchestration/ingestion/bq_optimisation.py` (DAG `preuve_optimisation_bigquery`)._
"""
    path.write_text(text, encoding="utf-8")
    log.info("Rapport écrit : %s", path)
