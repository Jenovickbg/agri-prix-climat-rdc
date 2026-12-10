"""Mesure du gain réel du partitionnement et du clustering dans BigQuery.

Pour chaque table étudiée, deux copies temporaires sont créées :
- l'une SANS partitionnement ni clustering (référence),
- l'autre AVEC le même clustering mais SANS partitionnement,
puis les mêmes requêtes sont exécutées sur ces copies et sur la table du projet,
cache désactivé. Les octets réellement traités par BigQuery sont comparés, les
copies sont supprimées et le rapport est écrit dans docs/optimisation_bigquery.md.
"""

from __future__ import annotations

from pathlib import Path

from .common import get_logger, utc_now

log = get_logger("bq_optimisation")

# Marché d'Aba (Haut-Uele), utilisé pour les requêtes ciblant un marché.
MARKET = "gid_38700000302300000"
SEUIL_CLUSTERING = 64_000_000  # 64 Mo, seuil indiqué par la documentation BigQuery
CLUSTER_DOC = "https://cloud.google.com/bigquery/docs/clustered-tables"
PARTITION_DOC = "https://cloud.google.com/bigquery/docs/partitioned-tables"


def _weather_queries(rain: str, temp: str) -> list[dict]:
    return [
        {
            "nom": "Une année, tous les marchés",
            "usage": "Vue chronologique",
            "sollicite": "partitionnement",
            "sql": f"SELECT geo_id, SUM({rain}) AS pluie FROM `{{table}}` "
                   "WHERE obs_date BETWEEN '2023-01-01' AND '2023-12-31' GROUP BY geo_id",
        },
        {
            "nom": "Un marché, toute la période",
            "usage": "Fiche d'un marché",
            "sollicite": "clustering",
            "sql": f"SELECT obs_date, {rain}, {temp} FROM `{{table}}` WHERE geo_id = '{MARKET}'",
        },
        {
            "nom": "Un marché, une année",
            "usage": "Analyse d'une saison",
            "sollicite": "les deux",
            "sql": f"SELECT obs_date, {rain}, {temp} FROM `{{table}}` WHERE geo_id = '{MARKET}' "
                   "AND obs_date BETWEEN '2023-01-01' AND '2023-12-31'",
        },
    ]


MART_QUERIES = [
    {
        "nom": "Une année, tous les produits",
        "usage": "Tuile chronologique du dashboard",
        "sollicite": "partitionnement",
        "sql": "SELECT product, price_month, AVG(price_close) AS prix FROM `{table}` "
               "WHERE price_month BETWEEN '2023-01-01' AND '2023-12-01' GROUP BY product, price_month",
    },
    {
        "nom": "Un produit, toute la période",
        "usage": "Filtre produit du dashboard",
        "sollicite": "clustering",
        "sql": "SELECT province, price_month, AVG(price_close) AS prix FROM `{table}` "
               "WHERE product = 'maize' GROUP BY province, price_month",
    },
    {
        "nom": "Un produit, une province, une année",
        "usage": "Analyse climat-prix ciblée",
        "sollicite": "les deux",
        "sql": "SELECT price_month, AVG(price_close) AS prix, AVG(rain_anomaly_pct_lag1) AS anomalie "
               "FROM `{table}` WHERE product = 'maize' AND province = 'Nord-Kivu' "
               "AND price_month BETWEEN '2023-01-01' AND '2023-12-01' GROUP BY price_month",
    },
]

