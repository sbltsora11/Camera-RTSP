import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from camera_guard.notifications.telegram import TelegramError
from camera_guard.notifications.worker import DeliveryWorker
from camera_guard.storage.sqlite import Store


class FlakyTelegram:
    def __init__(self):
        self.calls = 0

    def send(self, photo: bytes, caption: str) -> None:
        self.calls += 1
        assert photo == b"photo"
        assert "event-1" in caption
        if self.calls == 1:
            raise TelegramError("network", retry=True, retry_after=.1)


def test_delivery_retries_and_marks_sent(tmp_path: Path):
    store = Store(tmp_path / "events.db")
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"photo")
    store.create_event("event-1", "c6n", datetime.now(timezone.utc).isoformat(), str(photo))
    stop = threading.Event()
    telegram = FlakyTelegram()
    worker = DeliveryWorker(store, telegram, stop, threading.RLock(), lambda: "Camera C6N")
    worker.track_confirmation("event-1", time.monotonic())
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 4
    try:
        while time.monotonic() < deadline and store.event("event-1")["send_status"] != "sent":
            time.sleep(.05)
        assert store.event("event-1")["send_status"] == "sent"
        assert telegram.calls == 2
        assert len(worker.confirmation_latencies_ms) == 1
        assert worker.confirmation_count == worker.confirmation_ack_count == 1
        assert not worker.confirmations
        assert 0 <= worker.confirmation_latencies_ms[0] < 4000
    finally:
        stop.set()
        thread.join(timeout=2)
        store.close()


def test_offline_text_retries_while_paused(tmp_path: Path):
    store = Store(tmp_path / "events.db")
    store.set_monitoring(False)
    store.create_event("offline", "c6n", datetime.now(timezone.utc).isoformat(), kind="camera_offline")
    stop = threading.Event()

    class TextTelegram:
        calls = 0

        def send_text(self, text):
            self.calls += 1
            assert "Mất kết nối camera" in text and "Camera C6N (c6n)" in text
            assert "offline" in text
            if self.calls == 1:
                raise TelegramError("network", retry=True, retry_after=.01)

    telegram = TextTelegram()
    worker = DeliveryWorker(store, telegram, stop, threading.RLock(), lambda: "Camera C6N")
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline and store.event("offline")["send_status"] != "sent":
            time.sleep(.01)
        assert store.event("offline")["send_status"] == "sent"
        assert telegram.calls == 2
        # Events restored after restart have no trustworthy monotonic confirmation time.
        assert not worker.confirmation_latencies_ms
    finally:
        stop.set()
        thread.join(timeout=2)
        store.close()
