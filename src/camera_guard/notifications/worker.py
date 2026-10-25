from __future__ import annotations

import logging
import threading
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from camera_guard.notifications.telegram import Telegram, TelegramError
from camera_guard.storage.sqlite import Store

LOG = logging.getLogger(__name__)


class DeliveryWorker:
    def __init__(self, store: Store, telegram: Telegram, stop: threading.Event, control_lock: threading.RLock, camera_name):
        self.store, self.telegram, self.stop, self.control_lock, self.camera_name = store, telegram, stop, control_lock, camera_name
        self.error: str | None = None
        self.auth_failed = False
        self.confirmations = deque(maxlen=100)
        self.confirmation_latencies_ms = deque(maxlen=300)
        self.confirmation_count = 0
        self.confirmation_ack_count = 0

    def track_confirmation(self, event_id: str, confirmed_mono: float) -> None:
        with self.control_lock:
            self.confirmations.append((event_id, confirmed_mono))
            self.confirmation_count += 1

    def run(self) -> None:
        self.store.recover()
        while not self.stop.is_set():
            if self.auth_failed:
                self.store.expire_pending()
                self.stop.wait(5)
                continue
            with self.control_lock:
                event = self.store.next_outbox()
            if not event:
                self.stop.wait(1)
                continue
            path = Path(event["photo_path"]) if event["photo_path"] else None
            offline = event["kind"] == "camera_offline"
            if not offline and (not path or not path.is_file()):
                self.store.mark_send(event["id"], "failed", "Ảnh không còn trên máy")
                continue
            try:
                local = datetime.fromisoformat(event["captured_at"]).astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
                title = {"camera_offline": "Mất kết nối camera", "person_present": "Người xuất hiện",
                         "suspected_fall": "Nghi té ngã", "suspected_inactivity": "Nghi bất động sau té ngã"}[event["kind"]]
                caption = f"{title} • {self.camera_name()} ({event['camera_id']})\n{local:%d/%m/%Y %H:%M:%S}\nMã: {event['id']}"
                if offline:
                    self.telegram.send_text(caption)
                else:
                    self.telegram.send(path.read_bytes(), caption)
                acknowledged_at = time.monotonic()
                self.store.mark_send(event["id"], "sent")
                with self.control_lock:
                    confirmed_at = next((when for event_id, when in self.confirmations if event_id == event["id"]), None)
                    if confirmed_at is not None:
                        self.confirmation_latencies_ms.append((acknowledged_at - confirmed_at) * 1000)
                        self.confirmation_ack_count += 1
                        self.confirmations.remove((event["id"], confirmed_at))
                self.error = None
            except TelegramError as exc:
                self.error = str(exc)
                if exc.auth:
                    self.auth_failed = True
                if exc.retry and not exc.auth:
                    delay = exc.retry_after or min(30, 2 ** min(event["attempts"], 5))
                    self.store.mark_send(event["id"], "pending", str(exc), delay)
                else:
                    self.store.mark_send(event["id"], "failed", str(exc))
            except OSError:
                self.store.mark_send(event["id"], "failed", "Không đọc được ảnh")
