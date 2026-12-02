"""HTTP client abstraction using Python's standard library with security hardening."""

from collections.abc import Callable
from http.client import HTTPMessage
import ipaddress
import socket
from typing import Protocol
import urllib.error
from urllib.parse import urlparse
import urllib.request

DEFAULT_MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB
DEFAULT_MAX_REDIRECTS = 5

_LOCAL_HOST_SUFFIXES = (".localhost", ".local", ".internal")


class HttpError(RuntimeError):
    """Raised when an HTTP request fails, is blocked by policy, or exceeds limits."""


class HttpFetcher(Protocol):
    """Protocol for retrieving text payloads over HTTP/HTTPS."""

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        """Fetch URL content decoded as UTF-8 text."""
        ...


def _is_global_public_ip(raw_ip: str) -> bool:
    clean_ip = raw_ip.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(clean_ip)
    except ValueError:
        return False
    return addr.is_global and not addr.is_multicast


def validate_public_https_url(url: str, *, resolve_dns: bool = True) -> None:
    """Validate that a URL uses public HTTPS and does not target local/private hosts."""
    try:
        parsed = urlparse(url)
    except ValueError as exc:
        raise HttpError(f"URL inválida: {url}") from exc

    if parsed.scheme.casefold() != "https":
        raise HttpError(f"Esquema não permitido (somente HTTPS): {url}")

    if parsed.username is not None or parsed.password is not None:
        raise HttpError(f"URL com credenciais embutidas não é permitida: {url}")

    hostname = (parsed.hostname or "").strip().rstrip(".").casefold()
    if not hostname:
        raise HttpError(f"URL sem host válido: {url}")

    if hostname == "localhost" or hostname.endswith(_LOCAL_HOST_SUFFIXES):
        raise HttpError(f"Host local/interno bloqueado por segurança: {hostname}")

    try:
        ipaddress.ip_address(hostname)
        is_ip_literal = True
    except ValueError:
        is_ip_literal = False

    if is_ip_literal:
        if not _is_global_public_ip(hostname):
            raise HttpError(f"Endereço IP privado/reservado bloqueado: {hostname}")
        return

    if not resolve_dns:
        return

    port = parsed.port or 443
    try:
        addr_infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise HttpError(f"Falha ao resolver DNS de {hostname}: {exc}") from exc

    if not addr_infos:
        raise HttpError(f"Nenhum endereço IP resolvido para {hostname}")

    for info in addr_infos:
        sockaddr = info[4]
        resolved_ip = str(sockaddr[0])
        if not _is_global_public_ip(resolved_ip):
            raise HttpError(
                f"Redirecionamento ou host resolve para IP privado/reservado ({hostname} -> {resolved_ip})"
            )


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Redirect handler enforcing public-HTTPS targets and max redirect hops."""

    def __init__(self, *, max_redirects: int = DEFAULT_MAX_REDIRECTS) -> None:
        super().__init__()
        self._max_redirects = max_redirects
        self._redirect_count = 0

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: HTTPMessage,
        newurl: str,
    ) -> urllib.request.Request | None:
        self._redirect_count += 1
        if self._redirect_count > self._max_redirects:
            raise HttpError(
                f"Limite de {self._max_redirects} redirecionamentos excedido ao acessar {newurl}"
            )
        validate_public_https_url(newurl, resolve_dns=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)  # type: ignore[arg-type]


class UrllibHttpFetcher:
    """Standard-library HTTP fetcher with HTTPS/SSRF validation and size limits."""

    def __init__(
        self,
        user_agent: str = (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36"
        ),
        *,
        max_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        max_redirects: int = DEFAULT_MAX_REDIRECTS,
        opener_factory: Callable[[], urllib.request.OpenerDirector] | None = None,
    ) -> None:
        self._user_agent = user_agent
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects
        self._opener_factory = opener_factory

    def _create_opener(self) -> urllib.request.OpenerDirector:
        if self._opener_factory is not None:
            return self._opener_factory()
        return urllib.request.build_opener(
            _SafeRedirectHandler(max_redirects=self._max_redirects)
        )

    def get_text(self, url: str, timeout: float = 10.0) -> str:
        """Fetch URL content as UTF-8 text or raise HttpError with context."""
        validate_public_https_url(url, resolve_dns=True)
        request = urllib.request.Request(
            url,
            headers={
                "User-Agent": self._user_agent,
                "Accept": "application/json, application/xml, text/html;q=0.9, */*;q=0.8",
                "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7",
            },
        )
        opener = self._create_opener()
        try:
            with opener.open(request, timeout=timeout) as response:
                raw_bytes: bytes = response.read(self._max_bytes + 1)
        except HttpError:
            raise
        except urllib.error.HTTPError as exc:
            raise HttpError(f"HTTP {exc.code} ao acessar {url}: {exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise HttpError(f"Erro de rede ao acessar {url}: {exc.reason}") from exc
        except TimeoutError as exc:
            raise HttpError(f"Tempo esgotado ({timeout}s) ao acessar {url}") from exc
        except OSError as exc:
            raise HttpError(f"Falha de I/O ao acessar {url}: {exc}") from exc

        if len(raw_bytes) > self._max_bytes:
            raise HttpError(
                f"Resposta excedeu o limite de {self._max_bytes} bytes ao acessar {url}"
            )

        return raw_bytes.decode("utf-8", errors="replace")
