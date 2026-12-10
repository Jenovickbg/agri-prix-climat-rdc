-- Complétude : chaque marché a un prix pour chaque produit et chaque mois
-- (216 × 15 × 239 = 774 360 lignes avec la version 2026-11-18).
with expected as (
    select
        (select count(*) from {{ ref('dim_market') }})
        * (select count(*) from {{ ref('dim_product') }})
        * (select count(*) from {{ ref('dim_date') }}) as n
),
actual as (
    select count(*) as n from {{ ref('fact_food_price') }}
)
select expected.n as attendu, actual.n as obtenu
from expected, actual
where expected.n != actual.n
