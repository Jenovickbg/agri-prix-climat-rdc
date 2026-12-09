"""Rapport de qualité des données Bronze (prix et météo).

Écrit docs/qualite_donnees.md à partir des fichiers Parquet présents.
Tous les chiffres du rapport sont calculés : rien n'est saisi à la main.

Usage :
    python -m orchestration.ingestion.profile_data
"""

from __future__ import annotations

import sys

import pandas as pd

from .common import PROJECT_ROOT, get_logger, load_config, project_path, utc_now

log = get_logger("profile_data")

# Bornes de plausibilité pour la RDC (au-delà : valeur suspecte à examiner).
PLAUSIBLE = {"prectotcorr": (0, 500), "t2m": (0, 45), "t2m_max": (0, 50), "t2m_min": (-5, 40)}


def table(df: pd.DataFrame) -> str:
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(_fmt(v) for v in row) + " |")
    return "\n".join(lines)


def _fmt(v) -> str:
    if isinstance(v, float):
        return f"{v:,.1f}".replace(",", " ")
    if isinstance(v, int):
        return f"{v:,}".replace(",", " ")
    return str(v)


def n(x) -> str:
    return f"{int(x):,}".replace(",", " ")


def profile_prices(path, products: list[str]) -> tuple[list[str], pd.DataFrame]:
    df = pd.read_parquet(path)
    real = df[df["mkt_name"] != "Market Average"]
    months = real["price_date"].nunique()
    long_rows = len(real) * len(products)
    observed = int(real[products].notna().sum().sum())

    obs_any = real[real[products].notna().any(axis=1)]
    out = [
        "## 1. Prix alimentaires (Banque mondiale, RTFP)",
        "",
        f"- Fichier : `{df['_source_file'].iloc[0]}`, version `{df['_source_version'].iloc[0]}`",
        f"- Lignes brutes : **{n(len(df))}** ; colonnes : {df.shape[1]}",
        f"- Lignes « Market Average » (moyennes, à exclure dans dbt) : {n((df['mkt_name'] == 'Market Average').sum())}",
        f"- Lignes de marchés réels : **{n(len(real))}**",
        f"- Marchés : **{real['geo_id'].nunique()}** ; provinces : **{real['adm1_name'].nunique()}**",
        f"- Période : {real['price_date'].min()} → {real['price_date'].max()} ({months} mois)",
        f"- Dernier prix observé : {obs_any['price_date'].max()} (les mois suivants sont uniquement estimés)",
        f"- Doublons (geo_id, price_date) : {n(real.duplicated(['geo_id', 'price_date']).sum())}",
        f"- Coordonnées manquantes (marchés réels) : {n(real['lat'].isna().sum())}",
        f"- Devise : {', '.join(sorted(real['currency'].unique()))}",
        "",
        "### Volume en format long (marché × mois × produit)",
        "",
        f"- Lignes : **{n(long_rows)}**",
        f"- Prix observés : **{n(observed)}** ({observed / long_rows:.1%})",
        f"- Prix seulement estimés : {n(long_rows - observed)} ({1 - observed / long_rows:.1%})",
        "",
        "### Prix observés par produit",
        "",
    ]
    rows = []
    for p in products:
        s = real[p]
        c = real[f"c_{p}"]
        rows.append({
            "Produit": p,
            "Observés": int(s.notna().sum()),
            "% observé": 100 * s.notna().mean(),
            "Marchés avec observation": int(real.loc[s.notna(), "geo_id"].nunique()),
            "Estimations manquantes": int(c.isna().sum()),
            "Prix ≤ 0": int((s <= 0).sum() + (c <= 0).sum()),
        })
    out += [table(pd.DataFrame(rows)), "", "### Marchés par province", ""]
    prov = (real.drop_duplicates("geo_id")["adm1_name"].value_counts()
            .rename_axis("Province").reset_index(name="Marchés"))
    prov["Marchés"] = prov["Marchés"].astype(int)
    out += [table(prov), "", "### Prix observés par année", ""]
    per_year = (real.groupby("year")[products].count().sum(axis=1)
                .rename_axis("Année").reset_index(name="Prix observés"))
    per_year["Année"] = per_year["Année"].astype(str)
    per_year["Prix observés"] = per_year["Prix observés"].astype(int)
    out += [table(per_year), ""]
    markets = real.drop_duplicates("geo_id")[["geo_id", "mkt_name", "adm1_name"]]
    return out, markets


def profile_weather(folder, parameters: list[str], markets: pd.DataFrame) -> list[str]:
    out = ["## 2. Météo quotidienne (NASA POWER)", ""]
    files = sorted(folder.glob("geo_id=*.parquet")) if folder.exists() else []
    if not files:
        return out + [
            "Aucun fichier pour l'instant : lancer "
            "`python -m orchestration.ingestion.nasa_power`.", ""]

    df = pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)
    got = set(df["geo_id"].unique())
    missing = markets[~markets["geo_id"].isin(got)]
    cells = df[["request_lat", "request_lon"]].drop_duplicates()
    days = df.groupby("geo_id")["obs_date"].nunique()
    expected_days = (pd.Timestamp(df["obs_date"].max()) - pd.Timestamp(df["obs_date"].min())).days + 1

    out += [
        f"- Marchés téléchargés : **{len(got)} / {len(markets)}**",
        f"- Lignes marché × jour : **{n(len(df))}**",
        f"- Période : {df['obs_date'].min()} → {df['obs_date'].max()} ({n(expected_days)} jours attendus par marché)",
        f"- Marchés avec des jours manquants : {int((days < expected_days).sum())}",
        f"- Doublons (geo_id, obs_date) : {n(df.duplicated(['geo_id', 'obs_date']).sum())}",
        f"- Coordonnées distinctes interrogées : {len(cells)}",
        "",
        "### Valeurs par variable",
        "",
    ]
    rows = []
    for p in [x.lower() for x in parameters]:
        lo, hi = PLAUSIBLE.get(p, (float("-inf"), float("inf")))
        s = df[p]
        rows.append({
            "Variable": p, "Manquantes (-999)": int(s.isna().sum()),
            "Min": float(s.min()), "Moyenne": float(s.mean()), "Max": float(s.max()),
            f"Hors bornes": int(((s < lo) | (s > hi)).sum()),
        })
    out += [table(pd.DataFrame(rows)), ""]
    if not missing.empty:
        out += ["### Marchés manquants (relancer le script pour les reprendre)", "",
                table(missing.rename(columns={"geo_id": "geo_id", "mkt_name": "Marché",
                                              "adm1_name": "Province"})), ""]
    return out


def run(config_path: str | None = None) -> None:
    cfg = load_config(config_path)
    bronze = project_path(cfg["paths"]["bronze"])
    fp = cfg["food_prices"]
    np_cfg = cfg["nasa_power"]

    price_file = bronze / "food_prices" / f"version={fp['version']}" / "food_prices.parquet"
    prices, markets = profile_prices(price_file, fp["products"])
    weather_dir = bronze / "nasa_power" / f"period={np_cfg['start']}_{np_cfg['end']}"
    weather = profile_weather(weather_dir, np_cfg["parameters"], markets)

    text = "\n".join(
        ["# Qualité des données (couche Bronze)", "",
         f"_Rapport généré automatiquement le {utc_now()} par "
         "`orchestration/ingestion/profile_data.py`._", ""] + prices + weather)
    out = PROJECT_ROOT / "docs" / "qualite_donnees.md"
    out.write_text(text, encoding="utf-8")
    log.info("Rapport écrit : %s", out)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else None)
