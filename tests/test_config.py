from pathlib import Path

import pytest
import yaml

from camera_guard.config import ConfigError, ConfigStore


def test_atomic_settings_write_preserves_previous_on_failure(tmp_path: Path, monkeypatch):
    source = Path(__file__).parents[1] / "config" / "config.example.yaml"
    config_path = tmp_path / "config.yaml"
    config_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    store = ConfigStore(config_path)
    original = config_path.read_bytes()

    def fail_replace(*args):
        raise OSError("disk failure")

    monkeypatch.setattr("camera_guard.config.os.replace", fail_replace)
    with pytest.raises(OSError):
        store.update_camera(1, {"name": "New name"})
    assert config_path.read_bytes() == original
    assert store.snapshot()[1]["cameras"][0]["name"] == "Camera C6N"
    assert store.revision == 1


@pytest.mark.parametrize("field,value", [
    ("schedule", {"start": "08:00", "end": "09:00"}),
    ("roi", [[0, 0], [1, 1]]),
    ("confidence", "invalid"),
    ("confirm_frames", 1.5),
])
def test_invalid_settings_rejected(tmp_path: Path, field, value):
    source = Path(__file__).parents[1] / "config" / "config.example.yaml"
    config_path = tmp_path / "config.yaml"
    config_path.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    store = ConfigStore(config_path)
    with pytest.raises(ConfigError):
        store.update_camera(1, {field: value})
    assert store.revision == 1
