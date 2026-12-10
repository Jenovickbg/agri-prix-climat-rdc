-- Météo agrégée au mois, avec la normale du même mois calendaire (2007-2026)
-- et l'écart à cette normale (anomalie).
with monthly as (
    select
        geo_id,
        date_trunc(obs_date, month) as month_date,
        sum(rain_mm) as rain_mm,
        avg(temp_mean_c) as temp_mean_c,
        avg(temp_max_c) as temp_max_c,
        avg(temp_min_c) as temp_min_c,
        countif(is_extreme_rain) as extreme_rain_days,
        count(*) as days_observed
    from {{ ref('stg_weather_daily') }}
    group by geo_id, month_date
),

normals as (
    -- Seuls les mois complets entrent dans le calcul de la normale.
    select
        geo_id,
        extract(month from month_date) as month_num,
        avg(rain_mm) as rain_normal_mm,
        avg(temp_mean_c) as temp_normal_c
    from monthly
    where days_observed >= 28
    group by geo_id, month_num
)

select
    m.*,
    n.rain_normal_mm,
    n.temp_normal_c,
    safe_divide(m.rain_mm - n.rain_normal_mm, n.rain_normal_mm) * 100 as rain_anomaly_pct,
    m.temp_mean_c - n.temp_normal_c as temp_anomaly_c
from monthly as m
left join normals as n
    on m.geo_id = n.geo_id
    and extract(month from m.month_date) = n.month_num
