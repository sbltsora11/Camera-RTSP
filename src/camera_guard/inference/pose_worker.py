from __future__ import annotations

import faulthandler
import multiprocessing
from pathlib import Path
import threading
import time


class PoseWorkerError(RuntimeError):
    pass


def _serve_pose(connection, model: Path):
    faulthandler.enable()
    try:
        from camera_guard.inference.pose import PoseDetector
        detector = PoseDetector(model)
        connection.send(("ready", detector.path_hash, detector.backend))
        while True:
            request = connection.recv()
            if request is None:
                return
            frame, confidence = request
            connection.send(("ok", detector.estimate(frame, confidence)))
    except (EOFError, KeyboardInterrupt):
        pass
    except Exception as exc:
        connection.send(("error", type(exc).__name__))
    finally:
        connection.close()


class PoseWorker:
    """One outstanding frame; native ORT failures stay outside the web/V1 process."""

    def __init__(self, model: Path):
        self.lock = threading.RLock()
        context = multiprocessing.get_context("spawn")
        self.connection, child = context.Pipe()
        self.process = context.Process(target=_serve_pose, args=(child, model), daemon=True)
        try:
            self.process.start()
            child.close()
            response = self._receive(20.)
            if response[0] != "ready":
                raise PoseWorkerError("Pose model initialization failed")
            _, self.path_hash, self.backend = response
        except Exception:
            child.close()
            self.close()
            raise

    def _receive(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.connection.poll(.05):
                try:
                    return self.connection.recv()
                except EOFError:
                    self.process.join(timeout=.5)
                    raise PoseWorkerError(f"Pose worker stopped (exit code {self.process.exitcode}); V1 remains available") from None
            if not self.process.is_alive():
                break
        if not self.process.is_alive():
            self.process.join(timeout=.1)
            raise PoseWorkerError(f"Pose worker stopped (exit code {self.process.exitcode}); V1 remains available")
        raise PoseWorkerError("Pose worker timed out; V1 remains available")

    def estimate(self, frame, confidence):
        with self.lock:
            try:
                self.connection.send((frame, confidence))
                response = self._receive(2.)
                if response[0] != "ok":
                    raise PoseWorkerError("Pose inference failed")
                return response[1]
            except (OSError, EOFError, PoseWorkerError) as exc:
                self.close()
                if isinstance(exc, PoseWorkerError):
                    raise
                raise PoseWorkerError("Pose worker disconnected; V1 remains available") from None

    def close(self):
        with self.lock:
            self.connection.close()
            if self.process.pid is not None:
                if self.process.is_alive():
                    self.process.terminate()
                self.process.join(timeout=3)
