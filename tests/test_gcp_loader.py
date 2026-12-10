"""Tests de l'envoi vers GCS et des contrôles BigQuery, sans accès au cloud."""

from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from orchestration.ingestion import gcp_loader


def test_object_name_mirrors_bronze_tree(tmp_path):
    bronze = tmp_path / "bronze"
    f = bronze / "nasa_power" / "period=1_2" / "geo_id=a.parquet"
    f.parent.mkdir(parents=True)
    f.write_bytes(b"x")
    assert gcp_loader.gcs_object_name(f, bronze) == "bronze/nasa_power/period=1_2/geo_id=a.parquet"


class FakeBlob:
    def __init__(self, store, name):
        self.store, self.name = store, name

    @property
    def md5_hash(self):
        return self.store[self.name]

    def upload_from_filename(self, path):
        self.store[self.name] = gcp_loader._md5_base64(Path(path))
        self.store["_uploads"] = self.store.get("_uploads", 0) + 1


class FakeBucket:
    def __init__(self, store):
        self.store = store

    def get_blob(self, name):
        return FakeBlob(self.store, name) if name in self.store else None

    def blob(self, name):
        return FakeBlob(self.store, name)


class FakeStorageClient:
    def __init__(self):
        self.store = {}

    def bucket(self, name):
        return FakeBucket(self.store)


def test_upload_is_idempotent(tmp_path):
    bronze = tmp_path / "bronze"
    files = []
    for name in ("a", "b"):
        f = bronze / "x" / f"{name}.parquet"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(name.encode())
        files.append(f)
    client = FakeStorageClient()

    assert gcp_loader.upload_files(client, "bk", files, bronze) == {"sent": 2, "unchanged": 0, "total": 2}
    # Deuxième passage : rien n'est renvoyé.
    assert gcp_loader.upload_files(client, "bk", files, bronze) == {"sent": 0, "unchanged": 2, "total": 2}
    # Un fichier modifié est renvoyé, et lui seul.
    files[0].write_bytes(b"changed")
    assert gcp_loader.upload_files(client, "bk", files, bronze)["sent"] == 1
    assert client.store["_uploads"] == 3


def test_upload_refuses_empty_list(tmp_path):
    with pytest.raises(ValueError, match="Aucun fichier"):
        gcp_loader.upload_files(FakeStorageClient(), "bk", [], tmp_path)


def test_local_row_count(tmp_path):
    for i, n in enumerate((3, 5)):
        pd.DataFrame({"v": range(n)}).to_parquet(tmp_path / f"{i}.parquet")
    assert gcp_loader.local_row_count(sorted(tmp_path.glob("*.parquet"))) == 8


class FakeBQ:
    def __init__(self, n):
        self.n = n

    def query(self, sql):
        return SimpleNamespace(result=lambda: iter([SimpleNamespace(n=self.n)]))


def test_check_row_count():
    gcp_loader.check_row_count(FakeBQ(10), "p.raw.t", 10)
    with pytest.raises(ValueError, match="9 lignes dans BigQuery, 10 attendues"):
        gcp_loader.check_row_count(FakeBQ(9), "p.raw.t", 10)


# --- Preuve d'optimisation BigQuery -------------------------------------------------

from orchestration.ingestion import bq_optimisation


class FakeJob:
    def __init__(self, n):
        self.total_bytes_processed = n

    def result(self):
        return []


class FakeBenchClient:
    """Simule BigQuery : la copie brute lit 1000, le clustering seul 300, la table du projet 100."""

    def __init__(self):
        self.sql, self.deleted = [], []

    def query(self, sql, job_config=None):
        self.sql.append(sql)
        if "_plain" in sql and not sql.startswith("CREATE"):
            return FakeJob(1000)
        if "_cluster" in sql and not sql.startswith("CREATE"):
            return FakeJob(300)
        return FakeJob(100)

    def delete_table(self, table, not_found_ok=False):
        self.deleted.append(table)


