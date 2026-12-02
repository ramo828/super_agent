"""Public-address-only HTTP transport with DNS-pinned sockets and bounded responses."""
from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import ssl
import time
from urllib.parse import urlencode, urljoin, urlsplit


class SafeHTTPError(OSError):
    pass


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self.pinned_address = address

    def connect(self) -> None:
        if self._tunnel_host:
            raise ValueError("Proxies are not supported for pinned HTTP connections.")
        self.sock = socket.create_connection((self.pinned_address, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host: str, port: int, address: str, timeout: float):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self.pinned_address = address

    def connect(self) -> None:
        if self._tunnel_host:
            raise ValueError("Proxies are not supported for pinned HTTP connections.")
        sock = socket.create_connection((self.pinned_address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


class SafeHTTPResponse:
    def __init__(self, url: str, status: int, headers: dict[str, str], body: bytes):
        self.url = url
        self.status_code = status
        self.status = status
        self.headers = headers
        self.content = body
        self.encoding = self._charset(headers.get("Content-Type", ""))
        self.is_redirect = status in (301, 302, 303, 307, 308)

    @staticmethod
    def _charset(content_type: str) -> str:
        for segment in content_type.split(";")[1:]:
            key, separator, value = segment.strip().partition("=")
            if separator and key.strip().lower() == "charset":
                return value.strip().strip("\"'") or "utf-8"
        return "utf-8"

    @property
    def text(self) -> str:
        return self.content.decode(self.encoding, errors="replace")

    def iter_content(self, chunk_size: int):
        for offset in range(0, len(self.content), chunk_size):
            yield self.content[offset:offset + chunk_size]

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise SafeHTTPError(f"HTTP {self.status_code} for {self.url}")

    def close(self) -> None:
        return None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def resolve_public_url(url: str) -> tuple[object, str]:
    parsed = urlsplit(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only HTTP(S) URLs are supported.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing credentials are not allowed.")
    host = parsed.hostname.rstrip(".").lower()
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Local and internal hosts are not allowed.")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        addresses = [
            ipaddress.ip_address(result[4][0])
            for result in socket.getaddrinfo(
                host, parsed.port or (443 if parsed.scheme.lower() == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        ]
    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("Private, reserved, and local network addresses are not allowed.")
    return parsed, str(addresses[0])


def request(
    method: str,
    url: str,
    *,
    headers: dict | None = None,
    data=None,
    json_data=None,
    timeout: float = 25,
    max_bytes: int = 8_000_000,
    allow_redirects: bool = True,
    max_redirects: int = 3,
) -> SafeHTTPResponse:
    if not 1 <= int(max_bytes):
        raise ValueError("max_bytes must be positive.")
    method = (method or "GET").upper()
    request_headers = {str(key): str(value) for key, value in (headers or {}).items()}
    if any(key.lower() == "host" for key in request_headers):
        raise ValueError("The Host header is controlled by the safe HTTP transport.")
    body = None
    if json_data is not None:
        body = json.dumps(json_data, ensure_ascii=False).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    elif isinstance(data, dict):
        body = urlencode(data).encode("ascii")
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif data is not None:
        body = data.encode("utf-8") if isinstance(data, str) else bytes(data)
    request_headers.setdefault("Accept-Encoding", "identity")
    request_headers.setdefault("Connection", "close")
    deadline = time.monotonic() + max(0.1, float(timeout))
    current = url

    for redirect_number in range(max_redirects + 1):
        parsed, address = resolve_public_url(current)
        secure = parsed.scheme.lower() == "https"
        port = parsed.port or (443 if secure else 80)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("HTTP request exceeded its total time limit.")
        connection_type = _PinnedHTTPSConnection if secure else _PinnedHTTPConnection
        connection = connection_type(parsed.hostname, port, address, remaining)
        host_header = parsed.hostname
        if parsed.port and parsed.port != (443 if secure else 80):
            host_header = f"{host_header}:{parsed.port}"
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        try:
            connection.request(
                method, path, body=body,
                headers={**request_headers, "Host": host_header},
            )
            response = connection.getresponse()
            response_headers = {key.title(): value for key, value in response.getheaders()}
            if response.status in (301, 302, 303, 307, 308):
                location = response_headers.get("Location")
                response.read(1024)
                if not allow_redirects:
                    return SafeHTTPResponse(current, response.status, response_headers, b"")
                if not location or redirect_number >= max_redirects:
                    raise ValueError("Missing or excessive HTTP redirects.")
                next_url = urljoin(current, location)
                next_parsed = urlsplit(next_url)
                current_origin = (
                    parsed.scheme.lower(), parsed.hostname, parsed.port or port,
                )
                next_origin = (
                    next_parsed.scheme.lower(), next_parsed.hostname,
                    next_parsed.port or (443 if next_parsed.scheme.lower() == "https" else 80),
                )
                if next_origin != current_origin:
                    request_headers = {
                        key: value for key, value in request_headers.items()
                        if key.lower() in {"accept", "accept-encoding", "user-agent"}
                    }
                    method, body = "GET", None
                current = next_url
                if response.status == 303 and method != "HEAD":
                    method, body = "GET", None
                continue
            encoding = response_headers.get("Content-Encoding", "").strip().lower()
            if encoding not in ("", "identity"):
                raise ValueError(f"Unsupported content encoding: {encoding}")
            declared_length = response_headers.get("Content-Length")
            if declared_length and int(declared_length) > max_bytes:
                raise ValueError("HTTP response exceeds the configured byte limit.")
            content = bytearray()
            while len(content) <= max_bytes:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("HTTP response exceeded its total time limit.")
                if connection.sock:
                    connection.sock.settimeout(remaining)
                chunk = response.read(min(32 * 1024, max_bytes + 1 - len(content)))
                if not chunk:
                    break
                content.extend(chunk)
            if len(content) > max_bytes:
                raise ValueError("HTTP response exceeds the configured byte limit.")
            return SafeHTTPResponse(current, response.status, response_headers, bytes(content))
        finally:
            connection.close()
    raise ValueError("Too many HTTP redirects.")


def get(url: str, **kwargs) -> SafeHTTPResponse:
    return request("GET", url, **kwargs)
