# Optimisation BigQuery : partitionnement et clustering

## Synthèse

Octets évités sur chaque table du projet, par rapport à une copie identique sans optimisation
(mesure du 2026-12-10T01:10:52Z, cache désactivé, octets réellement traités par BigQuery).

| Table | Partitionnement | Clustering | Gain mesuré par requête |
|---|---|---|---|
| `raw.weather_daily` | par mois sur `obs_date` | geo_id | Une année, tous les marchés : **95,0 %** ; Un marché, toute la période : **0,8 %** ; Un marché, une année : **95,0 %** |
| `analytics.fact_weather_daily` | par année sur `obs_date` | geo_id | Une année, tous les marchés : **95,0 %** ; Un marché, toute la période : **4,3 %** ; Un marché, une année : **95,0 %** |
| `analytics.mart_price_climate` | par année sur `price_month` | product, province, geo_id | Une année, tous les produits : **95,0 %** ; Un produit, toute la période : **0,0 %** ; Un produit, une province, une année : **95,0 %** |

## Méthode

Pour chaque table, deux copies temporaires sont créées : l'une **sans** partitionnement ni clustering
(référence), l'autre avec **le même clustering mais sans partitionnement**. Les mêmes requêtes, représentatives
des usages du projet, sont exécutées sur ces deux copies et sur la table du projet. Les copies sont ensuite
supprimées. Entre parenthèses : octets évités par rapport à la copie sans optimisation.

## Mesures par table

### `raw.weather_daily`

Partitionnement par mois sur `obs_date` ; clustering par `geo_id`.
1 571 184 lignes, 219,25 Mo, 239 partitions (environ 0,92 Mo chacune).

| Requête | Usage | Optimisation sollicitée | Sans optimisation | Clustering seul | Table du projet |
|---|---|---|---|---|---|
| Une année, tous les marchés | Vue chronologique | partitionnement | 62,13 Mo | 62,13 Mo (0,0 %) | 3,12 Mo (**95,0 %**) |
| Un marché, toute la période | Fiche d'un marché | clustering | 74,70 Mo | 18,02 Mo (75,9 %) | 74,10 Mo (**0,8 %**) |
| Un marché, une année | Analyse d'une saison | les deux | 74,70 Mo | 18,02 Mo (75,9 %) | 3,75 Mo (**95,0 %**) |

- **Partitionnement** : la requête « Une année, tous les marchés » évite 95,0 % des octets sur la table du projet.
- **Clustering** : chaque partition pèse environ 0,92 Mo, sous le seuil de 64 Mo. Sur la table du projet, la requête « Un marché, toute la période » n’évite que 0,8 % ; sur la copie non partitionnée (219,25 Mo), le même clustering en évite 75,9 %.

### `analytics.fact_weather_daily`

Partitionnement par année sur `obs_date` ; clustering par `geo_id`.
1 571 184 lignes, 113,98 Mo, 20 partitions (environ 5,70 Mo chacune).

| Requête | Usage | Optimisation sollicitée | Sans optimisation | Clustering seul | Table du projet |
|---|---|---|---|---|---|
| Une année, tous les marchés | Vue chronologique | partitionnement | 62,13 Mo | 62,13 Mo (0,0 %) | 3,12 Mo (**95,0 %**) |
| Un marché, toute la période | Fiche d'un marché | clustering | 74,70 Mo | 17,34 Mo (76,8 %) | 71,51 Mo (**4,3 %**) |
| Un marché, une année | Analyse d'une saison | les deux | 74,70 Mo | 17,34 Mo (76,8 %) | 3,75 Mo (**95,0 %**) |

- **Partitionnement** : la requête « Une année, tous les marchés » évite 95,0 % des octets sur la table du projet.
- **Clustering** : chaque partition pèse environ 5,70 Mo, sous le seuil de 64 Mo. Sur la table du projet, la requête « Un marché, toute la période » n’évite que 4,3 % ; sur la copie non partitionnée (113,98 Mo), le même clustering en évite 76,8 %.

### `analytics.mart_price_climate`

Partitionnement par année sur `price_month` ; clustering par `product`, `province`, `geo_id`.
774 360 lignes, 169,13 Mo, 20 partitions (environ 8,46 Mo chacune).

