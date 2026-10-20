from __future__ import annotations

"""Kiểm tra các điều kiện cục bộ trước khi kết nối camera thật.

Script không in URL RTSP, bot token hoặc chat ID.
"""

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

from camera_guard.config import ConfigError, ConfigStore, load_env


ROOT = Path(__file__).resolve().parents[1]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def present(name: str) -> bool:
    return bool(os.getenv(name, "").strip())


def digest(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def check(label: str, ok: bool, detail: str) -> bool:
    status = "OK" if ok else "THIẾU/LỖI"
    print(f"[{status}] {label}: {detail}")
    return ok


def main() -> int:
    load_env(ROOT / ".env")
    results: list[bool] = []
    results.append(check("Python", sys.version_info >= (3, 11), sys.version.split()[0]))
    results.append(check("ffmpeg", shutil.which("ffmpeg") is not None, "có trong PATH"))
    results.append(check("ffprobe", shutil.which("ffprobe") is not None, "có trong PATH"))

    try:
        import onnxruntime as ort

        providers = ort.get_available_providers()
        results.append(check("ONNX Runtime", True, ", ".join(providers)))
        results.append(check("DirectML", "DmlExecutionProvider" in providers, "DmlExecutionProvider khả dụng" if "DmlExecutionProvider" in providers else "không khả dụng; sẽ dùng CPU dự phòng"))
    except ImportError:
        results.extend([check("ONNX Runtime", False, "chưa cài"), check("DirectML", False, "không thể kiểm tra")])

    manifest_path = ROOT / "models" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        model_results = []
        for name, metadata in manifest["models"].items():
            model_path = ROOT / metadata["file"]
            valid = model_path.is_file() and digest(model_path) == metadata["sha256"]
            model_results.append(valid)
            check(f"Model {name}", valid, "checksum khớp" if valid else "thiếu hoặc checksum không khớp")
        results.append(all(model_results))
    except (OSError, KeyError, ValueError):
        results.append(check("Model manifest", False, "không đọc được models/manifest.json"))

    config_path = ROOT / "config" / "config.yaml"
    try:
        ConfigStore(config_path)
        results.append(check("config/config.yaml", config_path.is_file(), "hợp lệ" if config_path.is_file() else "chưa tạo từ config.example.yaml"))
    except (OSError, ConfigError) as error:
        results.append(check("config/config.yaml", False, str(error)))

    for name in ("RTSP_URL", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "WEB_ADMIN_PASSWORD_HASH"):
        results.append(check(f".env {name}", present(name), "đã đặt" if present(name) else "chưa đặt"))

    passed = all(results)
    print("\nSẵn sàng kiểm tra thiết bị thật." if passed else "\nHoàn tất các mục THIẾU/LỖI rồi chạy lại script này.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
