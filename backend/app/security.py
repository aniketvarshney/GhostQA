"""Exact-origin authorization and DNS resolution for browser transport."""

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass, replace
from urllib.parse import SplitResult, urlsplit, urlunsplit

from .config import WORKSHOP_DEMO_URL, Settings


class ScopeError(ValueError):
    pass


def public_url(url: str) -> str:
    """Omit URL components likely to carry credentials or session identifiers."""
    parsed = urlsplit(url)
    return urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], parsed.path, "", ""))


def parse_url(url: str) -> SplitResult:
    if any(ord(char) <= 32 for char in url) or "\\" in url:
        raise ScopeError("Invalid URL")
    try:
        parsed = urlsplit(url)
        _ = parsed.port
    except ValueError:
        raise ScopeError("Invalid URL") from None
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or not re.fullmatch(r"[A-Za-z0-9.:-]+", parsed.hostname)
    ):
        raise ScopeError("Use an HTTP(S) URL without embedded credentials")
    return parsed


def origin(parsed: SplitResult) -> tuple[str, str, int]:
    assert parsed.hostname is not None
    return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)


WORKSHOP_DEMO_ORIGIN = origin(parse_url(WORKSHOP_DEMO_URL))


@dataclass(frozen=True)
class Scope:
    origins: frozenset[tuple[str, str, int]]
    dev_loopback: bool
    streamlit_origin: tuple[str, str, int] | None = None
    streamlit_address: str | None = None
    allow_workshop_loopback: bool = False

    @classmethod
    async def create(cls, url: str, extra: list[str], settings: Settings) -> "Scope":
        primary = parse_url(url)
        if primary.query or primary.fragment:
            raise ScopeError("Provide a starting URL without a query or fragment")
        additional = [parse_url(value) for value in extra]
        if any(item.path not in ("", "/") or item.query or item.fragment for item in additional):
            raise ScopeError("Additional scope entries must be exact origins")
        origins = frozenset(origin(item) for item in [primary, *additional])
        if settings.demo_only and origins != {WORKSHOP_DEMO_ORIGIN}:
            raise ScopeError("This deployment only allows the Workshop demo origin")
        if any(host not in settings.allowed_hosts for _, host, _ in origins):
            raise ScopeError("Target host is outside the server allowlist")
        streamlit = None
        if (
            settings.dev_loopback
            and any(
                value.rstrip("/") == f"http://{primary.hostname}:{primary.port}"
                for value in settings.dev_streamlit_origins
            )
            and primary.scheme == "http"
            and primary.hostname
            in {
                "127.0.0.1",
                "host.docker.internal",
            }
            and primary.port is not None
        ):
            streamlit = origin(primary)
        scope = cls(
            origins,
            settings.dev_loopback,
            streamlit,
            allow_workshop_loopback=settings.allow_workshop_loopback,
        )
        starting_address = await scope.address(primary.geturl())
        if streamlit:
            scope = replace(scope, streamlit_address=starting_address)
        for item in additional:
            await scope.address(item.geturl())
        return scope

    def is_streamlit_page(self, url: str) -> bool:
        try:
            return origin(parse_url(url)) == self.streamlit_origin
        except ScopeError:
            return False

    def allows_streamlit_socket(self, url: str) -> bool:
        if self.streamlit_origin is None or not url.startswith("ws://"):
            return False
        try:
            parsed = parse_url("http://" + url[5:])
        except ScopeError:
            return False
        return (
            origin(parsed) == self.streamlit_origin
            and parsed.path == "/_stcore/stream"
            and not parsed.fragment
        )

    def allows(self, url: str) -> bool:
        try:
            return origin(parse_url(url)) in self.origins
        except ScopeError:
            return False

    async def address(self, url: str) -> str:
        parsed = parse_url(url)
        scheme, host, port = origin(parsed)
        target = (scheme, host, port)
        if target not in self.origins:
            raise ScopeError("Origin is outside the approved scope")
        if target == self.streamlit_origin and self.streamlit_address:
            return self.streamlit_address
        docker_host = target == self.streamlit_origin and host == "host.docker.internal"
        family = socket.AF_INET if docker_host else socket.AF_UNSPEC
        try:
            records = await asyncio.wait_for(
                asyncio.get_running_loop().getaddrinfo(
                    host, port, family=family, type=socket.SOCK_STREAM
                ),
                3,
            )
        except (OSError, TimeoutError):
            raise ScopeError("Target could not be resolved") from None

        addresses = [ipaddress.ip_address(record[4][0]) for record in records]
        for address in addresses:
            if (self.allow_workshop_loopback and target == WORKSHOP_DEMO_ORIGIN) or (
                self.dev_loopback and host in {"localhost", "127.0.0.1", "::1"}
            ):
                allowed = address.is_loopback
            elif docker_host:
                allowed = (
                    address.version == 4
                    and address.is_private
                    and not (address.is_loopback or address.is_link_local or address.is_unspecified)
                )
            else:
                allowed = address.is_global and not address.is_multicast
            if not allowed:
                raise ScopeError("Target resolves to a disallowed network address")
        return str(addresses[0])


CONSEQUENTIAL = re.compile(
    r"\b(buy|purchase|pay|payment|checkout|delete|destroy|transfer|send|publish|invite|"
    r"remove|subscribe|register|confirm|submit|save|order|checkout|cancel)\b",
    re.IGNORECASE,
)


def redact(text: str, secrets: tuple[str, ...] = (), limit: int = 360) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", text)
    text = re.sub(
        r"(?i)(bearer\s+|(?:password|token|secret|api[_-]?key)\s*[=:]\s*)\S+", r"\1[redacted]", text
    )
    return " ".join(text.split())[:limit]
