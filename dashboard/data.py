"""Accès aux données et calculs du tableau de bord (sans Streamlit, donc testables).

Deux requêtes BigQuery, exécutées une fois puis mises en cache par l'application :
- PRICES_SQL : prix et météo agrégés par produit, province et mois (environ 90 000 lignes) ;
- CLIMATE_SQL : corrélation entre l'anomalie de pluie des 0 à 3 mois précédents et la
  variation mensuelle des prix, par produit, sur les prix estimés et sur les seuls prix observés.
"""

from __future__ import annotations

import os

import numpy as np
import pandas as pd

LAGS = [0, 1, 2, 3]


def mart_table() -> str:
    project = os.environ["GCP_PROJECT_ID"]
    dataset = os.environ.get("BQ_DATASET_ANALYTICS", "analytics")
    return f"`{project}.{dataset}.mart_price_climate`"


PRICES_SQL = """
SELECT
    product, product_name_fr, product_group, origin_type, province, price_month,
    ANY_VALUE(province_market_count) AS province_market_count,
    COUNT(*) AS n_prices,
    COUNTIF(is_observed) AS n_observed,
    AVG(price_close) AS price_close,
    AVG(IF(is_observed, price_observed, NULL)) AS price_observed,
    AVG(inflation_yoy) AS inflation_yoy,
    AVG(volatility_12m_cv) AS volatility_12m_cv,
    AVG(rain_mm) AS rain_mm,
    AVG(rain_anomaly_pct) AS rain_anomaly_pct,
    AVG(rain_anomaly_pct_lag1) AS rain_anomaly_pct_lag1,
    AVG(rain_anomaly_pct_lag2) AS rain_anomaly_pct_lag2,
    AVG(rain_anomaly_pct_lag3) AS rain_anomaly_pct_lag3
FROM {table}
GROUP BY product, product_name_fr, product_group, origin_type, province, price_month
"""

CLIMATE_SQL = """
WITH changes AS (
    SELECT
        product, product_name_fr, origin_type, is_observed,
        rain_anomaly_pct, rain_anomaly_pct_lag1, rain_anomaly_pct_lag2, rain_anomaly_pct_lag3,
        SAFE_DIVIDE(price_close - LAG(price_close) OVER w, LAG(price_close) OVER w) * 100 AS change_close,
        SAFE_DIVIDE(price_observed - LAG(price_observed) OVER w, LAG(price_observed) OVER w) * 100
            AS change_observed
    FROM {table}
    WINDOW w AS (PARTITION BY geo_id, product ORDER BY price_month)
)
SELECT
    product, product_name_fr, origin_type,
    CORR(change_close, rain_anomaly_pct) AS est_lag0,
    CORR(change_close, rain_anomaly_pct_lag1) AS est_lag1,
    CORR(change_close, rain_anomaly_pct_lag2) AS est_lag2,
    CORR(change_close, rain_anomaly_pct_lag3) AS est_lag3,
    COUNTIF(change_close IS NOT NULL) AS est_n,
    CORR(change_observed, rain_anomaly_pct) AS obs_lag0,
    CORR(change_observed, rain_anomaly_pct_lag1) AS obs_lag1,
    CORR(change_observed, rain_anomaly_pct_lag2) AS obs_lag2,
    CORR(change_observed, rain_anomaly_pct_lag3) AS obs_lag3,
    COUNTIF(change_observed IS NOT NULL) AS obs_n
FROM changes
GROUP BY product, product_name_fr, origin_type
"""


def bigquery_client():
    """Client BigQuery : compte de service des secrets Streamlit (hébergement en ligne)
    s'il existe, sinon identifiants par défaut (gcloud auth application-default login)."""
    from google.cloud import bigquery

    project = os.environ.get("GCP_PROJECT_ID")
    try:
        import streamlit as st

        info = dict(st.secrets["gcp_service_account"])
    except Exception:
        info = None
    if info:
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_info(info)
        return bigquery.Client(project=project or info["project_id"], credentials=creds)
    return bigquery.Client(project=project)


def load_prices(client) -> pd.DataFrame:
    df = client.query(PRICES_SQL.format(table=mart_table())).to_dataframe()
    df["price_month"] = pd.to_datetime(df["price_month"])
    return df


def load_climate(client) -> pd.DataFrame:
    return client.query(CLIMATE_SQL.format(table=mart_table())).to_dataframe()


# --- Calculs ------------------------------------------------------------------------

def _wmean(values: pd.Series, weights: pd.Series) -> float:
    mask = values.notna() & weights.notna() & (weights > 0)
    if not mask.any():
        return np.nan
    return float(np.average(values[mask], weights=weights[mask]))


