from __future__ import annotations

import io
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw


class TelegramError(Exception):
    def __init__(self, message: str, *, retry: bool = False, retry_after: float = 0, auth: bool = False):
        super().__init__(message)
        self.retry, self.retry_after, self.auth = retry, retry_after, auth


class Telegram:
    def __init__(self, token: str, chat_id: str):
        self.token, self.chat_id = token, chat_id
        self.last_test = 0.0

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def send(self, photo: bytes, caption: str) -> None:
        self._send("sendPhoto", {"chat_id": self.chat_id, "caption": caption}, {"photo": ("alert.jpg", photo, "image/jpeg")})

    def send_text(self, text: str) -> None:
        self._send("sendMessage", {"chat_id": self.chat_id, "text": text})

    def _send(self, method: str, data: dict, files: dict | None = None) -> None:
        if not self.configured:
            raise TelegramError("Telegram chưa được cấu hình", auth=True)
        try:
            with httpx.Client(timeout=httpx.Timeout(15, connect=5)) as client:
                response = client.post(f"https://api.telegram.org/bot{self.token}/{method}", data=data, files=files)
        except httpx.RequestError as exc:
            raise TelegramError("Lỗi kết nối Telegram", retry=True) from exc
        if response.status_code == 429:
            try:
                delay = float(response.json().get("parameters", {}).get("retry_after", 30))
            except (ValueError, TypeError):
                delay = 30
            raise TelegramError("Telegram giới hạn tần suất", retry=True, retry_after=delay)
        if response.status_code in (401, 403):
            raise TelegramError("Bot token hoặc quyền truy cập chat không hợp lệ", auth=True)
        if response.status_code >= 500:
            raise TelegramError("Telegram tạm thời lỗi", retry=True)
        if not response.is_success:
            raise TelegramError(f"Telegram trả mã {response.status_code}")
        try:
            if not response.json().get("ok"):
                raise TelegramError("Telegram không xác nhận gửi")
        except ValueError as exc:
            raise TelegramError("Phản hồi Telegram không hợp lệ") from exc

    def test(self) -> None:
        now = time.monotonic()
        if now - self.last_test < 30:
            raise TelegramError("Chờ 30 giây giữa hai lần gửi thử")
        self.last_test = now
        image = Image.new("RGB", (640, 360), "#e8f3ed")
        draw = ImageDraw.Draw(image)
        draw.rectangle((20, 20, 620, 340), outline="#176c45", width=4)
        draw.text((255, 155), "TEST", fill="#176c45")
        output = io.BytesIO()
        image.save(output, format="JPEG", quality=85)
        self.send(output.getvalue(), "Camera Guard — TEST")