def test_benchmark_compares_and_cleans_up():
    client = FakeBenchClient()
    q = bq_optimisation.MART_QUERIES
    results = bq_optimisation.run_benchmark(
        client, "p.a.mart", "p.a._plain", "p.a._cluster", ["product", "province", "geo_id"], q)
    assert client.sql[0].startswith("CREATE OR REPLACE TABLE `p.a._plain` AS")
    assert "CLUSTER BY product, province, geo_id" in client.sql[1] and "PARTITION" not in client.sql[1]
    assert [round(r["gain_cluster"]) for r in results] == [70, 70, 70]
    assert [r["gain"] for r in results] == [90.0, 90.0, 90.0]
    assert client.deleted == ["p.a._plain", "p.a._cluster"]  # copies toujours supprimées


def _measure(spec, part_bytes_total, partitions):
    results = [{**q, "sans": 1000, "cluster": 300, "avec": 100, "gain_cluster": 70.0, "gain": 90.0}
               for q in spec["queries"]]
    return {"spec": spec, "table_id": f"p.ds.{spec['table']}",
            "info": {"rows": 1571184, "bytes": part_bytes_total, "partitions": partitions},
            "results": results}


def test_report_covers_every_table(tmp_path):
    measures = [_measure(s, 219_250_000, 20) for s in bq_optimisation.TABLE_SPECS]
    out = tmp_path / "rapport.md"
    bq_optimisation.write_report(measures, out)
    text = out.read_text(encoding="utf-8")
    for spec in bq_optimisation.TABLE_SPECS:
        assert f"### `ds.{spec['table']}`" in text
    assert "1 571 184 lignes" in text and "**90,0 %**" in text and "(70,0 %)" in text
    assert "sous le seuil de 64 Mo" in text  # 219 Mo / 20 partitions = environ 11 Mo


def test_report_detects_large_partitions(tmp_path):
    out = tmp_path / "r.md"
    bq_optimisation.write_report([_measure(bq_optimisation.TABLE_SPECS[0], 2_000_000_000, 10)], out)
    assert "au-dessus du seuil de 64 Mo" in out.read_text(encoding="utf-8")


def test_benchmark_deletes_copies_even_on_error():
    class Failing(FakeBenchClient):
        def query(self, sql, job_config=None):
            if sql.startswith("SELECT"):
                raise RuntimeError("boom")
            return super().query(sql)

    client = Failing()
    with pytest.raises(RuntimeError):
        bq_optimisation.run_benchmark(client, "p.raw.weather", "p.raw._plain", "p.raw._cluster",
                                      ["geo_id"], bq_optimisation.TABLE_SPECS[0]["queries"])
    assert client.deleted == ["p.raw._plain", "p.raw._cluster"]


def test_report_is_honest_when_clustering_has_no_effect(tmp_path):
    def measure(spec, gain_cluster, gain_project):
        res = [{**q, "sans": 1000, "cluster": 1000, "avec": 50, "gain_cluster": 0.0, "gain": 95.0}
               for q in spec["queries"]]
        for r in res:
            if r["sollicite"] == "clustering":
                r.update(gain_cluster=gain_cluster, gain=gain_project)
        return {"spec": spec, "table_id": f"p.ds.{spec['table']}",
                "info": {"rows": 1, "bytes": 169_000_000, "partitions": 20}, "results": res}

    specs = bq_optimisation.TABLE_SPECS
    measures = [measure(specs[0], 75.9, 0.8), measure(specs[1], 76.8, 4.3), measure(specs[2], 0.0, 0.0)]
    out = tmp_path / "r.md"
    bq_optimisation.write_report(measures, out)
    text = out.read_text(encoding="utf-8")
    assert "mais il n'apporte rien sur `ds.mart_price_climate`" in text
    assert "sans effet mesurable à ce volume" in text
    assert "aucun gain mesurable" in text  # section de la table métier
    assert "devient efficace dès que" not in text
