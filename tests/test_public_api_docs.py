"""Public documentation exposure and internal schema generation."""

import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    ("flag", "expected_status"), [(None, 200), ("true", 200), ("false", 404)]
)
def test_public_documentation_routes_and_internal_schema(
    flag, expected_status, tmp_path
):
    # Import in a fresh process because the application is constructed at import.
    # No secrets or local .env file are needed to generate its contract.
    env = os.environ.copy()
    for key in ("PUBLIC_API_DOCS_ENABLED", "JWT_SECRET", "INVITATION_ENCRYPTION_KEY"):
        env.pop(key, None)
    if flag is not None:
        env["PUBLIC_API_DOCS_ENABLED"] = flag
    code = """
import json
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)
responses = {path: client.get(path).status_code for path in ("/docs", "/redoc", "/openapi.json")}
print(json.dumps({"responses": responses, "schema": app.openapi()}))
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(result.stdout)
    assert data["responses"] == {
        "/docs": expected_status,
        "/redoc": expected_status,
        "/openapi.json": expected_status,
    }
    assert data["schema"]["info"]["title"] == "Niscala API"
    assert "/health" in data["schema"]["paths"]
    assert "components" in data["schema"]


def test_production_disables_public_docs_without_disabling_development():
    with (ROOT / "fly.prod.toml").open("rb") as file:
        production = tomllib.load(file)
    with (ROOT / "fly.toml").open("rb") as file:
        development = tomllib.load(file)

    assert str(production["env"]["PUBLIC_API_DOCS_ENABLED"]).lower() == "false"
    assert (
        str(development.get("env", {}).get("PUBLIC_API_DOCS_ENABLED", "true")).lower()
        == "true"
    )
