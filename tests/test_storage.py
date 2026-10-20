from pathlib import Path
from datetime import datetime, timezone

from camera_guard.storage.sqlite import Store


def test_event_outbox_and_pause(tmp_path: Path):
    store = Store(tmp_path / "events.db")
    store.create_event("a", "c6n", "2026-09-01T00:00:00+00:00", str(tmp_path / "a.jpg"))
    assert store.state("presence_active") == "1"
    store.set_monitoring(False)
    assert store.event("a")["send_status"] == "cancelled"
    assert store.state("manual_enabled") == "0"
    assert store.next_outbox() is None
    store.close()


def test_quota_keeps_pending_photo_and_counts_it(tmp_path: Path):
    store = Store(tmp_path / "events.db")
    first = tmp_path / "first.jpg"
    second = tmp_path / "second.jpg"
    first.write_bytes(b"a" * 10)
    second.write_bytes(b"b" * 10)
    now = datetime.now(timezone.utc).isoformat()
    store.create_event("first", "c6n", now, str(first))
    store.mark_send("first", "sent")
    store.create_event("second", "c6n", now, str(second))
    store.prune(7, 15, 30)
    assert not first.exists()
    assert second.exists()
    assert store.event("first")["photo_path"] is None
    assert store.event("second")["photo_path"] == str(second)
    store.close()


def test_full_queue_expires_pending_not_sending(tmp_path: Path):
    store = Store(tmp_path / "events.db")
    now = datetime.now(timezone.utc).isoformat()
    for index in range(100):
        store.create_event(str(index), "c6n", now, str(tmp_path / f"{index}.jpg"))
    sending = store.next_outbox()
    assert sending["id"] == "0"
    store.create_event("new", "c6n", now, str(tmp_path / "new.jpg"))
    assert store.event("0")["send_status"] == "sending"
    assert store.event("1")["send_status"] == "expired"
    store.close()


def test_password_rotation_invalidates_sessions(tmp_path: Path):
    store = Store(tmp_path / "events.db")
    store.bind_sessions_to_password("first-hash")
    with store.lock:
        store.db.execute("INSERT INTO sessions(token_hash,csrf,expires_at) VALUES('token','csrf','2099-01-01T00:00:00+00:00')")
    store.bind_sessions_to_password("first-hash")
    assert store.db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 1
    store.bind_sessions_to_password("second-hash")
    assert store.db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
    store.close()


def test_offline_queue_survives_pause_and_restart(tmp_path: Path):
    path = tmp_path / "events.db"
    store = Store(path)
    now = datetime.now(timezone.utc).isoformat()
    store.create_event("offline", "c6n", now, kind="camera_offline")
    assert store.state("presence_active", "0") == "0"
    assert store.state("camera_offline") == "1"
    assert store.list_events(20, 0, None, None, None)["items"][0]["has_photo"] is False
    store.set_monitoring(False)
    assert store.next_outbox()["id"] == "offline"
    store.close()
    store = Store(path)
    store.recover()
    assert store.state("camera_offline") == "1"
    assert store.next_outbox()["id"] == "offline"
    store.mark_send("offline", "sent")
    assert store.next_outbox() is None
    store.close()
