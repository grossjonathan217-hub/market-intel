"""Tests prüfen die Mechanik mit festen, großzügigen Einstellungen – unabhängig davon,
wie streng config/watchlist.yaml gerade eingestellt ist."""
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def test_config(tmp_path, monkeypatch):
    cfg = yaml.safe_load((ROOT / "config" / "watchlist.yaml").read_text())
    s = cfg["settings"]
    s.update(min_news_relevance="MITTEL", require_clear_direction=False, opportunity_min_score=5,
             opportunity_min_chance=None)
    cfg["briefings"]["enabled"] = True
    cfg["crypto_movers"]["enabled"] = True
    cfg["digest"].update(enabled=True, max_items=5, min_relevance=3, min_chance=None)
    p = tmp_path / "watchlist.yaml"
    p.write_text(yaml.safe_dump(cfg, allow_unicode=True))
    monkeypatch.setenv("MI_CONFIG", str(p))
    import test_system
    monkeypatch.setattr(test_system, "CFG", cfg, raising=False)
    return cfg
