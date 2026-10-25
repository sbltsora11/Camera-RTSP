"""Bounded full-app diagnostic on an isolated database, with Telegram replaced locally."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import time

import yaml

from camera_guard.app import CameraGuard
from camera_guard.config import ConfigStore
from camera_guard.storage.instance_lock import InstanceLock
from scripts.benchmark_live import gpu_sample, process_sample


def run(config: Path, output: Path, seconds: float):
    if not math.isfinite(seconds) or not 0 < seconds <= 72 * 3600:
        raise ValueError("Duration must be 0..259200 seconds (72 hours)")
    _, settings = ConfigStore(config).snapshot()
    # Also lock the real data directory so the diagnostic cannot run beside V1.
    original_lock = InstanceLock(Path(settings["storage"]["directory"]) / ".instance.lock")
    original_lock.acquire()
    guard = None
    try:
        output.mkdir(parents=True, exist_ok=False)
        settings["storage"]["directory"] = str((output / "runtime").resolve())
        settings["cameras"][0]["v2"] = {"enabled": True, "fall_enabled": True, "inactivity_enabled": True,
                                         "source_freshness_waived": True, "inactivity_seconds": 30.}
        isolated_config = output / "config.yaml"
        isolated_config.write_text(yaml.safe_dump(settings, allow_unicode=True), encoding="utf-8")
        guard = CameraGuard(isolated_config)
        simulated_sends = 0
        def simulate_send(*_):
            nonlocal simulated_sends
            simulated_sends += 1
        guard.telegram.send = simulate_send
        guard.telegram.send_text = simulate_send
        guard.start()
        started = time.monotonic()
        restarted = False
        last_resource = -10.
        with (output / "status.jsonl").open("w", encoding="utf-8") as rows, (output / "resources.jsonl").open("w", encoding="utf-8") as resources:
            while time.monotonic() - started < seconds and not (output / "STOP").exists():
                elapsed = time.monotonic() - started
                status = guard.status()
                rows.write(json.dumps({"elapsed_seconds": elapsed, "status": status}) + "\n")
                rows.flush()
                if elapsed - last_resource >= 10:
                    import os
                    resources.write(json.dumps({"elapsed_seconds": elapsed, "python": process_sample(os.getpid()),
                                                "pose_worker": process_sample(guard.pose_detector.process.pid) if getattr(guard, "pose_detector", None) is not None else None,
                                                "ffmpeg": process_sample(guard.reader.process.pid) if guard.reader and guard.reader.process else None,
                                                "gpu": gpu_sample()}) + "\n")
                    resources.flush()
                    last_resource = elapsed
                if elapsed >= 30 and not restarted and guard.reader and guard.reader.connected:
                    guard.reader.shutdown()
                    restarted = True
                report = {"status": "running", "elapsed_seconds": elapsed, "last": status,
                          "scope": "isolated full application; no network Telegram delivery", "delivery_simulated": True,
                          "simulated_sends": simulated_sends}
                (output / "summary.tmp").write_text(json.dumps(report, indent=2), encoding="utf-8")
                (output / "summary.tmp").replace(output / "summary.json")
                guard.stop.wait(1)
        guard.shutdown()
        guard = None
        report.update(status="stopped" if (output / "STOP").exists() else "completed", elapsed_seconds=time.monotonic() - started, ffmpeg_restart_requested=restarted)
        (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        if guard:
            guard.shutdown()
        original_lock.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=120.)
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.config, args.output, args.seconds)))
    except Exception as exc:
        parser.exit(1, f"V2 diagnostic failed: {type(exc).__name__}\n")


if __name__ == "__main__":
    main()
