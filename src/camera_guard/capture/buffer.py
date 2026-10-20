from __future__ import annotations

import threading
from camera_guard.domain.types import FramePacket


class LatestFrame:
    def __init__(self):
        self.condition = threading.Condition()
        self.frame: FramePacket | None = None

    def put(self, frame: FramePacket) -> None:
        with self.condition:
            self.frame = frame
            self.condition.notify_all()

    def after(self, sequence: int, timeout: float = 1) -> FramePacket | None:
        with self.condition:
            self.condition.wait_for(lambda: self.frame is not None and self.frame.sequence > sequence, timeout)
            return self.frame if self.frame is not None and self.frame.sequence > sequence else None
