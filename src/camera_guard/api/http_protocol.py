from uvicorn.protocols.http.h11_impl import H11Protocol


class CameraHTTPProtocol(H11Protocol):
    """Identify HTTPS-on-HTTP without logging request contents or repeated probes."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        app = self.app

        async def with_socket_peer(scope, receive, send):
            # Uvicorn's proxy middleware may rewrite the client in the ASGI scope.
            scope["camera_guard.socket_peer"] = scope["client"]
            await app(scope, receive, send)

        self.app = with_socket_peer
        self._first_data = True
        self._prefix = b""

    def data_received(self, data: bytes) -> None:
        if self._first_data:
            data = self._prefix + data
            # A TLS ClientHello can be split across TCP packets.
            if data[:1] == b"\x16" and len(data) < 3:
                self._prefix = data
                return
            self._first_data = False
            self._prefix = b""
            if self.scheme == "http" and data[:2] == b"\x16\x03":
                if not getattr(self.server_state, "https_mismatch_logged", False):
                    self.logger.warning("HTTPS/TLS received on HTTP port from %s. Use the http:// address printed at startup; repeated HTTPS probes will be rejected silently.", self.client)
                    self.server_state.https_mismatch_logged = True
                self.send_400_response("This port serves HTTP, not HTTPS. Use the http:// address printed at startup.")
                return
        super().data_received(data)
