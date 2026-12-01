from __future__ import annotations

import argparse
import getpass
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

import uvicorn

from camera_guard.api.auth import password_hash
from camera_guard.config import ConfigStore, load_env
from camera_guard.api.http_protocol import CameraHTTPProtocol

# Camera/FFmpeg use threads and Popen; the web loop needs sockets only on Windows.
WEB_LOOP = "asyncio:SelectorEventLoop" if os.name == "nt" else "auto"


class SecretFilter(logging.Filter):
    def __init__(self, secrets: list[str]):
        super().__init__()
        self.secrets = [secret for secret in secrets if secret]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for secret in self.secrets:
            message = message.replace(secret, "[REDACTED]")
        record.msg = message
        record.args = ()
        return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config/config.yaml")
    parser.add_argument("--demo", action="store_true", help="Mở dashboard demo để tải MP4 lên (127.0.0.1:8001)")
    parser.add_argument("--demo-video", type=Path, help="Phát file MP4 cục bộ trên dashboard demo (127.0.0.1:8001)")
    parser.add_argument("--hash-password", action="store_true", help="In hash cho WEB_ADMIN_PASSWORD_HASH")
    args = parser.parse_args()
    if args.hash_password:
        password = getpass.getpass("Mật khẩu quản trị: ")
        if len(password) < 12:
            parser.error("Mật khẩu cần ít nhất 12 ký tự")
        print(password_hash(password))
        return
    config_path = Path(args.config).resolve()
    demo_video = args.demo_video.resolve() if args.demo_video else None
    demo = args.demo or demo_video is not None
    if demo_video and (demo_video.suffix.lower() != ".mp4" or not demo_video.is_file()):
        parser.error("--demo-video cần đường dẫn đến file MP4 có sẵn")
    load_env(Path.cwd() / ".env")
    config = ConfigStore(config_path)
    _, settings = config.snapshot()
    log_dir = Path(settings["storage"]["directory"])
    if demo:
        log_dir /= "demo"
    log_dir /= "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(log_dir / "camera-guard.log", maxBytes=10_000_000, backupCount=5, encoding="utf-8")
    stream = logging.StreamHandler()
    secrets = [os.getenv(settings["cameras"][0].get("rtsp_env", "RTSP_URL"), ""), os.getenv("TELEGRAM_BOT_TOKEN", "")]
    for output in (handler, stream):
        output.addFilter(SecretFilter(secrets))
    logging.basicConfig(level=logging.INFO, handlers=[handler, stream], format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    from camera_guard.api.app import create_app
    host, port = ("127.0.0.1", 8001) if demo else (settings["web"]["host"], int(settings["web"]["port"]))
    uvicorn.run(create_app(config_path, demo=demo, demo_video=demo_video), host=host, port=port, workers=1, reload=False, access_log=False, loop=WEB_LOOP, http=CameraHTTPProtocol, log_config=None, use_colors=False)


if __name__ == "__main__":
    main()
