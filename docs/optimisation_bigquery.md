# Optimisation BigQuery : partitionnement et clustering

## Choix retenus

| Table | Partitionnement | Clustering |
|---|---|---|
| `raw.weather_daily` | par **mois** sur `obs_date` | `geo_id` |
| `raw.food_prices` | par **mois** sur `price_date` | `geo_id` |

## Mesure du gain réel

Mesure du 2026-12-10T00:14:57Z sur `raw.weather_daily` : 1 571 184 lignes, 219,25 Mo,
239 partitions mensuelles (environ 0,92 Mo chacune).

Les mêmes requêtes sont exécutées, cache désactivé, sur trois versions des mêmes données ; les octets
sont ceux réellement traités par BigQuery. Entre parenthèses : octets évités par rapport à la version
sans optimisation.

| Requête | Usage | Sans optimisation | Clustering seul (`geo_id`) | Partition mensuelle + clustering (table du projet) |
|---|---|---|---|---|
| Une année, tous les marchés | Vue chronologique du dashboard | 62,13 Mo | 62,13 Mo (0,0 %) | 3,12 Mo (**95,0 %**) |
| Un marché, toute la période | Fiche d'un marché | 74,70 Mo | 20,42 Mo (72,7 %) | 73,91 Mo (**1,1 %**) |
| Un marché, une année | Analyse climat-prix d'un marché sur une saison | 74,70 Mo | 20,42 Mo (72,7 %) | 3,75 Mo (**95,0 %**) |

## Analyse

1. **Le partitionnement est très efficace.** Une requête limitée à une année ne lit que les 12 partitions
   concernées : 95,0 % d'octets évités. C'est le motif principal des requêtes du projet
   (périodes, saisons, mois précédant une hausse de prix).
2. **Le clustering dépend de la taille des blocs.** Selon la documentation de BigQuery, les tables ou
   partitions de plus de 64 Mo ont probablement intérêt à être mises en cluster ; en dessous,
   l'amélioration est généralement négligeable ([documentation](https://cloud.google.com/bigquery/docs/clustered-tables)).
   - Sur une table **non partitionnée** de 219,25 Mo, le clustering par `geo_id` évite 72,7 % des octets pour la requête « un marché, toute la période » : il est donc efficace dès que les blocs de données sont assez gros.
   - Dans la table du projet, chaque partition mensuelle ne pèse qu'environ 0,92 Mo : elle tient
     dans un seul bloc, que le clustering ne peut pas découper. D'où le faible gain du clustering à
     l'intérieur des partitions (1,1 % sur la requête « un marché, toute la période »).

## Justification du choix final

- **On garde le partitionnement mensuel** parce qu'il produit le gain mesuré le plus fort sur les requêtes
  les plus fréquentes du projet. Le mois est aussi le grain des prix, donc celui de la jointure prix-météo :
  239 partitions sur 2007-2026, contre plus de 7 000 en partitionnement journalier (limite BigQuery : 10 000).
- **Pourquoi pas le clustering seul ?** Il est préférable pour les requêtes sur un marché sur toute la période,
  mais il n'aide pas les requêtes par période, qui dominent le projet, ni même celles sur un marché pendant une
  saison, où la table du projet lit beaucoup moins. De plus, BigQuery ne peut estimer le coût d'une
  requête sur une table seulement clusterisée qu'après son exécution, alors que le partitionnement permet une
  estimation précise avant ([documentation](https://cloud.google.com/bigquery/docs/clustered-tables)).
- **Limite assumée :** la documentation de BigQuery recommande des partitions plus volumineuses que les nôtres
  ([documentation](https://cloud.google.com/bigquery/docs/partitioned-tables)). À ce volume, le partitionnement par mois élimine pourtant efficacement
  les données hors période, comme le montre la mesure.
- **On garde le clustering par `geo_id`**, car il ne coûte rien, sert les filtres et les jointures par marché,
  et deviendra efficace dès que les partitions dépasseront 64 Mo (nouvelles variables, nouveaux marchés, pas
  horaire). Les tables dbt seront conçues avec cette même contrainte de taille en tête.
- **Coût :** BigQuery facture les octets lus ; chaque octet évité est une économie directe. BigQuery facture
  toutefois au minimum 10 Mo par table interrogée, si bien qu'à ce volume le gain se mesure surtout en
  octets traités.

_Rapport généré par `orchestration/ingestion/bq_optimisation.py` (DAG `preuve_optimisation_bigquery`)._
