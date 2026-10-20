import httpx
import pytest

from camera_guard.notifications.telegram import Telegram, TelegramError


@pytest.mark.parametrize("photo", [False, True])
@pytest.mark.parametrize("status", [200, 429, 401, 503])
def test_text_and_photo_share_response_handling(monkeypatch, photo, status):
    requests = []

    def post(client, url, **kwargs):
        requests.append((url, kwargs))
        return httpx.Response(status, json={"ok": status == 200, "parameters": {"retry_after": 7}})

    monkeypatch.setattr(httpx.Client, "post", post)
    telegram = Telegram("fake-token", "fake-chat")

    def send():
        if photo:
            telegram.send(b"photo", "caption")
        else:
            telegram.send_text("offline")

    if status == 200:
        send()
    else:
        with pytest.raises(TelegramError) as error:
            send()
        assert error.value.retry == (status in (429, 503))
        assert error.value.auth == (status == 401)
        if status == 429:
            assert error.value.retry_after == 7
    url, data = requests[0]
    assert url.endswith("/sendPhoto" if photo else "/sendMessage")
    assert bool(data["files"]) == photo
    assert data["data"]["chat_id"] == "fake-chat"


def test_text_network_error_retries(monkeypatch):
    def post(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx.Client, "post", post)
    with pytest.raises(TelegramError) as error:
        Telegram("fake", "fake").send_text("offline")
    assert error.value.retry
