-- Aucun prix nul ou négatif.
select *
from {{ ref('fact_food_price') }}
where price_close <= 0 or price_observed <= 0
