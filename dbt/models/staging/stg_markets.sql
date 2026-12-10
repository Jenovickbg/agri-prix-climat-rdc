-- Un marché par ligne (sans la ligne « Market Average »).
select
    geo_id,
    any_value(mkt_name) as market_name,
    any_value(adm1_name) as province,
    any_value(adm2_name) as territory,
    any_value(lat) as latitude,
    any_value(lon) as longitude
from {{ source('raw', 'food_prices') }}
where mkt_name != 'Market Average'
group by geo_id
