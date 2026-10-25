from datetime import datetime, timezone
import os
from pathlib import Path
import time

import numpy as np
import pytest

from camera_guard.domain.types import FramePacket
from camera_guard.inference import pose_worker


def echo_worker(connection, model):
    connection.send(("ready", "test-hash", "CPU"))
    frame, confidence = connection.recv()
    assert frame.image.shape == (24, 32, 3) and confidence == .1
    connection.send(("ok", []))
    connection.recv()


def crash_worker(connection, model):
    os._exit(87)


def stalled_worker(connection, model):
    connection.send(("ready", "test-hash", "CPU"))
    connection.recv()
    time.sleep(30)


def frame():
    return FramePacket("test", 1, datetime.now(timezone.utc), 1., np.zeros((24, 32, 3), np.uint8))


def test_worker_exchanges_frame_and_detects_process_death(monkeypatch):
    monkeypatch.setattr(pose_worker, "_serve_pose", echo_worker)
    worker = pose_worker.PoseWorker(Path("unused"))
    try:
        assert worker.backend == "CPU" and worker.path_hash == "test-hash"
        assert worker.estimate(frame(), .1) == []
        worker.process.terminate()
        worker.process.join(timeout=3)
        with pytest.raises(pose_worker.PoseWorkerError, match="disconnected|stopped"):
            worker.estimate(frame(), .1)
    finally:
        worker.close()
    assert not worker.process.is_alive()


def test_native_exit_during_initialization_does_not_kill_parent(monkeypatch):
    monkeypatch.setattr(pose_worker, "_serve_pose", crash_worker)
    with pytest.raises(pose_worker.PoseWorkerError, match="exit code 87"):
        pose_worker.PoseWorker(Path("unused"))


def test_hung_inference_times_out_and_closes_child(monkeypatch):
    monkeypatch.setattr(pose_worker, "_serve_pose", stalled_worker)
    worker = pose_worker.PoseWorker(Path("unused"))
    receive = worker._receive
    monkeypatch.setattr(worker, "_receive", lambda _: receive(.1))
    with pytest.raises(pose_worker.PoseWorkerError, match="timed out"):
        worker.estimate(frame(), .1)
    assert not worker.process.is_alive()
