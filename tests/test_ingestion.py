"""Tests des scripts d'ingestion, sans accès réseau.

La réponse NASA POWER utilisée vient d'un vrai téléchargement (marché d'Aba,
Haut-Uele, année 2007 seulement pour garder le dépôt léger).
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import requests

from orchestration.ingestion import food_prices, nasa_power

FIXTURES = Path(__file__).parent / "fixtures"
PARAMS = ["PRECTOTCORR", "T2M", "T2M_MAX", "T2M_MIN"]
POWER_TEXT = (FIXTURES / "power_aba_2007.csv").read_text()


# --- NASA POWER : lecture de la réponse -------------------------------------

def test_parse_real_response():
    df = nasa_power.parse_power_csv(POWER_TEXT, PARAMS, -999)
    assert list(df.columns) == ["obs_date", "prectotcorr", "t2m", "t2m_max", "t2m_min"]
    assert str(df["obs_date"].iloc[0]) == "2007-01-01"
    assert df["obs_date"].is_unique
    # Le jour 1 d'Aba en 2007 vaut 24,43 °C dans le fichier téléchargé.
    assert df["t2m"].iloc[0] == pytest.approx(24.43)


def test_missing_value_becomes_null():
    text = POWER_TEXT.replace("2007,1,0.0,24.43", "2007,1,-999,24.43", 1)
    df = nasa_power.parse_power_csv(text, PARAMS, -999)
    assert np.isnan(df["prectotcorr"].iloc[0])


def test_month_day_format_is_supported():
    text = "-BEGIN HEADER-\n-END HEADER-\nYEAR,MO,DY,T2M\n2024,2,29,25.0\n2024,3,1,26.0\n"
    df = nasa_power.parse_power_csv(text, ["T2M"], -999)
    assert [str(d) for d in df["obs_date"]] == ["2024-02-29", "2024-03-01"]


def test_missing_parameter_is_rejected():
    with pytest.raises(ValueError, match="absents"):
        nasa_power.parse_power_csv(POWER_TEXT, PARAMS + ["RH2M"], -999)


# --- NASA POWER : reprises en cas d'erreur ------------------------------------

class FakeResponse:
    def __init__(self, status, text=""):
        self.status_code, self.text = status, text

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}", response=self)


class FakeSession:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), 0

    def get(self, *args, **kwargs):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


CFG = {"parameters": PARAMS, "community": "AG", "start": "20070101", "end": "20071231",
       "base_url": "https://example.invalid", "timeout_seconds": 1, "max_retries": 3}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(nasa_power.time, "sleep", lambda s: None)


def test_retries_rate_limit_then_succeeds():
    s = FakeSession([FakeResponse(429), requests.ConnectionError("coupure"),
                     FakeResponse(200, POWER_TEXT)])
    assert nasa_power.fetch_market(s, CFG, 3.87, 30.23) == POWER_TEXT
    assert s.calls == 3


def test_client_error_is_not_retried():
    s = FakeSession([FakeResponse(422)])
    with pytest.raises(requests.HTTPError):
        nasa_power.fetch_market(s, CFG, 3.87, 30.23)
    assert s.calls == 1


def test_gives_up_after_max_retries():
    s = FakeSession([FakeResponse(503)] * 3)
    with pytest.raises(RuntimeError, match="3 essais"):
        nasa_power.fetch_market(s, CFG, 3.87, 30.23)


# --- Prix : validation ---------------------------------------------------------

def _tiny_prices():
    products = ["maize"]
    row = {c: 1.0 for c in food_prices.expected_columns(products)}
    row.update(currency="CDF", geo_id="g1", price_date="2020-01-01")
    return pd.DataFrame([row, {**row, "price_date": "2020-02-01"}]), products


def test_validation_accepts_clean_file():
    df, products = _tiny_prices()
    cfg = {"products": products, "expected_min_rows": 2, "expected_currency": "CDF"}
    assert food_prices.validate(df, cfg) == []


def test_validation_detects_duplicates_currency_and_columns():
    df, products = _tiny_prices()
    df.loc[1, "price_date"] = "2020-01-01"
    df.loc[0, "currency"] = "USD"
    df = df.drop(columns=["c_maize"])
    cfg = {"products": products, "expected_min_rows": 2, "expected_currency": "CDF"}
    errors = " | ".join(food_prices.validate(df, cfg))
    assert "doublons" in errors and "Devise" in errors and "c_maize" in errors


# --- Bout en bout : relance idempotente ------------------------------------------

def test_run_is_idempotent(tmp_path, monkeypatch):
    bronze = tmp_path / "bronze"
    src = bronze / "food_prices" / "version=v1"
    src.mkdir(parents=True)
    pd.DataFrame({
        "geo_id": ["a", "a", "b", "avg"], "mkt_name": ["A", "A", "B", "Market Average"],
        "adm1_name": ["P", "P", "Q", "Market Average"],
        "lat": [1.0, 1.0, 2.0, None], "lon": [3.0, 3.0, 4.0, None],
    }).to_parquet(src / "food_prices.parquet")

    cfg = {"food_prices": {"version": "v1"}, "paths": {"bronze": str(bronze)},
           "nasa_power": {**CFG, "missing_value": -999, "pause_seconds": 0}}
    monkeypatch.setattr(nasa_power, "load_config", lambda path=None: cfg)

    first = FakeSession([FakeResponse(200, POWER_TEXT)] * 2)
    monkeypatch.setattr(nasa_power.requests, "Session", lambda: first)
    assert nasa_power.run() == 0
    assert first.calls == 2  # « Market Average » est exclu

    out = bronze / "nasa_power" / "period=20070101_20071231"
    files = sorted(p.name for p in out.glob("*.parquet"))
    assert files == ["geo_id=a.parquet", "geo_id=b.parquet"]
    assert pd.read_parquet(out / "geo_id=a.parquet")["geo_id"].eq("a").all()

    second = FakeSession([])
    monkeypatch.setattr(nasa_power.requests, "Session", lambda: second)
    assert nasa_power.run() == 0
    assert second.calls == 0  # rien n'est retéléchargé


# --- Prix : téléchargement --------------------------------------------------------

class FakeHttp:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


def test_download_rejects_html_page(tmp_path, monkeypatch):
    monkeypatch.setattr(food_prices.requests, "get", lambda *a, **k: FakeHttp(b"<!DOCTYPE html><html>login</html>"))
    cfg = {"local_path": str(tmp_path / "absent.csv"), "source_url": "https://example.invalid/f"}
    with pytest.raises(ValueError, match="page web"):
        food_prices.fetch_source(cfg)


def test_download_extracts_csv_from_zip(tmp_path, monkeypatch):
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("COD_RTFP_mkt_test.csv", "a,b\n1,2\n")
    monkeypatch.setattr(food_prices.requests, "get", lambda *a, **k: FakeHttp(buf.getvalue()))
    cfg = {"local_path": str(tmp_path / "absent.csv"), "source_url": "https://example.invalid/f"}
    raw, name = food_prices.fetch_source(cfg)
    assert name == "COD_RTFP_mkt_test.csv" and raw == b"a,b\n1,2\n"


def test_download_checks_sha256(tmp_path, monkeypatch):
    import hashlib

    monkeypatch.setattr(food_prices.requests, "get", lambda *a, **k: FakeHttp(b"a,b\n1,2\n"))
    cfg = {"local_path": str(tmp_path / "absent.csv"), "source_url": "https://example.invalid/f.csv",
           "expected_sha256": hashlib.sha256(b"a,b\n1,2\n").hexdigest()}
    assert food_prices.fetch_source(cfg)[0] == b"a,b\n1,2\n"
    cfg["expected_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="SHA-256"):
        food_prices.fetch_source(cfg)
