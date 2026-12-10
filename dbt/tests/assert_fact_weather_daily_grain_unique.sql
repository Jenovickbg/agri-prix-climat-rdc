-- Une seule mesure météo par marché et par jour.
select geo_id, obs_date, count(*) as n
from {{ ref('fact_weather_daily') }}
group by geo_id, obs_date
having count(*) > 1
