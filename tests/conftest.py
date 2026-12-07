"""Shared fixtures. Every test runs against the simulator or the fake adapter."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from obd2app.core.db import Database
from obd2app.main import create_app
from obd2app.settings import load_config, load_vehicle


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("OBD2APP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OBD2APP_MODE", "sim")
    monkeypatch.setenv("OBD2APP_SIM_CLASS", "modern_can")
    monkeypatch.setenv("OBD2APP_SIM_SCENARIO", "city_loop")
    monkeypatch.setenv("OBD2APP_SIM_SEED", "1234")
    app = create_app(load_config(), load_vehicle(), Database(tmp_path / "test.sqlite"))
    with TestClient(app) as test_client:
        yield test_client


def pytest_configure(config: pytest.Config) -> None:
    os.environ.setdefault("OBD2APP_MODE", "sim")
