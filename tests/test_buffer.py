from datetime import datetime, timezone

from camera_guard.capture.buffer import LatestFrame
from camera_guard.domain.types import FramePacket


def test_latest_frame_replaces_backlog_and_is_not_processed_twice():
    buffer = LatestFrame()
    for sequence in range(100):
        buffer.put(FramePacket("c6n", sequence, datetime.now(timezone.utc), float(sequence), None))
    assert buffer.after(-1, timeout=0).sequence == 99
    assert buffer.after(98, timeout=0).sequence == 99
    assert buffer.after(99, timeout=0) is None
