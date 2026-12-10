"""Tableau de bord : prix alimentaires et climat en RDC.

Lancement local : docker compose up -d dashboard   puis http://localhost:8501
Source : BigQuery, table analytics.mart_price_climate (construite par dbt).
"""

from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

import data

st.set_page_config(page_title="Prix alimentaires et climat en RDC", page_icon="🌾", layout="wide")

MIN_N = 200  # en dessous, une corrélation est trop fragile pour être affichée


def fr(x: float, fmt: str) -> str:
    """Nombre au format français : virgule décimale, espace pour les milliers."""
    return format(x, fmt).replace(",", " ").replace(".", ",")


@st.cache_data(ttl=3600, show_spinner="Chargement des données depuis BigQuery...")
def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    client = data.bigquery_client()
    return data.load_prices(client), data.load_climate(client)


prices, climate = load()

# --- Filtres ------------------------------------------------------------------------
st.sidebar.header("Filtres")
products = (prices[["product", "product_name_fr"]].drop_duplicates()
            .sort_values("product_name_fr").set_index("product")["product_name_fr"])
default_product = "maize" if "maize" in products.index else products.index[0]
product = st.sidebar.selectbox("Produit", products.index, index=list(products.index).index(default_product),
                               format_func=lambda p: products[p])
provinces = st.sidebar.multiselect("Provinces", sorted(prices["province"].unique()),
                                   placeholder="Toutes les provinces")
y_min, y_max = int(prices["price_month"].dt.year.min()), int(prices["price_month"].dt.year.max())
years = st.sidebar.slider("Période", y_min, y_max, (max(y_min, y_max - 9), y_max))
lag = st.sidebar.radio("Pluie comparée aux prix", data.LAGS, index=1, horizontal=True,
                       format_func=lambda k: "même mois" if k == 0 else f"{k} mois avant")
observed_only = st.sidebar.toggle("Corrélations : prix observés seulement", value=True)
st.sidebar.caption("Prix nominaux en francs congolais (CDF) par kg, ou par litre pour l'huile.")

selection = data.select(prices, product, provinces, years)
name = products[product]

# --- En-tête et indicateurs ---------------------------------------------------------
st.title("Prix alimentaires et climat en RDC")
st.caption("Banque mondiale (Real Time Food Prices, version 2026-11-18) et NASA POWER · "
           "216 marchés, 25 provinces, 2007-2026")

if selection.empty:
    st.warning("Aucune donnée pour cette sélection.")
    st.stop()

k = data.kpis(selection)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric(f"Prix ({k['last_month']:%m/%Y})", fr(k["price_close"], ",.0f") + " CDF",
          None if pd.isna(k["change_12m_pct"]) else fr(k["change_12m_pct"], "+.1f") + " % en 12 mois",
          help="Prix moyen pondéré par le nombre de marchés ; variation par rapport au même mois un an plus tôt.",
          delta_color="inverse")
c2.metric("Inflation des marchés",
          "n.d." if pd.isna(k["inflation_yoy"]) else fr(k["inflation_yoy"], "+.1f") + " %",
          help="Moyenne des inflations sur un an calculées par la Banque mondiale pour chaque marché. "
               "Elle peut différer de l'évolution du prix moyen, qui dépend aussi du poids de chaque province.")
c3.metric("Volatilité (12 mois)",
          "n.d." if pd.isna(k["volatility_12m_cv"]) else fr(100 * k["volatility_12m_cv"], ".1f") + " %",
          help="Coefficient de variation du prix (écart type / moyenne) sur 12 mois glissants.")
c4.metric("Prix observés", fr(100 * k["observed_share"], ".0f") + " %",
          help="Part des prix relevés sur le terrain ; les autres sont estimés par la Banque mondiale.")
c5.metric("Marchés couverts", k["markets"])

# --- Tuile chronologique ------------------------------------------------------------
st.subheader(f"Évolution du prix de {name.lower()} et anomalie de pluie")
monthly = data.aggregate(selection, ["price_month"])
anomaly = f"rain_anomaly_lag{lag}"
base = alt.Chart(monthly).encode(x=alt.X("price_month:T", title=None, axis=alt.Axis(format="%m/%Y")))
bars = base.mark_bar(opacity=0.35).encode(
    y=alt.Y(f"{anomaly}:Q", title="Anomalie de pluie (%)"),
    color=alt.condition(f"datum.{anomaly} < 0", alt.value("#C0504D"), alt.value("#4F81BD")),
    tooltip=[alt.Tooltip("price_month:T", title="Mois", format="%m/%Y"),
             alt.Tooltip(f"{anomaly}:Q", title="Anomalie de pluie (%)", format="+.1f")],
)
lines = base.transform_fold(["price_close", "price_observed"], as_=["série", "prix"]).mark_line(point=False).encode(
    y=alt.Y("prix:Q", title="Prix (CDF)", scale=alt.Scale(zero=False),
            axis=alt.Axis(labelExpr="replace(format(datum.value, ',.0f'), ',', ' ')")),
    color=alt.Color("série:N", title=None, scale=alt.Scale(
        domain=["price_close", "price_observed"], range=["#1F4E79", "#E69F00"]),
        legend=alt.Legend(orient="top", labelExpr="datum.value == 'price_close' ? 'Prix (estimation de clôture)' : 'Prix observés'")),
    tooltip=[alt.Tooltip("price_month:T", title="Mois", format="%m/%Y"),
             alt.Tooltip("prix:Q", title="Prix (CDF)", format=",.0f")],
)
st.altair_chart(alt.layer(bars, lines).resolve_scale(y="independent").properties(height=360),
                width="stretch")