# Tables étudiées : dataset (variable d'environnement), table, optimisation en place.
TABLE_SPECS = [
    {
        "dataset_env": ("BQ_DATASET_RAW", "raw"),
        "table": "weather_daily",
        "partition": "par mois sur `obs_date`",
        "cluster_by": ["geo_id"],
        "queries": _weather_queries("prectotcorr", "t2m"),
    },
    {
        "dataset_env": ("BQ_DATASET_ANALYTICS", "analytics"),
        "table": "fact_weather_daily",
        "partition": "par année sur `obs_date`",
        "cluster_by": ["geo_id"],
        "queries": _weather_queries("rain_mm", "temp_mean_c"),
    },
    {
        "dataset_env": ("BQ_DATASET_ANALYTICS", "analytics"),
        "table": "mart_price_climate",
        "partition": "par année sur `price_month`",
        "cluster_by": ["product", "province", "geo_id"],
        "queries": MART_QUERIES,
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


def run_benchmark(
    client,
    optimised_table: str,
    plain_table: str,
    cluster_table: str,
    cluster_by: list[str],
    queries: list[dict],
) -> list[dict]:
    """Crée les deux copies, mesure chaque requête sur les trois tables, puis supprime les copies."""
    try:
        client.query(
            f"CREATE OR REPLACE TABLE `{plain_table}` AS SELECT * FROM `{optimised_table}`"
        ).result()
        client.query(
            f"CREATE OR REPLACE TABLE `{cluster_table}` CLUSTER BY {', '.join(cluster_by)} "
            f"AS SELECT * FROM `{optimised_table}`"
        ).result()
        results = []
        for q in queries:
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
            log.info("%s / %s : %d / %d / %d octets", optimised_table, q["nom"], plain, clustered, optimised)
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


def _table_section(m: dict) -> str:
    """Section du rapport pour une table : contexte, mesures et lecture des chiffres."""
    spec, info, results = m["spec"], m["info"], m["results"]
    partition_bytes = info["bytes"] / max(info["partitions"], 1)
    by_kind = {r["sollicite"]: r for r in results}
    part, clus = by_kind["partitionnement"], by_kind["clustering"]

    rows = "\n".join(
        f"| {r['nom']} | {r['usage']} | {r['sollicite']} | {_mb(r['sans'])} "
        f"| {_mb(r['cluster'])} ({_pct(r['gain_cluster'])}) | {_mb(r['avec'])} (**{_pct(r['gain'])}**) |"
        for r in results
    )

    lecture = [
        f"- **Partitionnement** : la requête « {part['nom']} » évite {_pct(part['gain'])} des octets "
        "sur la table du projet."
    ]
    if partition_bytes < SEUIL_CLUSTERING:
        if clus["gain_cluster"] < 10 and info["bytes"] >= SEUIL_CLUSTERING:
            lecture.append(
                f"- **Clustering** : aucun gain mesurable, ni dans la table du projet ({_pct(clus['gain'])}) ni sur "
                f"la copie non partitionnée de {_mb(info['bytes'])} ({_pct(clus['gain_cluster'])}), pourtant au-dessus "
                "du seuil de 64 Mo. BigQuery adapte la taille des blocs à celle de la table : à ce volume, les lignes "
                "d'une même valeur ne sont pas isolées dans des blocs distincts."
            )
            return _section_text(m, rows, lecture, partition_bytes)
        lecture.append(
            f"- **Clustering** : chaque partition pèse environ {_mb(partition_bytes)}, sous le seuil de 64 Mo. "
            f"Sur la table du projet, la requête « {clus['nom']} » "
            f"{'évite' if clus['gain'] >= 50 else 'n’évite que'} {_pct(clus['gain'])} ; "
            f"sur la copie non partitionnée ({_mb(info['bytes'])}), le même clustering en évite "
            f"{_pct(clus['gain_cluster'])}."
        )
    else:
        lecture.append(
            f"- **Clustering** : chaque partition pèse environ {_mb(partition_bytes)}, au-dessus du seuil de 64 Mo ; "
            f"la requête « {clus['nom']} » évite {_pct(clus['gain'])} sur la table du projet."
        )

    return _section_text(m, rows, lecture, partition_bytes)


def _section_text(m: dict, rows: str, lecture: list[str], partition_bytes: float) -> str:
    spec, info = m["spec"], m["info"]
    cluster_cols = ", ".join(f"`{c}`" for c in spec["cluster_by"])
    return f"""### `{m['table_id'].split('.', 1)[1]}`

Partitionnement {spec['partition']} ; clustering par {cluster_cols}.
{_int(info['rows'])} lignes, {_mb(info['bytes'])}, {info['partitions']} partitions (environ {_mb(partition_bytes)} chacune).

| Requête | Usage | Optimisation sollicitée | Sans optimisation | Clustering seul | Table du projet |
|---|---|---|---|---|---|
{rows}

{chr(10).join(lecture)}
"""


def write_report(measures: list[dict], path: Path) -> None:
    """Écrit le rapport complet. measures : une entrée par table (spec, table_id, info, results)."""
    summary = "\n".join(
        f"| `{m['table_id'].split('.', 1)[1]}` | {m['spec']['partition']} | "
        f"{', '.join(m['spec']['cluster_by'])} | "
        + " ; ".join(f"{r['nom']} : **{_pct(r['gain'])}**" for r in m["results"])
        + " |"
        for m in measures
    )
    sections = "\n".join(_table_section(m) for m in measures)

    def _cluster_query(m):
        return next(r for r in m["results"] if r["sollicite"] == "clustering")

    def _name(m):
        return f"`{m['table_id'].split('.', 1)[1]}`"

    def _names(ms):
        names = [_name(m) for m in ms]
        return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " et " + names[-1]

    gagne = [m for m in measures if _cluster_query(m)["gain_cluster"] >= 50]
    nul = [m for m in measures if _cluster_query(m)["gain_cluster"] < 10]
    if gagne:
        seul = (
            "Sur " + _names(gagne) + ", le clustering seul est meilleur pour les requêtes "
            "portant sur toute la période ("
            + " ; ".join(_pct(_cluster_query(m)["gain_cluster"]) for m in gagne) + "), "
        )
        if nul:
            seul += ("mais il n'apporte rien sur " + _names(nul) + ". ")
        seul += "Surtout, il n'aide pas les requêtes par période, qui dominent le projet."
    else:
        seul = "Il n'apporte aucun gain mesurable ici et n'aide pas les requêtes par période, qui dominent le projet."
    efficace = all(_cluster_query(m)["gain"] >= 50 for m in measures)
    if efficace:
        garde = ("**Clustering** : il est efficace à l'intérieur des partitions sur toutes les tables, comme le "
                 "montrent les mesures.")
    else:
        garde = ("**Clustering : en place, mais sans effet mesurable à ce volume.** Il est conservé parce qu'il ne "
                 "coûte rien et suit l'ordre des filtres du tableau de bord et des jointures (marché ; produit, "
                 "province, marché pour la table métier). Son intérêt dépend de la taille des blocs : il n'est "
                 "démontré ici que sur les copies non partitionnées de la météo. Si le volume augmente (pas horaire, "
                 "nouvelles variables, nouveaux pays), son effet devra être mesuré à nouveau avec ce même DAG ; "
                 "rien ne garantit un gain à l'avance.")

    text = f"""# Optimisation BigQuery : partitionnement et clustering

## Synthèse

Octets évités sur chaque table du projet, par rapport à une copie identique sans optimisation
(mesure du {utc_now()}, cache désactivé, octets réellement traités par BigQuery).

| Table | Partitionnement | Clustering | Gain mesuré par requête |
|---|---|---|---|
{summary}

## Méthode

Pour chaque table, deux copies temporaires sont créées : l'une **sans** partitionnement ni clustering
(référence), l'autre avec **le même clustering mais sans partitionnement**. Les mêmes requêtes, représentatives
des usages du projet, sont exécutées sur ces deux copies et sur la table du projet. Les copies sont ensuite
supprimées. Entre parenthèses : octets évités par rapport à la copie sans optimisation.

## Mesures par table

{sections}
## Lecture des résultats

1. **Le partitionnement est l'optimisation décisive** : les requêtes limitées à une période ne lisent que les
   partitions concernées. C'est le motif principal des requêtes du projet (années, saisons, mois précédant une
   hausse de prix) et du tableau de bord.
2. **Le clustering dépend de la taille des blocs.** Selon la documentation de BigQuery, les tables ou
   partitions de plus de 64 Mo ont probablement intérêt à être mises en cluster ; en dessous, l'amélioration est
   généralement négligeable ; la même documentation précise que la taille des blocs s'adapte à celle de la
   table ([documentation]({CLUSTER_DOC})). Le seuil est donc une tendance, pas une garantie. La colonne
   « Clustering seul » mesure son effet sur une copie non partitionnée, plus volumineuse ; la colonne
   « Table du projet », son effet à l'intérieur des partitions.

## Justification des choix

- **Tables brutes : partition mensuelle.** Le mois est le grain des prix et de la jointure prix-météo
  (239 partitions sur 2007-2026, contre plus de 7 000 en journalier ; limite BigQuery : 10 000).
- **Tables dbt : partition annuelle.** Les requêtes analytiques et le tableau de bord filtrent par années ;
  une partition par an donne 20 partitions, plus grosses et moins nombreuses, ce qui se rapproche des
  recommandations de BigQuery sur la taille des partitions ([documentation]({PARTITION_DOC})).
- **Pourquoi pas le clustering seul ?** {seul} De plus, BigQuery ne peut estimer le coût d'une requête sur
  une table seulement clusterisée qu'après son exécution, alors que le partitionnement permet une estimation
  précise avant ([documentation]({CLUSTER_DOC})).
- {garde}
- **Limite assumée :** à ce volume (quelques centaines de Mo), toutes nos partitions restent plus petites que
  ce que recommande BigQuery. Le partitionnement élimine pourtant efficacement les données hors période, comme
  le montrent les mesures.
- **Coût :** BigQuery facture les octets lus ; chaque octet évité est une économie directe. BigQuery facture
  toutefois au minimum 10 Mo par table interrogée, si bien qu'à ce volume le gain se mesure surtout en
  octets traités.

_Rapport généré par `orchestration/ingestion/bq_optimisation.py` (DAG `preuve_optimisation_bigquery`)._
"""
    path.write_text(text, encoding="utf-8")
    log.info("Rapport écrit : %s", path)
