-- Météo quotidienne renommée et typée ; les pluies extrêmes sont signalées, pas supprimées.
select
    geo_id,
    obs_date,
    prectotcorr as rain_mm,
    t2m as temp_mean_c,
    t2m_max as temp_max_c,
    t2m_min as temp_min_c,
    prectotcorr > {{ var('extreme_rain_mm') }} as is_extreme_rain
from {{ source('raw', 'weather_daily') }}
