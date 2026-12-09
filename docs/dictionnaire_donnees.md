# Dictionnaire des données

Deux sources réelles, reliées par le marché (`geo_id`, avec ses coordonnées) et par le mois.

| | Prix alimentaires | Météo |
|---|---|---|
| Producteur | Banque mondiale, Real Time Food Prices (à partir de données PAM, FAO et instituts nationaux) | NASA POWER (réanalyse MERRA-2) |
| Accès | [Microdata Library, étude COD_2021_RTFP_v02_M](https://microdata.worldbank.org/catalog/4490/get-microdata) | [API quotidienne par point](https://power.larc.nasa.gov/docs/services/api/temporal/daily/), sans clé |
| Version ou période | version 2026-11-18 | 2007-01-01 au 2026-11-30 |
| Grain | marché × mois (format large, 15 produits en colonnes) | marché × jour |
| Couverture | 216 marchés, 25 provinces de la RDC | les mêmes 216 marchés |
| Volume Bronze | 51 863 lignes (774 360 en format long) | 1 571 184 lignes attendues |
| Fichier Bronze | `data/bronze/food_prices/version=2026-11-18/food_prices.parquet` | `data/bronze/nasa_power/period=20070101_20261130/geo_id=<id>.parquet` |

## 1. Prix alimentaires

### Identification du marché et du mois

| Colonne | Type | Description |
|---|---|---|
| `geo_id` | texte | Identifiant unique du marché. **Clé de jointure avec la météo.** |
| `mkt_name` | texte | Nom du marché. La valeur `Market Average` désigne une moyenne, pas un marché : ces lignes sont exclues dans dbt. |
| `adm1_name` | texte | Province (25 provinces). |
| `adm2_name` | texte | Territoire ou ville. |
| `lat`, `lon` | décimal | Coordonnées du marché, utilisées pour interroger NASA POWER. |
| `price_date` | date | Premier jour du mois du prix. **Clé temporelle.** |
| `year`, `month` | entier | Année et mois de `price_date`. |
| `currency` | texte | Devise, toujours `CDF` (franc congolais). |
| `components` | texte | Liste des produits et de leur unité (1 kg, ou 1 litre pour l'huile). |

### Qualité fournie par la source

| Colonne | Type | Description |
|---|---|---|
| `data_coverage` | décimal | Couverture des observations réelles (%). Même valeur (11,13) pour tous les marchés : indicateur national. |
| `data_coverage_recent` | décimal | Même mesure sur la période récente (21,77, identique partout). |
| `index_confidence_score` | décimal | Confiance du modèle dans l'indice (0,93, identique partout). |
| `spatially_interpolated` | entier | 1 si le marché est entièrement estimé à partir de marchés voisins (0 pour tous ici). |
| `start_dense_data`, `last_survey_point` | texte | Début des données denses et dernière enquête de terrain. |

### Prix par produit

Pour chacun des 15 produits (`beans`, `cassava`, `cassava_flour`, `fish`, `fish_salted`, `fish_smoked`, `maize`, `meat_beef`, `meat_goat`, `oil`, `plantains`, `rice`, `salt`, `sugar`, `wheat_flour`), en CDF par kg (par litre pour `oil`) :

| Colonne | Description |
|---|---|
| `<produit>` | **Prix observé** sur le terrain. Vide quand il n'y a pas eu de relevé (environ 92 % des cas). |
| `o_<produit>`, `h_<produit>`, `l_<produit>`, `c_<produit>` | Estimations du modèle de la Banque mondiale : ouverture, plus haut, plus bas et **clôture** du mois. Toujours remplies. |
| `inflation_<produit>` | Variation sur un an (%). Vide pour les 12 premiers mois de chaque série. |
| `trust_<produit>` | Score de confiance de l'estimation (0 à 10). |

Les mêmes colonnes existent pour `food_price_index`, l'indice de tous les produits, sans prix observé.

**Règle du projet :** le prix de référence est `c_<produit>` (toujours disponible), accompagné d'un indicateur `is_observed` qui vaut vrai quand `<produit>` est rempli. Les analyses de lien avec la météo sont vérifiées sur les seuls prix observés.

### Colonnes ajoutées par l'ingestion

| Colonne | Description |
|---|---|
| `_source_version` | Version du fichier source (`2026-11-18`). |
| `_source_file` | Nom du fichier CSV lu. |
| `_ingested_at` | Date et heure de l'ingestion (UTC). |

## 2. Météo (NASA POWER)

| Colonne | Type | Description |
|---|---|---|
| `geo_id` | texte | Marché dont les coordonnées ont été interrogées. **Clé de jointure avec les prix.** |
| `request_lat`, `request_lon` | décimal | Coordonnées envoyées à l'API. |
| `obs_date` | date | Jour de la mesure (reconstruit à partir de `YEAR` et `DOY` dans la réponse). |
| `prectotcorr` | décimal | Pluie corrigée (mm/jour). |
| `t2m` | décimal | Température moyenne à 2 m (°C). |
| `t2m_max` | décimal | Température maximale à 2 m (°C). |
| `t2m_min` | décimal | Température minimale à 2 m (°C). |
| `_source`, `_ingested_at` | texte | Traçabilité de l'ingestion. |

La valeur `-999` de l'API (donnée indisponible) est convertie en valeur vide.

**Résolution :** chaque valeur est la moyenne d'une case de 0,5° × 0,625° (environ 55 × 70 km) contenant le marché. Des marchés proches peuvent donc recevoir la même météo. Ce n'est pas la mesure d'une station au marché.

## 3. Comment les deux sources se relient

1. La météo quotidienne est agrégée au mois dans dbt : pluie totale, température moyenne, et écart à la normale du même mois sur 2007-2026.
2. Elle est jointe aux prix par `geo_id` et par mois (`price_date` = premier jour du mois de `obs_date`).
3. Des décalages de 1 à 3 mois sont calculés, car une anomalie de pluie touche la récolte avant d'atteindre le marché.

## 4. Limites connues

- 92 % des prix sont estimés par un modèle et non observés.
- Les observations s'arrêtent en septembre 2026 ; octobre et novembre 2026 sont uniquement estimés.
- La moitié des marchés (109 sur 216) sont au Nord-Kivu, au Sud-Kivu et en Ituri ; 4 provinces n'ont qu'un marché.
- La météo au marché ne reflète pas toujours celle des zones de production, surtout pour les produits importés (riz, farine de blé, sucre) et pour Kinshasa.
- Un lien statistique entre pluie et prix n'est pas une preuve de causalité (transport, conflits et taux de change jouent aussi).