| Requête | Usage | Optimisation sollicitée | Sans optimisation | Clustering seul | Table du projet |
|---|---|---|---|---|---|
| Une année, tous les produits | Tuile chronologique du dashboard | partitionnement | 19,62 Mo | 19,62 Mo (0,0 %) | 0,98 Mo (**95,0 %**) |
| Un produit, toute la période | Filtre produit du dashboard | clustering | 27,66 Mo | 27,66 Mo (0,0 %) | 27,66 Mo (**0,0 %**) |
| Un produit, une province, une année | Analyse climat-prix ciblée | les deux | 33,83 Mo | 33,83 Mo (0,0 %) | 1,70 Mo (**95,0 %**) |

- **Partitionnement** : la requête « Une année, tous les produits » évite 95,0 % des octets sur la table du projet.
- **Clustering** : aucun gain mesurable, ni dans la table du projet (0,0 %) ni sur la copie non partitionnée de 169,13 Mo (0,0 %), pourtant au-dessus du seuil de 64 Mo. BigQuery adapte la taille des blocs à celle de la table : à ce volume, les lignes d'une même valeur ne sont pas isolées dans des blocs distincts.

## Lecture des résultats

1. **Le partitionnement est l'optimisation décisive** : les requêtes limitées à une période ne lisent que les
   partitions concernées. C'est le motif principal des requêtes du projet (années, saisons, mois précédant une
   hausse de prix) et du tableau de bord.
2. **Le clustering dépend de la taille des blocs.** Selon la documentation de BigQuery, les tables ou
   partitions de plus de 64 Mo ont probablement intérêt à être mises en cluster ; en dessous, l'amélioration est
   généralement négligeable ; la même documentation précise que la taille des blocs s'adapte à celle de la
   table ([documentation](https://cloud.google.com/bigquery/docs/clustered-tables)). Le seuil est donc une tendance, pas une garantie. La colonne
   « Clustering seul » mesure son effet sur une copie non partitionnée, plus volumineuse ; la colonne
   « Table du projet », son effet à l'intérieur des partitions.

## Justification des choix

- **Tables brutes : partition mensuelle.** Le mois est le grain des prix et de la jointure prix-météo
  (239 partitions sur 2007-2026, contre plus de 7 000 en journalier ; limite BigQuery : 10 000).
- **Tables dbt : partition annuelle.** Les requêtes analytiques et le tableau de bord filtrent par années ;
  une partition par an donne 20 partitions, plus grosses et moins nombreuses, ce qui se rapproche des
  recommandations de BigQuery sur la taille des partitions ([documentation](https://cloud.google.com/bigquery/docs/partitioned-tables)).
- **Pourquoi pas le clustering seul ?** Sur `raw.weather_daily` et `analytics.fact_weather_daily`, le clustering seul est meilleur pour les requêtes portant sur toute la période (75,9 % ; 76,8 %), mais il n'apporte rien sur `analytics.mart_price_climate`. Surtout, il n'aide pas les requêtes par période, qui dominent le projet. De plus, BigQuery ne peut estimer le coût d'une requête sur
  une table seulement clusterisée qu'après son exécution, alors que le partitionnement permet une estimation
  précise avant ([documentation](https://cloud.google.com/bigquery/docs/clustered-tables)).
- **Clustering : en place, mais sans effet mesurable à ce volume.** Il est conservé parce qu'il ne coûte rien et suit l'ordre des filtres du tableau de bord et des jointures (marché ; produit, province, marché pour la table métier). Son intérêt dépend de la taille des blocs : il n'est démontré ici que sur les copies non partitionnées de la météo. Si le volume augmente (pas horaire, nouvelles variables, nouveaux pays), son effet devra être mesuré à nouveau avec ce même DAG ; rien ne garantit un gain à l'avance.
- **Limite assumée :** à ce volume (quelques centaines de Mo), toutes nos partitions restent plus petites que
  ce que recommande BigQuery. Le partitionnement élimine pourtant efficacement les données hors période, comme
  le montrent les mesures.
- **Coût :** BigQuery facture les octets lus ; chaque octet évité est une économie directe. BigQuery facture
  toutefois au minimum 10 Mo par table interrogée, si bien qu'à ce volume le gain se mesure surtout en
  octets traités.

_Rapport généré par `orchestration/ingestion/bq_optimisation.py` (DAG `preuve_optimisation_bigquery`)._
