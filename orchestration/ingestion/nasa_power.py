"""Ingestion Bronze de la météo quotidienne NASA POWER pour chaque marché.

La liste des marchés (geo_id, latitude, longitude) est lue dans le Parquet
Bronze des prix : il faut donc lancer food_prices avant ce script.

Pour chaque marché, une requête à l'API renvoie la série quotidienne
complète (environ 7 300 jours) des variables configurées. Le résultat est
écrit dans un Parquet par marché.

Résilience et idempotence :
- un marché dont le fichier existe déjà est sauté, donc une relance après
  un échec ne retélécharge que les marchés manquants ;
- chaque requête est retentée avec un délai croissant en cas d'erreur
  réseau, de limite de débit (429) ou d'erreur serveur (5xx) ;
- une pause est faite entre deux requêtes pour ménager l'API ;
- le script se termine en erreur si au moins un marché a échoué, pour que
  l'orchestrateur marque la tâche comme échouée et la relance.

Usage :
    python -m orchestration.ingestion.nasa_power            # tous les marchés
    python -m orchestration.ingestion.nasa_power --limit 3  # essai sur 3 marchés
"""

from __future__ import annotations

import argparse
import io
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from .common import get_logger, load_config, project_path, utc_now, write_parquet_atomic

log = get_logger("nasa_power")

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


def load_markets(bronze_dir: Path, version: str) -> pd.DataFrame:
    """Liste unique des marchés réels (sans la ligne « Market Average »)."""
    path = bronze_dir / "food_prices" / f"version={version}" / "food_prices.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} introuvable : lancer d'abord food_prices")
    df = pd.read_parquet(path, columns=["geo_id", "mkt_name", "adm1_name", "lat", "lon"])
    df = df[(df["mkt_name"] != "Market Average") & df["lat"].notna() & df["lon"].notna()]
    markets = df.drop_duplicates("geo_id").sort_values("geo_id").reset_index(drop=True)
    conflicts = df.groupby("geo_id")[["lat", "lon"]].nunique().max().max()
    if conflicts > 1:
        raise ValueError("Un même geo_id a plusieurs coordonnées dans le fichier de prix")
    return markets


def parse_power_csv(text: str, parameters: list[str], missing_value: float) -> pd.DataFrame:
    """Transforme la réponse CSV de NASA POWER en tableau typé.

    La réponse commence par un en-tête libre entre -BEGIN HEADER- et
    -END HEADER-, suivi d'un CSV dont la date est donnée soit par YEAR et DOY
    (jour de l'année), soit par YEAR, MO et DY.
    """
    lines = text.splitlines()
    try:
        end = next(i for i, line in enumerate(lines) if line.strip() == "-END HEADER-")
    except StopIteration as exc:
        raise ValueError("Réponse NASA POWER sans ligne -END HEADER-") from exc

    df = pd.read_csv(io.StringIO("\n".join(lines[end + 1:])))
    missing = [p for p in parameters if p not in df.columns]
    if missing:
        raise ValueError(f"Paramètres absents de la réponse : {missing}")

    if {"MO", "DY"} <= set(df.columns):
        date = pd.to_datetime(dict(year=df["YEAR"], month=df["MO"], day=df["DY"]))
    elif "DOY" in df.columns:
        date = pd.to_datetime(df["YEAR"].astype(str), format="%Y") + pd.to_timedelta(
            df["DOY"] - 1, unit="D"
        )
    else:
        raise ValueError("Ni DOY ni MO/DY dans la réponse : impossible de dater les lignes")

    out = pd.DataFrame({"obs_date": date.dt.date})
    for p in parameters:
        values = pd.to_numeric(df[p], errors="raise").astype("float64")
        out[p.lower()] = values.where(~np.isclose(values, missing_value), np.nan)

    if out["obs_date"].duplicated().any():
        raise ValueError("Dates en double dans la réponse NASA POWER")
    return out


def fetch_market(session: requests.Session, cfg: dict, lat: float, lon: float) -> str:
    params = {
        "parameters": ",".join(cfg["parameters"]),
        "community": cfg["community"],
        "latitude": lat,
        "longitude": lon,
        "start": cfg["start"],
        "end": cfg["end"],
        "format": "CSV",
    }
    last_error: Exception | None = None
    for attempt in range(1, cfg["max_retries"] + 1):
        try:
            resp = session.get(cfg["base_url"], params=params, timeout=cfg["timeout_seconds"])
            if resp.status_code in RETRYABLE_STATUS:
                raise requests.HTTPError(f"HTTP {resp.status_code}", response=resp)
            resp.raise_for_status()  # autre 4xx : erreur de requête, inutile de retenter
            return resp.text
        except (requests.ConnectionError, requests.Timeout) as exc:
            last_error = exc
        except requests.HTTPError as exc:
            if exc.response is None or exc.response.status_code not in RETRYABLE_STATUS:
                raise
            last_error = exc
        wait = min(5 * 2 ** (attempt - 1), 120)
        log.warning("Essai %d/%d échoué (%s), nouvel essai dans %ds",
                    attempt, cfg["max_retries"], last_error, wait)
        time.sleep(wait)
    raise RuntimeError(f"Échec après {cfg['max_retries']} essais : {last_error}")


def run(config_path: str | None = None, limit: int | None = None) -> int:
    cfg_all = load_config(config_path)
    cfg = cfg_all["nasa_power"]
    bronze = project_path(cfg_all["paths"]["bronze"])
    markets = load_markets(bronze, cfg_all["food_prices"]["version"])
    if limit:
        markets = markets.head(limit)

    out_dir = bronze / "nasa_power" / f"period={cfg['start']}_{cfg['end']}"
    log.info("%d marchés à traiter -> %s", len(markets), out_dir)

    done, skipped, failed = 0, 0, []
    with requests.Session() as session:
        for i, m in enumerate(markets.itertuples(index=False), start=1):
            out = out_dir / f"geo_id={m.geo_id}.parquet"
            if out.exists():
                skipped += 1
                continue
            try:
                text = fetch_market(session, cfg, m.lat, m.lon)
                df = parse_power_csv(text, cfg["parameters"], cfg["missing_value"])
                df.insert(0, "geo_id", m.geo_id)
                df.insert(1, "request_lat", float(m.lat))
                df.insert(2, "request_lon", float(m.lon))
                df = df.assign(
                    _source="NASA POWER daily point, community " + cfg["community"],
                    _ingested_at=utc_now(),
                )
                write_parquet_atomic(df, out)
                done += 1
                log.info("[%d/%d] %s (%s) : %d jours", i, len(markets), m.mkt_name,
                         m.adm1_name, len(df))
            except Exception as exc:  # on continue avec les autres marchés
                failed.append(m.geo_id)
                log.error("[%d/%d] %s (%s) : ÉCHEC %s", i, len(markets), m.mkt_name,
                          m.adm1_name, exc)
            time.sleep(cfg["pause_seconds"])

    log.info("Terminé : %d téléchargés, %d déjà présents, %d échecs", done, skipped, len(failed))
    if failed:
        log.error("Marchés en échec (relancer le script pour les reprendre) : %s", failed)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", help="Chemin vers sources.yaml")
    parser.add_argument("--limit", type=int, help="Ne traiter que les N premiers marchés (essai)")
    args = parser.parse_args()
    return run(args.config, args.limit)


if __name__ == "__main__":
    sys.exit(main())