st.caption("Barres : écart de la pluie à la normale du même mois "
           + ("du même mois" if lag == 0 else f"{lag} mois avant le prix")
           + " (bleu : plus humide ; rouge : plus sec). Prix moyens pondérés par le nombre de marchés.")

# --- Tuiles catégorielles -----------------------------------------------------------
left, right = st.columns(2)

with left:
    st.subheader("Inflation par province (12 derniers mois)")
    prov = data.by_province(selection).dropna(subset=["inflation_yoy"])
    prov["libellé"] = prov["province"] + " (" + prov["markets"].astype(str) + ")"
    chart = alt.Chart(prov).mark_bar().encode(
        x=alt.X("inflation_yoy:Q", title="Inflation annuelle moyenne (%)"),
        y=alt.Y("libellé:N", sort="-x", title=None),
        color=alt.condition("datum.inflation_yoy > 0", alt.value("#C0504D"), alt.value("#4F81BD")),
        tooltip=[alt.Tooltip("province:N", title="Province"),
                 alt.Tooltip("inflation_yoy:Q", title="Inflation (%)", format="+.1f"),
                 alt.Tooltip("price_close:Q", title="Prix moyen (CDF)", format=",.0f"),
                 alt.Tooltip("markets:Q", title="Marchés")],
    ).properties(height=max(220, 24 * len(prov)))
    st.altair_chart(chart, width="stretch")
    st.caption("Entre parenthèses : nombre de marchés de la province. "
               "Une province d'un seul marché est peu représentative.")

with right:
    st.subheader("Lien pluie-prix par produit")
    long = data.climate_long(climate, observed=observed_only)
    long.loc[long["n"] < MIN_N, "corr"] = None  # échantillon trop petit : case grise
    long["décalage"] = long["lag"].map(lambda k: "même mois" if k == 0 else f"{k} mois avant")
    order = ["même mois", "1 mois avant", "2 mois avant", "3 mois avant"]
    long["libellé"] = long["corr"].map(lambda c: "n.d." if pd.isna(c) else fr(c, "+.2f"))
    x = alt.X("décalage:N", sort=order, title="Anomalie de pluie",
              axis=alt.Axis(labelAngle=0, labelLimit=120, orient="top"))
    y = alt.Y("product_name_fr:N", title=None, sort=alt.EncodingSortField("origin_type"),
              axis=alt.Axis(labelOverlap=False, labelLimit=200))
    grid = alt.Chart(long).encode(x=x, y=y)
    # Fond gris pour toutes les cases ; les corrélations disponibles sont colorées par-dessus.
    background = grid.mark_rect(color="#DDDDDD", stroke="white")
    heat = grid.mark_rect(stroke="white").encode(
        color=alt.Color("corr:Q", title="Corrélation",
                        scale=alt.Scale(scheme="redblue", domain=[-0.3, 0.3], reverse=True, clamp=True)),
        tooltip=[alt.Tooltip("product_name_fr:N", title="Produit"),
                 alt.Tooltip("origin_type:N", title="Origine"),
                 alt.Tooltip("décalage:N", title="Pluie"),
                 alt.Tooltip("libellé:N", title="Corrélation"),
                 alt.Tooltip("n:Q", title="Variations mensuelles")],
    )
    labels = grid.mark_text(fontSize=11).encode(text="libellé:N", color=alt.value("black"))
    height = 30 * long["product"].nunique()
    st.altair_chart((background + heat + labels).properties(height=height), width="stretch")
    st.caption("Corrélation entre la variation mensuelle du prix et l'anomalie de pluie, tous marchés confondus. "
               + ("Prix observés seulement." if observed_only else "Prix estimés (clôture).")
               + f" Case grise : moins de {MIN_N} variations mensuelles, échantillon trop petit."
               + " Une corrélation n'est pas une causalité.")

# --- Constats -----------------------------------------------------------------------
st.subheader("Constats")
for line in data.insights(selection, climate, min_n=MIN_N):
    st.markdown(f"- {line}")
st.caption("Constats calculés automatiquement à partir de la sélection en cours.")

with st.expander("Sources et limites"):
    st.markdown(
        "- **Prix** : Banque mondiale, Real Time Food Prices (RDC), version 2026-11-18. Environ 92 % des prix sont "
        "estimés par un modèle ; le filtre « prix observés » permet de s'en tenir aux relevés de terrain.\n"
        "- **Météo** : NASA POWER (réanalyse), moyenne sur une zone d'environ 55 × 70 km autour de chaque marché.\n"
        "- **Couverture** : la moitié des marchés sont au Nord-Kivu, au Sud-Kivu et en Ituri.\n"
        "- **Origine des produits** (local, mixte, souvent importé) : classification indicative du groupe.\n"
        "- Prix nominaux, non corrigés de l'inflation générale ni du taux de change."
    )
