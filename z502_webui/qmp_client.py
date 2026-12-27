# SPDX-License-Identifier: GPL-2.0-or-later
"""Local QMP transport, following zf-qemu's short-lived connection model."""

import json
import socket
from threading import Lock


class QmpError(RuntimeError):
    """The local monitor could not complete a command."""


class QmpClient:
    def __init__(self, endpoint, timeout=2.0):
        self.endpoint = str(endpoint)
        self.timeout = timeout
        self.lock = Lock()
        self.address = None
        if self.endpoint.startswith("tcp:"):
            host, sep, port = self.endpoint[4:].partition(":")
            if not sep or host not in ("127.0.0.1", "localhost") or not (
                port.isascii() and port.isdecimal() and len(port) <= 5 and 0 < int(port) < 65536
            ):
                raise ValueError("TCP QMP endpoint must be tcp:127.0.0.1:PORT")
            self.address = ("127.0.0.1", int(port))

    def _connect(self):
        if self.address:
            return socket.create_connection(self.address, self.timeout)
        if not hasattr(socket, "AF_UNIX"):
            raise QmpError("Unix QMP sockets are unavailable on this host. Use a local TCP monitor.")
        connection = socket.socket(socket.AF_UNIX)
        try:
            connection.settimeout(self.timeout)
            connection.connect(self.endpoint)
        except OSError:
            connection.close()
            raise
        return connection

    @staticmethod
    def _read(stream):
        line = stream.readline(1024 * 1024 + 1)
        if not line:
            raise QmpError("QMP connection closed")
        if len(line) > 1024 * 1024:
            raise QmpError("QMP reply exceeds 1 MiB")
        try:
            reply = json.loads(line)
        except (UnicodeError, ValueError) as exc:
            raise QmpError("Invalid QMP JSON") from exc
        if not isinstance(reply, dict):
            raise QmpError("Invalid QMP reply")
        return reply

    def _request(self, connection, stream, command, arguments):
        request = {"execute": command}
        if arguments is not None:
            request["arguments"] = arguments
        connection.sendall(json.dumps(request).encode("utf-8") + b"\r\n")
        while True:
            reply = self._read(stream)
            if "event" in reply:
                continue
            if "return" in reply:
                return reply["return"]
            if "error" in reply:
                error = reply["error"]
                detail = error.get("desc", error) if isinstance(error, dict) else error
                raise QmpError(f"{command}: {detail}")
            raise QmpError(f"{command}: missing QMP result")

    def execute(self, command, arguments=None):
        try:
            with self.lock, self._connect() as connection, connection.makefile("rb") as stream:
                if "QMP" not in self._read(stream):
                    raise QmpError("QMP greeting missing")
                self._request(connection, stream, "qmp_capabilities", None)
                return self._request(connection, stream, command, arguments)
        except OSError as exc:
            raise QmpError(f"Local QMP connection failed: {exc}") from exc