def aggregate(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Agrège des lignes province × mois en moyennes pondérées par le nombre de prix.

    Pondérer évite qu'une province d'un seul marché pèse autant qu'une province de 50.
    """
    rows = []
    for key, g in df.groupby(by, sort=True):
        key = key if isinstance(key, tuple) else (key,)
        w = g["n_prices"]
        rows.append({
            **dict(zip(by, key)),
            "n_prices": int(w.sum()),
            "n_observed": int(g["n_observed"].sum()),
            "markets": int(g.drop_duplicates("province")["province_market_count"].sum()),
            "price_close": _wmean(g["price_close"], w),
            "price_observed": _wmean(g["price_observed"], g["n_observed"]),
            "inflation_yoy": _wmean(g["inflation_yoy"], w),
            "volatility_12m_cv": _wmean(g["volatility_12m_cv"], w),
            "rain_mm": _wmean(g["rain_mm"], w),
            **{f"rain_anomaly_lag{k}": _wmean(g[_anomaly_col(k)], w) for k in LAGS},
        })
    return pd.DataFrame(rows)


def _anomaly_col(lag: int) -> str:
    return "rain_anomaly_pct" if lag == 0 else f"rain_anomaly_pct_lag{lag}"


def select(df: pd.DataFrame, product: str, provinces: list[str] | None, years: tuple[int, int]) -> pd.DataFrame:
    out = df[(df["product"] == product)
             & (df["price_month"].dt.year >= years[0])
             & (df["price_month"].dt.year <= years[1])]
    if provinces:
        out = out[out["province"].isin(provinces)]
    return out


def kpis(selection: pd.DataFrame) -> dict:
    """Indicateurs de la sélection : dernier mois, évolution sur 12 mois, couverture."""
    if selection.empty:
        return {}
    monthly = aggregate(selection, ["price_month"]).sort_values("price_month")
    last = monthly.iloc[-1]
    year_before = monthly[monthly["price_month"] == last["price_month"] - pd.DateOffset(years=1)]
    change = np.nan
    if not year_before.empty and year_before.iloc[0]["price_close"]:
        change = 100 * (last["price_close"] / year_before.iloc[0]["price_close"] - 1)
    return {
        "last_month": last["price_month"],
        "price_close": last["price_close"],
        "change_12m_pct": change,
        "inflation_yoy": last["inflation_yoy"],
        "volatility_12m_cv": last["volatility_12m_cv"],
        "observed_share": selection["n_observed"].sum() / max(selection["n_prices"].sum(), 1),
        "markets": int(selection.drop_duplicates("province")["province_market_count"].sum()),
    }


def by_province(selection: pd.DataFrame, months: int = 12) -> pd.DataFrame:
    """Moyennes par province sur les derniers mois de la sélection."""
    if selection.empty:
        return pd.DataFrame()
    end = selection["price_month"].max()
    recent = selection[selection["price_month"] > end - pd.DateOffset(months=months)]
    return aggregate(recent, ["province"]).sort_values("inflation_yoy", ascending=False)


def climate_long(climate: pd.DataFrame, observed: bool) -> pd.DataFrame:
    """Corrélations au format long : une ligne par produit et par décalage."""
    prefix = "obs" if observed else "est"
    rows = []
    for _, r in climate.iterrows():
        for k in LAGS:
            rows.append({
                "product": r["product"],
                "product_name_fr": r["product_name_fr"],
                "origin_type": r["origin_type"],
                "lag": k,
                "corr": r[f"{prefix}_lag{k}"],
                "n": int(r[f"{prefix}_n"]),
            })
    return pd.DataFrame(rows)


def _fr(x: float, fmt: str) -> str:
    return format(x, fmt).replace(",", " ").replace(".", ",")


def strength_label(r: float) -> str:
    """Qualification usuelle de l'intensité d'une corrélation."""
    a = abs(r)
    if a < 0.1:
        return "quasi nul"
    if a < 0.3:
        return "faible"
    if a < 0.5:
        return "modéré"
    return "fort"


def insights(selection: pd.DataFrame, climate: pd.DataFrame, min_n: int = 200) -> list[str]:
    """Constats calculés à partir des données affichées (aucun texte saisi à la main)."""
    out = []
    prov = by_province(selection)
    prov = prov[prov["inflation_yoy"].notna()]
    if len(prov) >= 2:
        top, low = prov.iloc[0], prov.iloc[-1]
        out.append(
            f"Sur les 12 derniers mois, l'inflation annuelle moyenne est la plus forte en **{top['province']}** "
            f"({_fr(top['inflation_yoy'], '+.1f')} %, {top['markets']} marché(s)) et la plus faible en "
            f"**{low['province']}** ({_fr(low['inflation_yoy'], '+.1f')} %, {low['markets']} marché(s))."
        )
    if not selection.empty:
        share = selection["n_observed"].sum() / max(selection["n_prices"].sum(), 1)
        out.append(f"Seuls **{_fr(100 * share, '.0f')} %** des prix de la sélection sont observés sur le terrain ; "
                   "les autres sont des estimations du modèle de la Banque mondiale.")
    long = climate_long(climate, observed=True)
    long = long[(long["n"] >= min_n) & long["corr"].notna()]
    if not long.empty:
        best = long.loc[long["corr"].abs().idxmax()]
        lag = "le même mois" if best["lag"] == 0 else f"{best['lag']} mois avant"
        strength = strength_label(best["corr"])
        conclusion = (
            " À l'échelle mensuelle, les anomalies de pluie n'expliquent donc pas les variations de prix "
            "observées sur les marchés."
            if abs(best["corr"]) < 0.1 else ""
        )
        out.append(
            f"Sur les prix observés, le lien entre l'anomalie de pluie et la variation mensuelle des prix est "
            f"**{strength}** pour tous les produits : la corrélation la plus forte, **{_fr(best['corr'], '+.2f')}**, "
            f"concerne **{best['product_name_fr']}** ({best['origin_type'].replace('_', ' ')}) avec la pluie {lag} "
            f"({best['n']} variations mensuelles).{conclusion} Une corrélation n'est pas une causalité."
        )
    return out
