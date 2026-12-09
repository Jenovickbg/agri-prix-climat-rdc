"""Ingestion Bronze des prix alimentaires (Banque mondiale, RTFP, RDC).

Le fichier source est conservé tel quel (format large, 130 colonnes) :
seules la conversion en Parquet, le typage et trois colonnes de traçabilité
sont ajoutés. Le nettoyage (retrait des lignes « Market Average ») et la mise
en format long (marché x mois x produit) se font dans dbt (couche Silver).

Idempotence : la sortie dépend uniquement de la version configurée ; une
nouvelle exécution réécrit le même fichier avec le même contenu.

Usage :
    python -m orchestration.ingestion.food_prices
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
import zipfile
from pathlib import Path

import pandas as pd
import requests

from .common import get_logger, load_config, project_path, utc_now, write_parquet_atomic

log = get_logger("food_prices")

ID_COLUMNS = [
    "ISO3", "country", "adm1_name", "adm2_name", "mkt_name", "lat", "lon",
    "geo_id", "price_date", "year", "month", "currency", "components",
    "start_dense_data", "last_survey_point", "data_coverage",
    "data_coverage_recent", "index_confidence_score", "spatially_interpolated",
]
# Pour chaque produit : prix observé, puis estimations ouverture / haut / bas /
# clôture, inflation sur un an et score de confiance.
PRODUCT_PREFIXES = ["", "o_", "h_", "l_", "c_", "inflation_", "trust_"]
STRING_COLUMNS = [
    "ISO3", "country", "adm1_name", "adm2_name", "mkt_name", "geo_id",
    "currency", "components", "start_dense_data", "last_survey_point",
]


def expected_columns(products: list[str]) -> list[str]:
    cols = list(ID_COLUMNS)
    for p in products:
        cols += [f"{prefix}{p}" for prefix in PRODUCT_PREFIXES]
    # Indice agrégé de tous les produits (pas de prix observé pour lui).
    cols += [f"{prefix}food_price_index" for prefix in PRODUCT_PREFIXES if prefix]
    return cols


def fetch_source(cfg: dict) -> tuple[bytes, str]:
    """Renvoie le contenu CSV et le nom du fichier source, après contrôle d'empreinte."""
    raw, name = _read_source(cfg)
    expected = cfg.get("expected_sha256")
    if expected:
        actual = hashlib.sha256(raw).hexdigest()
        if actual != expected:
            raise ValueError(f"Empreinte SHA-256 inattendue pour {name} : {actual} (attendue {expected})")
        log.info("Empreinte SHA-256 vérifiée pour %s", name)
    return raw, name


def _read_source(cfg: dict) -> tuple[bytes, str]:
    local = project_path(cfg["local_path"])
    if local.exists():
        log.info("Source locale : %s", local)
        return local.read_bytes(), local.name

    url = cfg.get("source_url")
    if not url:
        raise FileNotFoundError(
            f"{local} introuvable et food_prices.source_url vide dans config/sources.yaml"
        )
    log.info("Téléchargement : %s", url)
    resp = requests.get(url, timeout=300)
    resp.raise_for_status()
    content = resp.content
    if content.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        raise ValueError(
            "Le lien a renvoyé une page web au lieu du fichier (connexion ou "
            "conditions d'utilisation à accepter ?) : télécharger le fichier à la "
            f"main et le placer dans {local}"
        )
    if content[:2] == b"PK":  # archive ZIP
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            csvs = [n for n in zf.namelist() if n.lower().endswith(".csv")]
            if len(csvs) != 1:
                raise ValueError(f"Le ZIP doit contenir un seul CSV, trouvé : {csvs}")
            return zf.read(csvs[0]), Path(csvs[0]).name
    return content, Path(url).name or "source.csv"


def parse(raw: bytes, products: list[str]) -> pd.DataFrame:
    """Lit le CSV et applique un typage explicite et stable."""
    df = pd.read_csv(io.BytesIO(raw), low_memory=False)
    numeric = [c for c in expected_columns(products) if c not in STRING_COLUMNS + ["price_date"]]
    for c in STRING_COLUMNS:
        if c in df:
            df[c] = df[c].astype("string")
    for c in numeric:
        if c in df:
            df[c] = pd.to_numeric(df[c], errors="raise").astype("float64")
    for c in ["year", "month", "spatially_interpolated"]:
        if c in df:
            df[c] = df[c].astype("Int64")
    df["price_date"] = pd.to_datetime(df["price_date"], format="%Y-%m-%d").dt.date
    return df.copy()  # regroupe les colonnes en mémoire après les conversions


def validate(df: pd.DataFrame, cfg: dict) -> list[str]:
    """Contrôles bloquants. Renvoie la liste des erreurs (vide si tout va bien)."""
    errors = []
    missing = sorted(set(expected_columns(cfg["products"])) - set(df.columns))
    if missing:
        errors.append(f"Colonnes manquantes : {missing}")
    if len(df) < cfg["expected_min_rows"]:
        errors.append(f"Seulement {len(df)} lignes (minimum {cfg['expected_min_rows']})")
    if "currency" in df:
        cur = set(df["currency"].dropna().unique())
        if cur != {cfg["expected_currency"]}:
            errors.append(f"Devise inattendue : {cur}")
    if {"geo_id", "price_date"} <= set(df.columns):
        dups = int(df.duplicated(["geo_id", "price_date"]).sum())
        if dups:
            errors.append(f"{dups} doublons (geo_id, price_date)")
    return errors


def run(config_path: str | None = None) -> Path:
    cfg_all = load_config(config_path)
    cfg = cfg_all["food_prices"]
    raw, source_file = fetch_source(cfg)
    df = parse(raw, cfg["products"])

    errors = validate(df, cfg)
    if errors:
        for e in errors:
            log.error(e)
        raise ValueError("Validation du fichier de prix échouée")

    df = df.assign(
        _source_version=cfg["version"],
        _source_file=source_file,
        _ingested_at=utc_now(),
    )

    out = (
        project_path(cfg_all["paths"]["bronze"])
        / "food_prices"
        / f"version={cfg['version']}"
        / "food_prices.parquet"
    )
    write_parquet_atomic(df, out)
    log.info(
        "OK : %d lignes, %d colonnes, %d marchés, %s -> %s => %s",
        len(df), df.shape[1], df["geo_id"].nunique(),
        df["price_date"].min(), df["price_date"].max(), out,
    )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", help="Chemin vers sources.yaml")
    args = parser.parse_args()
    run(args.config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
