# Tableau de bord et constats

Tableau de bord Streamlit construit sur `analytics.mart_price_climate` (dbt, BigQuery).
Lancement : `docker compose up -d dashboard`, puis http://localhost:8501.

## Contenu

| Élément | Type | Ce qu'il montre |
|---|---|---|
| Indicateurs | 5 chiffres clés | Prix du dernier mois et variation sur 12 mois, inflation des marchés, volatilité, part de prix observés, marchés couverts |
| Évolution du prix et anomalie de pluie | **Tuile chronologique** | Prix mensuel (estimé et observé) et écart de la pluie à la normale, décalé de 0 à 3 mois |
| Inflation par province | **Tuile catégorielle** | Inflation annuelle moyenne des 12 derniers mois, avec le nombre de marchés de chaque province |
| Lien pluie-prix par produit | **Tuile catégorielle** | Corrélation entre la variation mensuelle des prix et l'anomalie de pluie, pour 15 produits et 4 décalages |
| Constats | Texte calculé | Phrases produites automatiquement à partir de la sélection en cours |

Filtres : produit, provinces, période, décalage de la pluie, prix observés seulement.
Les moyennes sont pondérées par le nombre de prix, pour qu'une province d'un seul marché ne pèse pas autant
qu'une province de 50.

![Évolution du prix du maïs et anomalie de pluie](dashboard/evolution_prix_pluie.png)

![Inflation par province et lien pluie-prix](dashboard/provinces_correlations.png)

![Constats calculés](dashboard/constats.png)

## Constats (maïs, toutes provinces, 2017-2026, données version 2026-11-18)

1. **Le prix du maïs a plus que doublé en francs congolais depuis 2017.** Autour de 500 à 700 CDF/kg jusqu'en
   2021, il monte à partir de 2022 et se situe vers 1 400 à 1 700 CDF/kg depuis 2024 (1 404 CDF/kg en novembre
   2026, en baisse de 3,1 % sur un an). Ces prix sont nominaux : une partie de la hausse reflète la dépréciation
   du franc congolais, que le tableau de bord ne corrige pas.
2. **Les évolutions récentes divergent fortement selon les provinces.** Sur les 12 derniers mois, l'inflation
   annuelle moyenne du maïs va de +29,7 % au Sud-Ubangi (5 marchés) à -33,4 % au Lomami (2 marchés) ; elle est
   positive dans le nord et l'est (Sud-Ubangi, Haut-Uele, Ituri, Bas-Uele) et négative dans la plupart des autres
   provinces. Plusieurs provinces ne comptent que 1 ou 2 marchés : leurs chiffres sont fragiles.
3. **La base repose surtout sur des estimations.** Seuls 11 % des prix de la sélection sont observés sur le
   terrain ; le reste est estimé par le modèle de la Banque mondiale. Les prix observés sont aussi bien plus
   volatils que les estimations, qui lissent les variations.
4. **Le lien mensuel entre pluie et prix est quasi nul, pour tous les produits.** Sur les prix observés, toutes
   les corrélations entre l'anomalie de pluie (même mois ou 1 à 3 mois avant) et la variation mensuelle des prix
   restent comprises entre -0,03 et +0,05. La plus forte, +0,05, concerne le manioc avec la pluie de deux mois
   avant (3 168 variations mensuelles). Les produits locaux ne se distinguent pas des produits souvent importés.

## Interprétation et limites

Ne pas trouver de lien est un résultat à part entière. Plusieurs raisons peuvent l'expliquer, sans qu'on puisse
les départager avec ces seules données :

- **La météo mesurée n'est pas celle des zones de production.** NASA POWER donne une moyenne sur environ
  55 × 70 km autour de chaque marché ; les denrées peuvent venir de loin.
- **Le mois est sans doute un grain trop fin.** Une sécheresse agit sur une récolte, donc sur une saison ;
  ses effets peuvent être étalés ou décalés au-delà de trois mois.
- **D'autres facteurs dominent les prix** : transport, insécurité (en particulier dans l'est), taux de change
  du franc congolais, importations.
- **92 % des prix sont estimés** ; la corrélation est calculée sur les seuls prix observés, plus rares.
- **Une corrélation n'est pas une causalité**, et une corrélation nulle n'exclut pas un effet non linéaire
  (par exemple, seulement lors des sécheresses extrêmes).

Pistes : agréger la pluie sur une saison de culture complète, cibler les zones de production plutôt que les
marchés, isoler les mois de pluie extrême, et corriger les prix de l'inflation générale ou du taux de change.
