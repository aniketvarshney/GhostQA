"""Observable browser findings and their deterministic oracles."""

from urllib.parse import urlsplit

from ..schemas import RunRequest
from ..security import public_url, redact

LAYOUT = """() => {
    const root = document.documentElement;
    const controls = [...document.querySelectorAll('a[href],button,input,select,textarea')]
        .slice(0, 80).map(e => ({e, r: e.getBoundingClientRect()}))
        .filter(({e,r}) => r.width > 2 && r.height > 2 &&
            getComputedStyle(e).visibility === 'visible');
    const imageFailures = [...document.images].filter(img =>
        img.complete && img.naturalWidth === 0 && img.getClientRects().length)
        .map(img => img.getAttribute('src') || '').slice(0, 8);
    const overlaps = [];
    for (const [index, a] of controls.entries()) {
        for (const b of controls.slice(index + 1)) {
            const x = (Math.max(a.r.left,b.r.left) + Math.min(a.r.right,b.r.right)) / 2;
            const y = (Math.max(a.r.top,b.r.top) + Math.min(a.r.bottom,b.r.bottom)) / 2;
            if (Math.min(a.r.right,b.r.right)-Math.max(a.r.left,b.r.left) > 8 &&
                Math.min(a.r.bottom,b.r.bottom)-Math.max(a.r.top,b.r.top) > 8 &&
                x >= 0 && x < innerWidth && y >= 0 && y < innerHeight &&
                !a.e.contains(b.e) && !b.e.contains(a.e)) {
                overlaps.push([a.e.innerText || a.e.id, b.e.innerText || b.e.id]);
            }
        }
    }
    return {
        overflow: Math.max(0, root.scrollWidth - root.clientWidth),
        images: imageFailures,
        overlaps: overlaps.slice(0, 8).map(pair => pair.map(item => item.slice(0, 70))),
        outOfBounds: controls.filter(({r}) => r.left < -4 || r.right > innerWidth + 4).length,
        clipped: controls.filter(({e}) => e.clientWidth > 0 &&
            e.scrollWidth > e.clientWidth + 4 &&
            ['hidden','clip'].includes(getComputedStyle(e).overflowX)).length
    };
}"""


async def layout(page):
    return await page.evaluate(LAYOUT)


async def inspect(session, request: RunRequest, since: int, linked: bool) -> list[dict]:
    page = session.page
    url = redact(public_url(page.url), session.secrets)
    path = urlsplit(url).path
    findings: list[dict] = []

    def add(code, category, key, expected, actual, oracle, **args):
        findings.append(
            {
                "code": code,
                "category": category,
                "key": key,
                "page": url,
                "expected": expected,
                "actual": actual,
                "oracle": oracle,
                **args,
            }
        )

    status = session.document_status.get(url, 0)
    if (
        "functional" in request.categories
        and status >= 400
        and (linked or status not in {401, 403})
    ):
        add(
            "navigation",
            "functional",
            "document",
            "Advertised page loads successfully",
            f"Document returned HTTP {status}",
            "advertised link" if linked else "",
            status=status,
        )
    if "errors" in request.categories:
        for event in session.console:
            if event["seq"] > since and event["kind"] in {"exception", "crash"}:
                add(
                    "runtime",
                    "errors",
                    event["message"],
                    "Normal use does not throw",
                    event["message"],
                    "uncaught browser exception",
                )
        for event in session.network:
            if (
                event["seq"] > since
                and event.get("status", 0) >= 500
                and event["resource"]
                in {
                    "fetch",
                    "xhr",
                }
            ):
                add(
                    "api",
                    "errors",
                    event["url"],
                    "Application request avoids server errors",
                    f"{event['message']} from {event['url']}",
                    "HTTP 5xx from application request",
                )
    if "responsive" in request.categories:
        metrics = await layout(page)
        for image in metrics["images"]:
            image = redact(image.split("?", 1)[0], session.secrets, 150)
            add(
                "image",
                "responsive",
                image,
                "Visible image loads",
                f"Image failed to load ({image})",
                "visible image with zero natural width",
            )
        if metrics["overflow"] > 4:
            add(
                "overflow",
                "responsive",
                "document",
                "Content fits the viewport",
                f"Document overflows horizontally by {metrics['overflow']} px",
                "",
            )
        for kind, actual in [
            ("overlap", f"{len(metrics['overlaps'])} overlapping interactive pairs"),
            ("clipping", f"{metrics['clipped']} clipped controls"),
            ("bounds", f"{metrics['outOfBounds']} controls extend beyond the viewport"),
        ]:
            count = (
                len(metrics["overlaps"])
                if kind == "overlap"
                else metrics["clipped" if kind == "clipping" else "outOfBounds"]
            )
            if count:
                add(kind, "responsive", "controls", "Controls can be reached and read", actual, "")
    for contract in request.contracts:
        if path == contract.path:
            target = page.get_by_test_id(contract.test_id)
            if await target.count() == 1 and await target.is_visible():
                actual = redact(await target.inner_text(), session.secrets)
                if actual != contract.expected_text:
                    add(
                        "contract",
                        "functional",
                        contract.test_id,
                        contract.expected_text,
                        actual,
                        "explicit user contract",
                        test_id=contract.test_id,
                    )
    return findings[:12]
