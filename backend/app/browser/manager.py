"""An isolated browser with an explicit, DNS-pinned HTTP transport."""

import asyncio
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from urllib.parse import urljoin, urlsplit

import httpx
from playwright.async_api import Browser, Route, WebSocketRoute, async_playwright

from ..security import Scope, ScopeError, public_url, redact


class BrowserSession:
    def __init__(self, page, scope: Scope, client: httpx.AsyncClient, secrets: tuple[str, ...]):
        self.page = page
        self.scope = scope
        self.client = client
        self.secrets = secrets
        self.console: deque[dict] = deque(maxlen=40)
        self.network: deque[dict] = deque(maxlen=40)
        self.blocked: deque[dict] = deque(maxlen=20)
        self.document_status: dict[str, int] = {}
        self.write_target: str | None = None
        self.redirects: list[str] = []
        self.redirect_hops = 0
        self.sensitive = False
        self.events = 0
        self.requests = 0
        self.streamlit_connections = 0
        page.on("console", self._console)
        page.on("pageerror", lambda error: self._event(self.console, "exception", str(error)))
        page.on("crash", lambda _: self._event(self.console, "crash", "Browser page crashed"))
        page.on("response", self._response)
        page.on("requestfailed", self._failed)

    def _event(self, target: deque, kind: str, message: str, **fields):
        self.events += 1
        target.append(
            {"seq": self.events, "kind": kind, "message": redact(message, self.secrets), **fields}
        )

    def _console(self, message):
        if message.type == "error":
            self._event(self.console, "console", message.text)

    def _response(self, response):
        target = redact(public_url(response.url), self.secrets)
        status = response.status
        resource = response.request.resource_type
        if resource == "document" and response.request.is_navigation_request():
            self.document_status[target] = status
        if status >= 400:
            self._event(
                self.network, "http", f"HTTP {status}", url=target, status=status, resource=resource
            )

    def _failed(self, request):
        self._event(
            self.network,
            "request",
            request.failure or "Network failure",
            url=redact(public_url(request.url), self.secrets),
            resource=request.resource_type,
        )

    async def settle(self):
        while self.redirects:
            destination = self.redirects[-1]
            self.redirects.clear()
            await self.page.wait_for_url(
                lambda value, destination=destination: value == destination or bool(self.redirects),
                wait_until="domcontentloaded",
                timeout=4500,
            )

    async def streamlit_socket(self, route: WebSocketRoute):
        if (
            self.scope.allows_streamlit_socket(route.url)
            and self.scope.is_streamlit_page(self.page.url)
            and self.streamlit_connections < 12
        ):
            self.streamlit_connections += 1
            route.connect_to_server()
        else:
            await route.close()

    async def forward(self, route: Route):
        """Connect to a validated numeric address while retaining the TLS server name."""
        request = route.request
        self.requests += 1
        try:
            if self.requests > 350:
                raise ScopeError("Browser request budget exhausted")
            address = await self.scope.address(request.url)
            headers = await request.all_headers()
            if request.method == "OPTIONS":
                if (
                    not self.scope.allows(headers.get("origin", ""))
                    or headers.get("access-control-request-method") not in {"GET", "HEAD"}
                    or request.post_data_buffer
                ):
                    raise ScopeError("Only read-only CORS preflight is allowed")
            elif request.method not in {"GET", "HEAD"}:
                if request.method != "POST" or public_url(request.url) != self.write_target:
                    raise ScopeError("Request requires an approved form action")
                self.write_target = None
            upstream = httpx.URL(request.url).copy_with(host=address)
            parsed = urlsplit(request.url)
            for name in ("connection", "host", "proxy-authorization", "content-length"):
                headers.pop(name, None)
            headers["host"] = parsed.netloc
            async with self.client.stream(
                request.method,
                upstream,
                headers=headers,
                content=request.post_data_buffer,
                extensions={"sni_hostname": parsed.hostname},
            ) as response:
                location = response.headers.get("location")
                if response.is_redirect and location:
                    destination = str(httpx.URL(urljoin(request.url, location)))
                    if (
                        not self.scope.allows(destination)
                        or request.resource_type != "document"
                        or self.redirect_hops >= 5
                        or (request.method == "POST" and response.status_code in {307, 308})
                    ):
                        raise ScopeError("Redirect is disallowed by the browser policy")
                    # Playwright skips routing native redirects after the first request.
                    # A document refresh creates a fresh, independently routed navigation.
                    self.redirect_hops += 1
                    self.redirects.append(destination)
                    headers = {"content-type": "text/html", "refresh": f"0; url={destination}"}
                    cookies = response.headers.get_list("set-cookie")
                    if cookies:
                        headers["set-cookie"] = "\n".join(cookies)
                    await route.fulfill(
                        status=200, headers=headers, body="<title>Redirecting</title>"
                    )
                    return
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > 5_000_000:
                        raise ScopeError("Response exceeded the browser size limit")
                # Playwright joins normal repeated headers with a comma. Its
                # response fulfiller uses separate lines only for Set-Cookie.
                outgoing = {}
                for name, value in response.headers.multi_items():
                    if name in {
                        "content-length",
                        "content-encoding",
                        "transfer-encoding",
                        "connection",
                        "alt-svc",
                    }:
                        continue
                    separator = "\n" if name == "set-cookie" else ", "
                    outgoing[name] = (
                        outgoing[name] + separator + value if name in outgoing else value
                    )
                await route.fulfill(status=response.status_code, headers=outgoing, body=bytes(body))
        except (ScopeError, httpx.HTTPError, ValueError) as exc:
            message = str(exc) if isinstance(exc, ScopeError) else "Upstream connection failed"
            target = redact(public_url(request.url), self.secrets)
            self._event(self.blocked, "transport", message, url=target)
            await route.abort()


@asynccontextmanager
async def chromium(scope: Scope | None = None) -> AsyncIterator[Browser]:
    bypass = ["<-loopback>"]
    args = [
        "--disable-quic",
        "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        "--disable-background-networking",
    ]
    if scope and scope.streamlit_origin and scope.streamlit_address:
        _, host, port = scope.streamlit_origin
        bypass.append(f"ws://{host}:{port}")
        if host != scope.streamlit_address:
            args.append(f"--host-resolver-rules=MAP {host} {scope.streamlit_address}")

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            proxy={"server": "http://127.0.0.1:1", "bypass": ",".join(bypass)},
            args=args,
        )
        try:
            yield browser
        finally:
            await browser.close()


@asynccontextmanager
async def isolated(
    browser: Browser,
    scope: Scope,
    viewport: tuple[int, int],
    secrets: tuple[str, ...] = (),
) -> AsyncIterator[BrowserSession]:
    context = await browser.new_context(
        viewport={"width": viewport[0], "height": viewport[1]},
        service_workers="block",
        accept_downloads=False,
    )
    context.set_default_timeout(2500)
    context.set_default_navigation_timeout(7000)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(5),
            trust_env=False,
            follow_redirects=False,
            limits=httpx.Limits(max_keepalive_connections=0),
        ) as client:
            page = await context.new_page()
            session = BrowserSession(page, scope, client, secrets)
            await context.route("**/*", session.forward)
            await context.route_web_socket("**/*", session.streamlit_socket)
            page.on("dialog", lambda dialog: asyncio.create_task(dialog.dismiss()))
            page.on("popup", lambda popup: asyncio.create_task(popup.close()))
            yield session
    finally:
        await context.close()
