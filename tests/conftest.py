from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    """Не даёт тестам читать/писать настоящий конфиг пользователя."""
    monkeypatch.setenv("VIZP_CONFIG", str(tmp_path / "settings.json"))
