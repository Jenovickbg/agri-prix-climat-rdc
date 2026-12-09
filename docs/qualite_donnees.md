# Qualité des données (couche Bronze)

_Rapport généré automatiquement le 2026-12-08T18:17:50Z par `orchestration/ingestion/profile_data.py`._

## 1. Prix alimentaires (Banque mondiale, RTFP)

- Fichier : `COD_RTFP_mkt_2007_2026-11-18.csv`, version `2026-11-18`
- Lignes brutes : **51 863** ; colonnes : 133
- Lignes « Market Average » (moyennes, à exclure dans dbt) : 239
- Lignes de marchés réels : **51 624**
- Marchés : **216** ; provinces : **25**
- Période : 2007-01-01 → 2026-11-01 (239 mois)
- Dernier prix observé : 2026-09-01 (les mois suivants sont uniquement estimés)
- Doublons (geo_id, price_date) : 0
- Coordonnées manquantes (marchés réels) : 0
- Devise : CDF

### Volume en format long (marché × mois × produit)

- Lignes : **774 360**
- Prix observés : **61 080** (7.9%)
- Prix seulement estimés : 713 280 (92.1%)

### Prix observés par produit

| Produit | Observés | % observé | Marchés avec observation | Estimations manquantes | Prix ≤ 0 |
|---|---|---|---|---|---|
| beans | 5 353 | 10.4 | 209 | 0 | 0 |
| cassava | 3 732 | 7.2 | 166 | 0 | 0 |
| cassava_flour | 5 376 | 10.4 | 207 | 0 | 0 |
| fish | 3 640 | 7.1 | 146 | 0 | 0 |
| fish_salted | 3 248 | 6.3 | 139 | 0 | 0 |
| fish_smoked | 3 275 | 6.3 | 132 | 0 | 0 |
| maize | 4 296 | 8.3 | 174 | 0 | 0 |
| meat_beef | 3 200 | 6.2 | 138 | 0 | 0 |
| meat_goat | 3 093 | 6.0 | 105 | 0 | 0 |
| oil | 5 574 | 10.8 | 213 | 0 | 0 |
| plantains | 3 195 | 6.2 | 109 | 0 | 0 |
| rice | 4 700 | 9.1 | 185 | 0 | 0 |
| salt | 5 019 | 9.7 | 212 | 0 | 0 |
| sugar | 4 543 | 8.8 | 174 | 0 | 0 |
| wheat_flour | 2 836 | 5.5 | 147 | 0 | 0 |

### Marchés par province

| Province | Marchés |
|---|---|
| Nord-Kivu | 50 |
| Sud-Kivu | 32 |
| Ituri | 27 |
| Kasai | 14 |
| Kasai-Central | 13 |
| Tanganyika | 12 |
| Nord-Ubangi | 7 |
| Kongo-Central | 6 |
| Kwango | 6 |
| Haut-Uele | 5 |
| Tshopo | 5 |
| Sud-Ubangi | 5 |
| Maniema | 5 |
| Haut-Katanga | 5 |
| Kasai-Oriental | 4 |
| Kwilu | 4 |
| Lualaba | 4 |
| Bas-Uele | 2 |
| Lomami | 2 |
| Kinshasa | 2 |
| Mai-Ndombe | 2 |
| Tshuapa | 1 |
| Haut-Lomami | 1 |
| Sankuru | 1 |
| Equateur | 1 |

### Prix observés par année

| Année | Prix observés |
|---|---|
| 2007 | 36 |
| 2008 | 588 |
| 2009 | 1 097 |
| 2010 | 1 191 |
| 2011 | 4 303 |
| 2012 | 4 270 |
| 2013 | 4 636 |
| 2014 | 1 938 |
| 2015 | 1 083 |
| 2016 | 990 |
| 2017 | 885 |
| 2018 | 1 595 |
| 2019 | 2 117 |
| 2020 | 4 752 |
| 2021 | 5 625 |
| 2022 | 5 133 |
| 2023 | 5 262 |
| 2024 | 5 328 |
| 2025 | 3 904 |
| 2026 | 6 347 |

## 2. Météo quotidienne (NASA POWER)

- Marchés téléchargés : **216 / 216**
- Lignes marché × jour : **1 571 184**
- Période : 2007-01-01 → 2026-11-30 (7 274 jours attendus par marché)
- Marchés avec des jours manquants : 0
- Doublons (geo_id, obs_date) : 0
- Coordonnées distinctes interrogées : 216

### Valeurs par variable

| Variable | Manquantes (-999) | Min | Moyenne | Max | Hors bornes |
|---|---|---|---|---|---|
| prectotcorr | 0 | 0.0 | 4.0 | 505.7 | 1 |
| t2m | 0 | 12.0 | 22.8 | 34.4 | 0 |
| t2m_max | 0 | 16.5 | 27.7 | 43.1 | 0 |
| t2m_min | 0 | 4.9 | 18.8 | 29.2 | 0 |
