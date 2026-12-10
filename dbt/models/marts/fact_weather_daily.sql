-- Fait : météo d'un marché pour un jour (1 571 184 lignes attendues).
{{
    config(
        partition_by={'field': 'obs_date', 'data_type': 'date', 'granularity': 'year'},
        cluster_by=['geo_id']
    )
}}

select
    geo_id,
    obs_date,
    date_trunc(obs_date, month) as month_date,
    rain_mm,
    temp_mean_c,
    temp_max_c,
    temp_min_c,
    is_extreme_rain
from {{ ref('stg_weather_daily') }}
