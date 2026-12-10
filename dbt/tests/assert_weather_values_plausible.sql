-- Valeurs physiquement plausibles pour la RDC.
select *
from {{ ref('fact_weather_daily') }}
where rain_mm < 0
   or temp_mean_c not between -5 and 45
   or temp_min_c > temp_max_c
