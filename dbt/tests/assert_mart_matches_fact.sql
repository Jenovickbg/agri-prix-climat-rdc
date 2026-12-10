-- La table du dashboard ne perd ni ne duplique aucun prix lors des jointures.
select
    (select count(*) from {{ ref('fact_food_price') }}) as fait,
    (select count(*) from {{ ref('mart_price_climate') }}) as mart
from (select 1)
where (select count(*) from {{ ref('fact_food_price') }})
   != (select count(*) from {{ ref('mart_price_climate') }})
