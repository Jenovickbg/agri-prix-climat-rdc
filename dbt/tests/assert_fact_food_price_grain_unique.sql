-- Un seul prix par marché, produit et mois.
select geo_id, product, price_month, count(*) as n
from {{ ref('fact_food_price') }}
group by geo_id, product, price_month
having count(*) > 1
