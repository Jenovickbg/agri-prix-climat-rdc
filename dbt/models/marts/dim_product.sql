-- Dimension produit, à partir de la table de référence seeds/products.csv.
select
    product,
    product_name_fr,
    unit,
    product_group,
    origin_type
from {{ ref('products') }}
