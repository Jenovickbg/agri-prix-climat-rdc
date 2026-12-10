# Optimisation BigQuery : partitionnement et clustering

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

Mesure du 2026-12-09T23:59:32Z sur `raw.weather_daily` (1 571 184 lignes, 219,25 Mo),
comparée à une copie identique **sans** partitionnement ni clustering. Cache désactivé ;
octets réellement traités, relevés par BigQuery.

| Requête | Usage | Optimisation sollicitée | Sans optimisation | Avec optimisation | Octets évités |
|---|---|---|---|---|---|
| Une année, tous les marchés | Vue chronologique du dashboard (filtre sur une période) | partitionnement | 62,13 Mo | 3,12 Mo | **95,0 %** |
| Un marché, toute la période | Fiche d'un marché (filtre sur geo_id) | clustering | 74,70 Mo | 73,91 Mo | **1,1 %** |
| Un marché, une année | Analyse climat-prix d'un marché sur une saison | partitionnement + clustering | 74,70 Mo | 3,75 Mo | **95,0 %** |

_Rapport généré par `orchestration/ingestion/bq_optimisation.py` (DAG `preuve_optimisation_bigquery`).
BigQuery facture au minimum 10 Mo par table interrogée : à ce volume, le gain se mesure surtout en octets traités._
