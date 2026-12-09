"""Fonctions partagées par les scripts d'ingestion."""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "sources.yaml"


def load_config(path: Path | str | None = None) -> dict:
    """Charge config/sources.yaml (ou le chemin donné)."""
    with open(path or DEFAULT_CONFIG, encoding="utf-8") as f:
        return yaml.safe_load(f)


def project_path(relative: str) -> Path:
    """Résout un chemin de la configuration par rapport à la racine du projet."""
    p = Path(relative)
    return p if p.is_absolute() else PROJECT_ROOT / p


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_parquet_atomic(df: pd.DataFrame, path: Path) -> None:
    """Écrit un Parquet via un fichier temporaire puis le renomme.

    Si le processus s'arrête en cours d'écriture, aucun fichier partiel ne
    reste à la place du fichier final : la prochaine exécution le refera.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    df.to_parquet(tmp, index=False, engine="pyarrow", compression="snappy")
    os.replace(tmp, path)


def get_logger(name: str) -> logging.Logger:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )
    return logging.getLogger(name)
