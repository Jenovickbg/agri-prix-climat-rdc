"""Tests du tableau de bord, sans BigQuery : données synthétiques."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard"
sys.path.insert(0, str(DASHBOARD))

import data  # noqa: E402


def fake_prices() -> pd.DataFrame:
    rows = []
    months = pd.date_range("2023-01-01", "2025-12-01", freq="MS")
    provinces = {"Nord-Kivu": 50, "Kinshasa": 2, "Tshuapa": 1}
    for product, name, origin in [("maize", "Maïs", "local"), ("rice", "Riz", "souvent_importe")]:
        for p_i, (prov, n_mkts) in enumerate(provinces.items()):
            for m_i, month in enumerate(months):
                rows.append({
                    "product": product, "product_name_fr": name, "product_group": "Céréales",
                    "origin_type": origin, "province": prov, "price_month": month,
                    "province_market_count": n_mkts, "n_prices": n_mkts,
                    "n_observed": n_mkts // 5,
                    "price_close": 1000.0 + 10 * m_i + 100 * p_i,
                    "price_observed": 1000.0 + 10 * m_i + 100 * p_i if n_mkts >= 5 else np.nan,
                    "inflation_yoy": np.nan if m_i < 12 else 5.0 * (p_i + 1),
                    "volatility_12m_cv": 0.05,
                    "rain_mm": 100.0,
                    "rain_anomaly_pct": -10.0, "rain_anomaly_pct_lag1": 5.0,
                    "rain_anomaly_pct_lag2": 0.0, "rain_anomaly_pct_lag3": 20.0,
                })
    return pd.DataFrame(rows)


def fake_climate() -> pd.DataFrame:
    return pd.DataFrame([
        {"product": "maize", "product_name_fr": "Maïs", "origin_type": "local",
         "est_lag0": 0.01, "est_lag1": 0.02, "est_lag2": 0.03, "est_lag3": 0.0, "est_n": 5000,
         "obs_lag0": -0.05, "obs_lag1": -0.21, "obs_lag2": -0.1, "obs_lag3": 0.0, "obs_n": 800},
        {"product": "rice", "product_name_fr": "Riz", "origin_type": "souvent_importe",
         "est_lag0": 0.0, "est_lag1": 0.0, "est_lag2": 0.0, "est_lag3": 0.0, "est_n": 5000,
         "obs_lag0": 0.5, "obs_lag1": 0.6, "obs_lag2": 0.4, "obs_lag3": 0.3, "obs_n": 50},
    ])


def test_aggregate_weights_by_number_of_prices():
    df = fake_prices()
    one_month = df[(df["product"] == "maize") & (df["price_month"] == "2023-01-01")]
    agg = data.aggregate(one_month, ["price_month"]).iloc[0]
    # Nord-Kivu (50 prix, 1000) pèse bien plus que Kinshasa (2, 1100) et Tshuapa (1, 1200).
    assert agg["price_close"] == pytest.approx((50 * 1000 + 2 * 1100 + 1 * 1200) / 53)
    assert agg["markets"] == 53 and agg["n_prices"] == 53


def test_select_and_kpis():
    sel = data.select(fake_prices(), "maize", ["Nord-Kivu"], (2024, 2025))
    assert sel["province"].unique().tolist() == ["Nord-Kivu"]
    assert sel["price_month"].dt.year.between(2024, 2025).all()
    k = data.kpis(sel)
    assert k["last_month"] == pd.Timestamp("2025-12-01")
    assert k["markets"] == 50
    assert k["change_12m_pct"] == pytest.approx(100 * (1350 / 1230 - 1))
    assert k["observed_share"] == pytest.approx(10 / 50)


def test_by_province_sorted_by_inflation():
    sel = data.select(fake_prices(), "maize", None, (2023, 2025))
    prov = data.by_province(sel)
    assert prov["province"].tolist() == ["Tshuapa", "Kinshasa", "Nord-Kivu"]


def test_insights_ignore_small_samples():
    sel = data.select(fake_prices(), "maize", None, (2023, 2025))
    lines = data.insights(sel, fake_climate(), min_n=200)
    text = " ".join(lines)
    assert "Tshuapa" in text and "Nord-Kivu" in text
    assert "Maïs" in text and "-0,21" in text  # le riz (50 variations) est écarté
    assert "**faible**" in text and "Riz" not in text


def test_insight_says_when_link_is_negligible():
    climate = fake_climate()
    climate.loc[0, ["obs_lag0", "obs_lag1", "obs_lag2", "obs_lag3"]] = [0.01, 0.05, -0.03, 0.0]
    text = " ".join(data.insights(data.select(fake_prices(), "maize", None, (2023, 2025)), climate))
    assert "**quasi nul**" in text and "n'expliquent donc pas" in text


def test_strength_label():
    assert [data.strength_label(r) for r in (0.05, -0.2, 0.4, -0.7)] == ["quasi nul", "faible", "modéré", "fort"]


def test_climate_long_shape():
    long = data.climate_long(fake_climate(), observed=True)
    assert len(long) == 2 * len(data.LAGS)
    assert set(long["lag"]) == set(data.LAGS)


def test_app_renders_with_fake_data(monkeypatch):
    testing = pytest.importorskip("streamlit.testing.v1")
    monkeypatch.setattr(data, "bigquery_client", lambda: None)
    monkeypatch.setattr(data, "load_prices", lambda client: fake_prices())
    monkeypatch.setattr(data, "load_climate", lambda client: fake_climate())
    monkeypatch.chdir(DASHBOARD)
    at = testing.AppTest.from_file(str(DASHBOARD / "app.py"), default_timeout=60).run()
    assert not at.exception, at.exception
    assert len(at.metric) == 5
    assert any("Constats" in s.value for s in at.subheader)
    # Changer de produit relance l'affichage sans erreur.
    at.sidebar.selectbox[0].select("rice").run()
    assert not at.exception, at.exception
