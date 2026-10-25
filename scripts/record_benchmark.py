"""Record one C6N scenario without inference, events or Telegram."""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from camera_guard.capture.ffmpeg import NO_WINDOW
from camera_guard.config import ConfigStore, load_env
from camera_guard.storage.instance_lock import InstanceLock


def record(config: Path, output: Path, seconds: float, scenario: str, lighting: str) -> dict:
    if not math.isfinite(seconds) or not 1 <= seconds <= 900:
        raise ValueError("Duration must be between 1 and 900 seconds")
    if not scenario.strip() or lighting not in ("day", "night"):
        raise ValueError("Scenario and day/night lighting are required")
    load_env(Path.cwd() / ".env")
    _, settings = ConfigStore(config).snapshot()
    camera = settings["cameras"][0]
    url = os.getenv(camera.get("rtsp_env", "RTSP_URL"), "")
    if not url:
        raise ValueError("RTSP is not configured")
    lock = InstanceLock(Path(settings["storage"]["directory"]) / ".instance.lock")
    lock.acquire()
    try:
        output.mkdir(parents=True, exist_ok=False)
        media = output / f"{output.name}.mkv"
        metadata = {"recording_id": output.name, "camera_id": camera["id"],
                    "scenario": scenario, "lighting": lighting, "planned_seconds": seconds,
                    "started_at_utc": datetime.now(timezone.utc).isoformat(),
                    "time_reference": "host launch time; camera capture time unverified",
                    "roi": camera.get("roi", []), "split": "unassigned", "status": "recording",
                    "media": media.name, "audio": False}

        def save():
            temporary = output / "metadata.tmp"
            temporary.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary.replace(output / "metadata.json")

        save()
        # Keep original resolution/timestamps; MKV tolerates an interrupted recording.
        command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-n",
                   "-rtsp_transport", "tcp", "-timeout", "10000000", "-i", url,
                   "-map", "0:v:0", "-an", "-sn", "-c:v", "copy", "-t", str(seconds), str(media)]
        process = None
        try:
            print(f"Recording {scenario} ({lighting}), {seconds:g}s -> {output}; Ctrl+C to stop", flush=True)
            process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
            code = process.wait(timeout=seconds + 30)
            metadata["status"] = "complete" if code == 0 else "failed"
        except KeyboardInterrupt:
            metadata["status"] = "interrupted"
        except (OSError, subprocess.TimeoutExpired):
            metadata["status"] = "failed"
        finally:
            if process is not None:
                if process.poll() is None:
                    try:
                        process.communicate(input=b"q\n", timeout=5)
                    except (OSError, subprocess.TimeoutExpired):
                        process.kill()
                        process.wait()
                if process.stdin:
                    process.stdin.close()
            metadata["ended_at_utc"] = datetime.now(timezone.utc).isoformat()
            save()
        try:
            probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                    "-show_entries", "stream=codec_name,width,height,avg_frame_rate:format=duration",
                                    "-of", "json", str(media)], capture_output=True, timeout=15,
                                   creationflags=NO_WINDOW)
            info = json.loads(probe.stdout)
            duration = float(info["format"]["duration"])
            if probe.returncode or not info["streams"] or not math.isfinite(duration) or duration <= 0:
                raise ValueError("Invalid recording")
            metadata.update(duration_seconds=duration, video=info["streams"][0])
            if metadata["status"] == "complete" and duration < seconds - 2:
                metadata["status"] = "incomplete"
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            metadata["status"] = "failed"
        save()
        return metadata
    finally:
        lock.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    parser.add_argument("--output", type=Path, required=True, help="New directory under data/benchmark/")
    parser.add_argument("--seconds", type=float, required=True)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--lighting", choices=("day", "night"), required=True)
    args = parser.parse_args()
    try:
        result = record(args.config, args.output, args.seconds, args.scenario, args.lighting)
    except FileExistsError:
        raise SystemExit("Output directory already exists; use a new --output directory. Existing files were kept.") from None
    except RuntimeError:
        raise SystemExit("Camera Guard is still running and holds the data lock. Stop the app with Ctrl+C in its terminal, then retry. Pausing monitoring on the web does not stop the reader.") from None
    except (OSError, ValueError):
        raise SystemExit("Cannot start: check config/config.yaml, RTSP environment variable, duration and output permissions.") from None
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] != "complete":
        raise SystemExit("Recording is incomplete or failed; inspect the local file before labeling.")


if __name__ == "__main__":
    main()
