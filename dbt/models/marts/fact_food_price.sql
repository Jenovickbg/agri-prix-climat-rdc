-- Fait : prix d'un produit sur un marché pour un mois (774 360 lignes attendues).
{{
    config(
        partition_by={'field': 'price_month', 'data_type': 'date', 'granularity': 'year'},
        cluster_by=['product', 'geo_id']
    )
}}

select
    geo_id,
    product,
    price_month,
    price_close,
    price_open,
    price_high,
    price_low,
    price_observed,
    is_observed,
    inflation_yoy,
    trust_score,
    currency
from {{ ref('stg_food_prices') }}
