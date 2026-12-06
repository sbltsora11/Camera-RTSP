import asyncio
import logging
import os
import socket
import struct
import threading
import time

import httpx
import pytest
import uvicorn

from camera_guard.__main__ import WEB_LOOP
from camera_guard.api.http_protocol import CameraHTTPProtocol


def test_fragmented_tls_probe_is_identified_without_logging_request_contents():
    from types import SimpleNamespace
    from unittest.mock import Mock
    protocol = CameraHTTPProtocol.__new__(CameraHTTPProtocol)
    protocol._first_data, protocol._prefix = True, b""
    protocol.scheme = "http"
    protocol.server_state = SimpleNamespace()
    protocol.client = ("127.0.0.1", 12345)
    protocol.logger = Mock()
    protocol.send_400_response = Mock()
    protocol.data_received(b"\x16")
    assert protocol._prefix == b"\x16"
    protocol.send_400_response.assert_not_called()
    protocol.data_received(b"\x03\x01private-payload")
    protocol.send_400_response.assert_called_once()
    assert "private-payload" not in str(protocol.logger.mock_calls)
    assert protocol.server_state.https_mismatch_logged


@pytest.mark.skipif(os.name != "nt", reason="Windows web loop regression")
def test_windows_web_loop_handles_invalid_http_and_connection_resets(caplog):
    async def app(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        peer, client = scope["camera_guard.socket_peer"], scope["client"]
        await send({"type": "http.response.body", "body": f"{peer[0]} {client[0]}".encode()})

    config = uvicorn.Config(app, host="127.0.0.1", port=0, loop=WEB_LOOP,
                            lifespan="off", log_config=None, access_log=False, http=CameraHTTPProtocol,
                            proxy_headers=True, forwarded_allow_ips="127.0.0.1")
    factory = config.get_loop_factory()
    loop = factory()
    try:
        assert isinstance(loop, asyncio.SelectorEventLoop)
    finally:
        loop.close()
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    caplog.set_level(logging.WARNING)
    thread.start()
    try:
        deadline = time.monotonic() + 5
        while not server.started and thread.is_alive() and time.monotonic() < deadline:
            time.sleep(.01)
        assert server.started
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=2, trust_env=False) as client:
            assert client.get("/").text == "127.0.0.1 127.0.0.1"
            assert client.get("/", headers={"X-Forwarded-For": "192.0.2.10"}).text == "127.0.0.1 192.0.2.10"
            for _ in range(3):
                with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
                    connection.sendall(b"\x16")
                    connection.sendall(b"\x03\x01\x00\x05hello")
                    assert connection.recv(1024).startswith(b"HTTP/1.1 400")
            with socket.create_connection(("127.0.0.1", port), timeout=2) as connection:
                connection.sendall(b"BAD\x00 / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                assert connection.recv(1024).startswith(b"HTTP/1.1 400")
            for _ in range(10):
                connection = socket.create_connection(("127.0.0.1", port), timeout=2)
                connection.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
                connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("HH", 1, 0))
                connection.close()
            assert client.get("/").status_code == 200
        assert "Invalid HTTP request received" in caplog.text
        assert caplog.text.count("HTTPS/TLS received on HTTP port") == 1
    finally:
        server.should_exit = True
        thread.join(timeout=5)
        listener.close()
    assert not thread.is_alive()
    assert "_call_connection_lost" not in caplog.text
    assert "WinError 10054" not in caplog.text
