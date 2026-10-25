from datetime import datetime, timezone
from pathlib import Path
import sqlite3

import cv2
import numpy as np
import pytest

from camera_guard.storage.sqlite import Store
from camera_guard.storage.clips import ClipRecorder


def test_v1_migration_preserves_outbox_and_state_and_v1_still_works(tmp_path):
    path = tmp_path / "events.db"
    old = sqlite3.connect(path)
    old.executescript((Path(__file__).parents[1] / "src/camera_guard/storage/migrations/001_initial.sql").read_text())
    old.execute("PRAGMA user_version=1")
    old.execute("INSERT INTO state VALUES('presence_active','1')")
    old.execute("INSERT INTO events(id,camera_id,kind,captured_at,send_status,created_at) VALUES('old','c6n','person_present','2026-10-24','sent','2026-10-24')")
    old.commit()
    old.close()
    store = Store(path)
    assert path.with_suffix(".pre-v2.sqlite3").exists()
    assert store.event("old")["send_status"] == "sent"
    assert store.state("presence_active") == "1"
    assert store.db.execute("PRAGMA user_version").fetchone()[0] == 2
    store.create_event("new", "c6n", datetime.now(timezone.utc).isoformat(), kind="suspected_fall", track_ref="c6n:1", clip_pending=True)
    assert store.event("new")["track_ref"] == "c6n:1"
    assert store.feedback("new", "false_alarm")
    assert store.list_events(20, 0, None, None, None, "suspected_fall")["total"] == 1
    store.set_monitoring(False)
    assert store.event("new")["send_status"] == "cancelled"
    store.close()
    store = Store(path)
    store.recover_clips()
    assert store.event("new")["clip_status"] == "failed"
    assert store.event("new")["feedback"] == "false_alarm"
    store.close()


@pytest.mark.parametrize("kind", ["suspected_fall", "suspected_inactivity"])
def test_clip_does_not_delay_photo_outbox_and_finishes_atomically(tmp_path, kind):
    store = Store(tmp_path / "events.db")
    now = datetime.now(timezone.utc).isoformat()
    store.create_event("fall", "c6n", now, "photo.jpg", kind, clip_pending=True)
    assert store.next_outbox()["id"] == "fall"
    recorder = ClipRecorder(tmp_path / "clips", store)
    image = np.zeros((240, 320, 3), np.uint8)
    for i in range(26):
        recorder.add(image, i * .2)
    assert recorder.request("fall", 5.)
    assert recorder.jobs["fall"]["end"] == 45.
    for i in range(26, 226):
        recorder.add(image, i * .2)
    recorder.add(image, 45.2)
    assert not recorder.jobs["fall"]["partial"]
    job = recorder.jobs.pop("fall")
    recorder.encode("fall", job)
    event = store.event("fall")
    assert event["clip_status"] == "ready" and event["clip_partial"] == 0
    assert event["send_status"] == "sending" and event["attempts"] == 1
    assert not list((tmp_path / "clips").glob("*.tmp.mp4"))
    capture = cv2.VideoCapture(event["clip_path"])
    assert capture.isOpened()
    duration = capture.get(cv2.CAP_PROP_FRAME_COUNT) / capture.get(cv2.CAP_PROP_FPS)
    assert 44 <= duration <= 46
    capture.release()
    store.close()


def test_clip_failure_and_reset_are_bounded_and_do_not_resend_photo(tmp_path, monkeypatch):
    store = Store(tmp_path / "events.db")
    recorder = ClipRecorder(tmp_path / "clips", store)
    image = np.zeros((240, 320, 3), np.uint8)
    for i in range(50):
        recorder.add(image, i * .2)
    assert len(recorder.ring) <= 30
    for event_id in ["a", "b", "c"]:
        store.create_event(event_id, "c6n", datetime.now(timezone.utc).isoformat(), clip_pending=True)
    assert recorder.request("a", 10.) and recorder.request("b", 10.)
    assert not recorder.request("c", 10.)
    recorder.reset()
    assert not recorder.ring and recorder.jobs["a"]["partial"]
    monkeypatch.setattr("camera_guard.storage.clips.subprocess.run", lambda *_, **__: (_ for _ in ()).throw(OSError()))
    recorder.encode("a", recorder.jobs.pop("a"))
    assert store.event("a")["clip_status"] == "failed"
    assert store.event("a")["send_status"] == "pending"
    store.close()
