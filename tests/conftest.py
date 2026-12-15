import os
import shutil
import subprocess
from pathlib import Path

import duckdb
import pytest

ROOT = Path(__file__).resolve().parents[1]
WAREHOUSE = ROOT / "data" / "warehouse.duckdb"
RAW = ROOT / "data" / "raw"


def dbt_bin() -> str:
    return os.environ.get("DBT_BIN") or shutil.which("dbt") or str(ROOT / ".venv" / "bin" / "dbt")


def run_dbt(db_path: Path, *args: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "WAREHOUSE_PATH": str(db_path)}
    return subprocess.run([dbt_bin(), *args, "--profiles-dir", "."], cwd=ROOT / "dbt",
                          env=env, capture_output=True, text=True)


@pytest.fixture(scope="session")
def con():
    if not WAREHOUSE.exists():
        pytest.fail("data/warehouse.duckdb missing: run `make data build` first")
    c = duckdb.connect(str(WAREHOUSE), read_only=True)
    yield c
    c.close()


@pytest.fixture
def warehouse_copy(tmp_path):
    """A private copy of the built warehouse that a test may modify."""
    dst = tmp_path / "warehouse.duckdb"
    shutil.copy(WAREHOUSE, dst)
    return dst
