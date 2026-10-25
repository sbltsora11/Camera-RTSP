from __future__ import annotations

import os
from pathlib import Path

from camera_guard.config import load_env
from camera_guard.notifications.telegram import Telegram

load_env(Path.cwd() / ".env")
Telegram(os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_CHAT_ID", "")).test()
print("Telegram TEST sent")
