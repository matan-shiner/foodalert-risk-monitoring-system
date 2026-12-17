"""Temporary on/off switches for data sources.

Config lives in config/source_switches.json. A disabled source is skipped by
ingestion and excluded from the dashboard; its stored rows are parked in
alerts_archive / alert_scores_archive (see scripts/apply_source_switches.py),
never deleted.
"""
from __future__ import annotations
import json
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "source_switches.json"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {"disabled_sources": []}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def disabled_sources() -> list[str]:
    return list(load_config().get("disabled_sources", []))


def enabled_sources(all_sources) -> list[str]:
    off = set(disabled_sources())
    return [s for s in all_sources if s not in off]
