"""Security tests for UrllibHttpFetcher and URL/SSRF validation."""

import io
import socket

import pytest

from udemy_finder.http_client import HttpError, UrllibHttpFetcher, validate_public_https_url


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._stream = io.BytesIO(payload)

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def open(self, request: object, timeout: float = 10.0) -> _FakeResponse:
        del request, timeout
        return _FakeResponse(self._payload)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://www.udemy.com/course/python/",
        "file:///C:/Windows/System32/drivers/etc/hosts",
        "https://localhost/feed/",
        "https://api.localhost/feed/",
        "https://printer.local/feed/",
        "https://metadata.internal/latest",
        "https://127.0.0.1/feed/",
        "https://10.0.0.1/feed/",
        "https://169.254.169.254/latest/meta-data/",
        "https://user:pass@cdn.real.discount/api/courses",
    ],
)
def test_validate_public_https_url_blocks_unsafe_targets(bad_url: str) -> None:
    with pytest.raises(HttpError):
        validate_public_https_url(bad_url, resolve_dns=False)


def test_validate_public_https_url_blocks_private_dns_resolution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_getaddrinfo(
        host: str,
        port: object,
        type: int = 0,
    ) -> list[tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple[str, int]]]:
        del host, port, type
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("127.0.0.1", 443),
            )
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    with pytest.raises(HttpError, match="privado/reservado"):
        validate_public_https_url("https://evil.example.com/feed/", resolve_dns=True)


def test_urllib_fetcher_rejects_oversized_responses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_getaddrinfo(
        host: str,
        port: object,
        type: int = 0,
    ) -> list[tuple[socket.AddressFamily, socket.SocketKind, int, str, tuple[str, int]]]:
        del host, port, type
        return [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("93.184.216.34", 443),
            )
        ]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)

    fetcher = UrllibHttpFetcher(
        max_bytes=16,
        opener_factory=lambda: _FakeOpener(b"A" * 32),  # type: ignore[arg-type, return-value]
    )
    with pytest.raises(HttpError, match="limite de 16 bytes"):
        fetcher.get_text("https://example.com/feed/")

    ok_fetcher = UrllibHttpFetcher(
        max_bytes=32,
        opener_factory=lambda: _FakeOpener(b"ok-payload"),  # type: ignore[arg-type, return-value]
    )
    assert ok_fetcher.get_text("https://example.com/feed/") == "ok-payload"
