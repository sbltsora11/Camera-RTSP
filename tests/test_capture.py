import hashlib
import shutil
import subprocess
import threading

import pytest

from camera_guard.capture.ffmpeg import CameraReader


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="Requires FFmpeg")
def test_timestamp_jump_does_not_manufacture_repeated_camera_frames(monkeypatch):
    stop = threading.Event()
    frames = []

    class Buffer:
        def put(self, frame):
            frames.append(frame)

    reader = CameraReader("test", "not-a-network-url", Buffer(), stop)
    monkeypatch.setattr(reader, "_dimensions", lambda: (32, 24))
    real_popen = subprocess.Popen

    def local_source(command, **kwargs):
        # Two decoded frames five seconds apart; CFR would fill the gap with duplicates.
        command = ["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                   "testsrc2=size=32x24:rate=2:duration=1", "-vf", "setpts=PTS*10"] + command[command.index("-an"):]
        process = real_popen(command, **kwargs)
        original = process.stdout

        class Output:
            def read(self, size):
                data = original.read(size)
                if not data:
                    stop.set()
                return data

        process.stdout = Output()
        return process

    monkeypatch.setattr("camera_guard.capture.ffmpeg.subprocess.Popen", local_source)
    reader.run()
    assert len(frames) == 2
    assert frames[0].sequence == 1 and frames[1].sequence == 2
    assert hashlib.sha256(frames[0].image.tobytes()).digest() != hashlib.sha256(frames[1].image.tobytes()).digest()
