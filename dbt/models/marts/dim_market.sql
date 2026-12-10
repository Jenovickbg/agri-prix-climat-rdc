-- Dimension marché, avec le nombre de marchés de sa province (à afficher à côté
-- des moyennes provinciales, car la couverture est très inégale).
select
    geo_id,
    market_name,
    territory,
    province,
    latitude,
    longitude,
    count(*) over (partition by province) as province_market_count
from {{ ref('stg_markets') }}
