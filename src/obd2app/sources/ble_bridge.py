"""Byte pipe from a local TCP socket to a BLE (or test) link.

python-OBD already speaks ``socket://``. This bridge is the other end.
"""

from __future__ import annotations

import contextlib
import socket
import threading
from collections.abc import Callable


class ByteLink:
    """Sync byte sink. ``set_on_notify`` receives bytes from the adapter."""

    def set_on_notify(self, callback: Callable[[bytes], None]) -> None:
        del callback

    def write(self, data: bytes) -> None:
        del data

    def close(self) -> None:
        return None


class SocketBridge:
    def __init__(self, link: ByteLink) -> None:
        self._link = link
        self._conn: socket.socket | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        server.settimeout(0.2)
        self._server = server
        self.port = int(server.getsockname()[1])
        self.url = f"socket://127.0.0.1:{self.port}"
        link.set_on_notify(self._on_notify)
        self._thread = threading.Thread(target=self._serve, name="ble-bridge", daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _addr = self._server.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            conn.settimeout(0.2)
            with self._lock:
                self._conn = conn
            self._read(conn)

    def _read(self, conn: socket.socket) -> None:
        while not self._stop.is_set():
            try:
                data = conn.recv(1024)
            except TimeoutError:
                continue
            except OSError:
                return
            if not data:
                return
            self._link.write(data)

    def _on_notify(self, data: bytes) -> None:
        with self._lock:
            conn = self._conn
        if conn is None:
            return
        try:
            conn.sendall(data)
        except OSError:
            return

    def close(self) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self._server.close()
        with self._lock:
            conn = self._conn
            self._conn = None
        if conn is not None:
            with contextlib.suppress(OSError):
                conn.close()
        self._link.close()
        self._thread.join(timeout=1)
