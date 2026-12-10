-- Table métier du dashboard : prix joints à la météo du même mois et des 1 à 3 mois
-- précédents (une anomalie de pluie touche la récolte avant d'atteindre le marché),
-- avec la volatilité des prix sur 12 mois glissants.
{{
    config(
        partition_by={'field': 'price_month', 'data_type': 'date', 'granularity': 'year'},
        cluster_by=['product', 'province', 'geo_id']
    )
}}

with weather as (
    select
        geo_id,
        month_date,
        rain_mm,
        rain_anomaly_pct,
        temp_mean_c,
        temp_anomaly_c,
        extreme_rain_days,
        lag(rain_anomaly_pct, 1) over w as rain_anomaly_pct_lag1,
        lag(rain_anomaly_pct, 2) over w as rain_anomaly_pct_lag2,
        lag(rain_anomaly_pct, 3) over w as rain_anomaly_pct_lag3,
        lag(temp_anomaly_c, 1) over w as temp_anomaly_c_lag1
    from {{ ref('int_weather_monthly') }}
    window w as (partition by geo_id order by month_date)
)

select
    f.geo_id,
    m.market_name,
    m.province,
    m.province_market_count,
    f.product,
    p.product_name_fr,
    p.product_group,
    p.origin_type,
    f.price_month,
    d.year,
    d.month_num,
    f.price_close,
    f.price_observed,
    f.is_observed,
    f.inflation_yoy,
    safe_divide(
        stddev(f.price_close) over v12,
        avg(f.price_close) over v12
    ) as volatility_12m_cv,
    w.rain_mm,
    w.rain_anomaly_pct,
    w.rain_anomaly_pct_lag1,
    w.rain_anomaly_pct_lag2,
    w.rain_anomaly_pct_lag3,
    w.temp_mean_c,
    w.temp_anomaly_c,
    w.temp_anomaly_c_lag1,
    w.extreme_rain_days
from {{ ref('fact_food_price') }} as f
inner join {{ ref('dim_market') }} as m on f.geo_id = m.geo_id
inner join {{ ref('dim_product') }} as p on f.product = p.product
inner join {{ ref('dim_date') }} as d on f.price_month = d.month_date
left join weather as w on f.geo_id = w.geo_id and f.price_month = w.month_date
window v12 as (
    partition by f.geo_id, f.product
    order by f.price_month
    rows between 11 preceding and current row
)
