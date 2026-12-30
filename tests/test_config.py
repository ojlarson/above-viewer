"""Unit tests for `datasets.json` validation and loading."""

from __future__ import annotations

from pathlib import Path

import pytest

from above_viewer.config import ConfigError, dataset_dirs, load_config, validate_config


def test_load_repo_datasets_json() -> None:
    cfg_path = Path("datasets.json")
    if not cfg_path.is_file():
        pytest.skip("datasets.json not present")
    cfg = load_config(cfg_path)
    assert cfg["schemaVersion"] == 3
    assert len(cfg["datasets"]) >= 1
    assert any(ds["primary"] for ds in cfg["datasets"])
    assert "above_tifs" in dataset_dirs(cfg)


def test_duplicate_dataset_id_rejected() -> None:
    raw = {
        "datasets": [
            {"id": "dup", "label": "One", "type": "geojson"},
            {"id": "dup", "label": "Two", "type": "geojson"},
        ]
    }
    with pytest.raises(ConfigError, match="Duplicate dataset id"):
        validate_config(raw)


def test_invalid_year_regex_rejected() -> None:
    raw = {"datasets": [{"id": "bad", "label": "Bad", "type": "geojson", "yearRegex": r"\d{4}"}]}
    with pytest.raises(ConfigError, match="capture group"):
        validate_config(raw)


def test_continuous_cog_requires_ramp_and_range() -> None:
    raw = {
        "datasets": [
            {"id": "cont", "label": "Burn Severity", "type": "cog", "dataKind": "continuous"}
        ]
    }
    with pytest.raises(ConfigError, match="valueRange"):
        validate_config(raw)
