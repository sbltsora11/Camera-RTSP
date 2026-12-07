from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import pytest
import yaml

from camera_guard.storage.instance_lock import InstanceLock
from camera_guard.storage.sqlite import Store
from scripts.backup_v1 import backup, restore, verify


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "project"
    for name in ("src", "scripts", "deploy", "tests", "models/weights", "config", "data/snapshots", "docs", "plan", "requirements"):
        (root / name).mkdir(parents=True)
    for name in ("pyproject.toml", "README.md", "map.md", "hướng dẫn.md", "models/manifest.json", "plan/plan.md", ".env.example"):
        (root / name).write_text("fixture", encoding="utf-8")
    for name in ("requirements", "requirements-dev", "requirements-export", "requirements-pose-export"):
        (root / "requirements" / f"{name}.lock").write_text("fixture", encoding="utf-8")
    settings = yaml.safe_load((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"))
    for role in ("primary", "fallback"):
        (root / settings["model"][role]).write_bytes(b"model")
    (root / "config/config.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    (root / "config/config.example.yaml").write_text(yaml.safe_dump(settings), encoding="utf-8")
    (root / ".env").write_text("SECRET=do-not-copy", encoding="utf-8")
    store = Store(root / "data/events.sqlite3")
    photo = root / "data/snapshots/person.jpg"
    photo.write_bytes(b"photo")
    store.create_event("person", "c6n", datetime.now(timezone.utc).isoformat(), str(photo))
    store.create_event("offline", "c6n", datetime.now(timezone.utc).isoformat(), kind="camera_offline")
    store.set_state("camera_offline", "1")
    yield root, store
    store.close()


def test_wal_backup_and_isolated_restore_preserve_events_outbox_and_models(project, tmp_path):
    root, source = project
    # Keep the connection open so that the backup must include uncheckpointed WAL data.
    assert (root / "data/events.sqlite3-wal").stat().st_size > 0
    destination = tmp_path / "snapshot"
    backup(root, root / "config/config.yaml", destination)
    assert verify(destination)["format"] == 1
    assert not (destination / ".env").exists()
    assert not (destination / "data/.instance.lock").exists()
    assert not (destination / "data/events.sqlite3-wal").exists()
    original = source.event("person")
    source.create_event("later", "c6n", datetime.now(timezone.utc).isoformat(), kind="camera_offline")
    restored_root = tmp_path / "restored"
    restore(destination, restored_root)
    assert {path.name for path in (restored_root / "requirements").glob("*.lock")} == {
        "requirements.lock", "requirements-dev.lock", "requirements-export.lock", "requirements-pose-export.lock",
    }
    assert (restored_root / "plan/plan.md").is_file()
    assert (restored_root / "hướng dẫn.md").is_file()
    restored = Store(restored_root / "data/events.sqlite3")
    try:
        person = restored.event("person")
        assert person == original | {"photo_path": str(restored_root / "data/snapshots/person.jpg")}
        assert Path(person["photo_path"]).read_bytes() == b"photo"
        assert restored.event("later") is None
        assert restored.event("offline")["send_status"] == "pending"
        assert restored.state("camera_offline") == "1"
        settings = yaml.safe_load((restored_root / "config/config.yaml").read_text(encoding="utf-8"))
        assert settings["storage"]["directory"] == str(restored_root / "data")
        assert Path(settings["model"]["primary"]).read_bytes() == b"model"
        assert source.event("person") == original
        assert source.event("later") is not None
        verify(destination)
    finally:
        restored.close()


def test_backup_refuses_running_app_and_existing_or_recursive_destination(project, tmp_path):
    root, _ = project
    destination = tmp_path / "snapshot"
    lock = InstanceLock(root / "data/.instance.lock")
    lock.acquire()
    try:
        with pytest.raises(RuntimeError):
            backup(root, root / "config/config.yaml", destination)
        assert not destination.exists()
    finally:
        lock.release()
    with pytest.raises(ValueError):
        backup(root, root / "config/config.yaml", root / "backup")
    destination.mkdir()
    with pytest.raises(ValueError):
        backup(root, root / "config/config.yaml", destination)
    assert not list(destination.iterdir())


@pytest.mark.parametrize("damage", ["checksum", "extra", "missing_photo", "new_schema"])
def test_failed_backup_or_restore_never_publishes_partial_result(project, tmp_path, damage):
    root, store = project
    destination = tmp_path / "snapshot"
    if damage in ("missing_photo", "new_schema"):
        if damage == "missing_photo":
            (root / "data/snapshots/person.jpg").unlink()
        else:
            store.db.execute("PRAGMA user_version=3")
        with pytest.raises(ValueError):
            backup(root, root / "config/config.yaml", destination)
        assert not destination.exists()
        assert not list(tmp_path.glob(".camera-guard-backup-*"))
        return
    backup(root, root / "config/config.yaml", destination)
    (destination / ("README.md" if damage == "checksum" else "extra.txt")).write_text("damaged", encoding="utf-8")
    with pytest.raises(ValueError):
        restore(destination, tmp_path / "restored")
    assert not (tmp_path / "restored").exists()


def test_restore_never_overwrites_existing_directory(project, tmp_path):
    root, _ = project
    snapshot = tmp_path / "snapshot"
    backup(root, root / "config/config.yaml", snapshot)
    with pytest.raises(ValueError):
        restore(snapshot, root)
    with pytest.raises(ValueError):
        restore(snapshot, snapshot / "nested")


def test_sqlite_backup_is_read_only_to_source(project, tmp_path):
    root, store = project
    before = list(store.db.iterdump())
    backup(root, root / "config/config.yaml", tmp_path / "snapshot")
    assert list(store.db.iterdump()) == before
    db = sqlite3.connect(tmp_path / "snapshot/data/events.sqlite3")
    try:
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    finally:
        db.close()


def test_v2_clip_and_feedback_are_preserved_and_rebased(project, tmp_path):
    root, source = project
    clip = root / "data/clips/fall.mp4"
    clip.parent.mkdir()
    clip.write_bytes(b"clip")
    source.create_event("fall", "c6n", datetime.now(timezone.utc).isoformat(), kind="suspected_fall", track_ref="session:1")
    source.set_clip("fall", "ready", str(clip))
    source.feedback("fall", "false_alarm")
    backup(root, root / "config/config.yaml", tmp_path / "snapshot")
    restore(tmp_path / "snapshot", tmp_path / "restored")
    restored = Store(tmp_path / "restored/data/events.sqlite3")
    try:
        event = restored.event("fall")
        assert Path(event["clip_path"]).read_bytes() == b"clip"
        assert Path(event["clip_path"]).is_relative_to(tmp_path / "restored")
        assert event["feedback"] == "false_alarm" and event["track_ref"] == "session:1"
        assert source.event("fall")["clip_path"] == str(clip)
    finally:
        restored.close()
