-- Dimension mois : un mois par ligne, sur toute la période des prix.
with bounds as (
    select min(price_month) as first_month, max(price_month) as last_month
    from {{ ref('stg_food_prices') }}
)

select
    month_date,
    extract(year from month_date) as year,
    extract(quarter from month_date) as quarter,
    extract(month from month_date) as month_num,
    format_date('%Y-%m', month_date) as year_month,
    ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août',
     'septembre', 'octobre', 'novembre', 'décembre'][offset(extract(month from month_date) - 1)]
        as month_name_fr
from bounds,
    unnest(generate_date_array(first_month, last_month, interval 1 month)) as month_date
