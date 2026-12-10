-- Prix au format long : une ligne par marché, mois et produit.
-- Les lignes « Market Average » (moyennes nationales, pas des marchés) sont exclues.
with source as (
    select *
    from {{ source('raw', 'food_prices') }}
    where mkt_name != 'Market Average'
)

{% for p in var('products') %}
select
    geo_id,
    price_date as price_month,
    '{{ p }}' as product,
    currency,
    {{ p }} as price_observed,
    o_{{ p }} as price_open,
    h_{{ p }} as price_high,
    l_{{ p }} as price_low,
    c_{{ p }} as price_close,
    inflation_{{ p }} as inflation_yoy,
    trust_{{ p }} as trust_score,
    {{ p }} is not null as is_observed
from source
{% if not loop.last %}union all{% endif %}
{% endfor %}
