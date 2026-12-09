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
