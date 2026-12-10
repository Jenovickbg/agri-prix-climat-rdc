"""Contrôles d'hygiène de sécurité du dépôt (sans accès réseau)."""

import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _env_example() -> dict:
    values = {}
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.lstrip().startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def test_env_example_documents_every_compose_variable():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    used = set(re.findall(r"\$\{([A-Z0-9_]+)", compose))
    missing = used - set(_env_example())
    assert not missing, f"Variables utilisées par docker-compose.yml absentes de .env.example : {missing}"


def test_env_example_contains_no_real_secret():
    for key, value in _env_example().items():
        if "SECRET" in key or "PASSWORD" in key:
            assert value == "a-generer", f"{key} doit rester un exemple dans .env.example"


def test_compose_has_no_hardcoded_password():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for name, service in compose["services"].items():
        env = service.get("environment") or {}
        for key, value in env.items():
            if any(word in key for word in ("PASSWORD", "SECRET")) or "SQL_ALCHEMY_CONN" in key:
                assert "${" in str(value), f"{name}.{key} est écrit en clair"


def test_sensitive_files_are_ignored_by_git():
    candidates = [".env", "terraform/terraform.tfvars", "terraform/terraform.tfstate",
                  "credentials.json", "my-service-account.json", "dashboard/.streamlit/secrets.toml",
                  "data/bronze/x.parquet", "dbt/target/manifest.json"]
    result = subprocess.run(["git", "check-ignore", *candidates], cwd=ROOT, capture_output=True, text=True)
    ignored = set(result.stdout.split())
    assert ignored == set(candidates), f"Non ignorés : {set(candidates) - ignored}"


def test_web_interfaces_listen_on_localhost_only():
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    for name, service in compose["services"].items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"{name} expose {port} hors de la machine locale"
