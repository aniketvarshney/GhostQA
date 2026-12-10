"""Local Workshop demo with ordinary product QA scenarios."""

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

app = FastAPI(title="Workshop sample application")
SCENARIOS = [
    ("guide", "Guides", '<a href="/missing">Open the setup guide</a>'),
    ("total", "Estimate", '<p>Two items at $12 each.</p><output data-testid="total">$20</output>'),
    (
        "preview",
        "Preview",
        '<button id="preview" onclick="preview()">Preview sample</button>'
        '<script>function preview(){throw new Error("Sample renderer failed")}</script>',
    ),
    ("catalog", "Catalog", "<button onclick=\"fetch('/demo-api/catalog')\">Load catalog</button>"),
    ("image", "Gallery", '<img src="/demo-api/cover" alt="Workshop cover" width="150">'),
    (
        "board",
        "Whiteboard",
        '<div style="width:900px;background:#dde8ff">Workshop whiteboard</div>',
    ),
    ("wizard", "Setup wizard", '<a href="/wizard-next">Continue setup</a>'),
    (
        "quantity",
        "Quantity",
        "<p>Quantity must be at least 1.</p>"
        '<input aria-label="Quantity" type="number" min="0" value="0">',
    ),
    (
        "layout",
        "Toolbar",
        '<div style="position:relative;height:45px"><button>Previous week</button>'
        '<button style="position:absolute;left:28px;top:0">Next week</button></div>',
    ),
    ("help", "Help", '<a href="/faq">Browse FAQ</a>'),
    ("faq", "FAQ", "<p>Documentation is available for Workshop.</p>"),
    (
        "search",
        "Search",
        '<input id="query" aria-label="Search" type="search">'
        "<button onclick=\"document.getElementById('results').textContent='No matching items'\">"
        'Search</button><p id="results" role="status"></p>',
    ),
    (
        "discount",
        "Discount",
        '<p>One $20 item with 10% off.</p><output data-testid="discount">$18</output>',
    ),
    (
        "warning",
        "Notification",
        '<p role="alert">Workspace setup is optional.</p>'
        '<script>console.warn("Optional profile is incomplete")</script>',
    ),
    (
        "form",
        "Profile form",
        '<form action="/form" method="post">'
        '<label>Email <input type="email" name="email" required></label><button>Save profile</button></form>',
    ),
    (
        "tabs",
        "Tabs",
        "<button onclick=\"document.querySelector('#details').hidden=false\">"
        'Show details</button><p hidden id="details">Workshop details</p>',
    ),
    (
        "login",
        "Sandbox sign in",
        '<form action="/login" method="post">'
        '<label>Email <input type="email" name="email" required></label>'
        '<label>Password <input type="password" name="password" required></label>'
        "<button>Sign in</button></form>",
    ),
    ("empty", "Empty state", "<p>No recent projects. Start a project to see it here.</p>"),
    (
        "stock",
        "Stock",
        "<button onclick=\"fetch('/demo-api/stock').then(r=>{"
        "if(r.status===404)document.querySelector('#stock').textContent='No stock yet'})\">"
        'Check stock</button><p id="stock" role="status"></p>',
    ),
    (
        "filters",
        "Filters",
        "<label>Category <select><option>All</option>"
        "<option>Notebooks</option></select></label><button disabled>Clear filters</button>",
    ),
]


def document(title: str, content: str) -> str:
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} · Workshop</title><style>
*{{box-sizing:border-box}}body{{margin:0;background:#f5f7fb;color:#202946;
font:16px system-ui,sans-serif}}header{{background:#263254;color:white;padding:22px 6vw}}
header a{{color:white;font-weight:bold;text-decoration:none}}main{{max-width:930px;
margin:42px auto;padding:0 24px}}section{{background:white;padding:26px;border-radius:12px}}
nav{{display:grid;grid-template-columns:repeat(auto-fit,minmax(155px,1fr));gap:12px}}
nav a{{background:#eef2ff;padding:13px;border-radius:7px}}a{{color:#3848a0}}
button,input,select{{font:inherit;padding:8px;margin:4px}}form{{display:grid;justify-items:start}}
</style><header><a href="/">Workshop</a></header><main>
<h1>{title}</h1><section>{content}</section></main></html>"""


@app.get("/", response_class=HTMLResponse)
async def home():
    links = "".join(f'<a href="/{path}">{title}</a>' for path, title, _ in SCENARIOS)
    return document(
        "Workshop workspace", f"<p>Explore the application tools.</p><nav>{links}</nav>"
    )


@app.get("/demo-api/{item}")
async def data(item: str):
    return JSONResponse({"catalog": []}, 503 if item == "catalog" else 404)


@app.get("/wizard-next")
async def wizard():
    return RedirectResponse("/missing", status_code=302)


@app.get("/{page}", response_class=HTMLResponse)
async def feature(page: str, request: Request):
    if page == "account":
        if request.cookies.get("workshop-session") != "sandbox":
            return RedirectResponse("/login", status_code=302)
        return document("Sandbox account", '<a href="/logout">Sign out</a>')
    if page == "logout":
        result = RedirectResponse("/login", status_code=302)
        result.delete_cookie("workshop-session")
        return result
    for path, title, content in SCENARIOS:
        if path == page:
            return document(title, content)
    return HTMLResponse(document("Page unavailable", "<p>Page could not be loaded.</p>"), 404)


@app.post("/{page}")
async def submit(page: str, request: Request):
    if page == "form":
        return HTMLResponse(document("Profile saved", "<p>Sandbox profile saved.</p>"))
    if page != "login":
        return Response(status_code=404)
    body = (await request.body()).decode()
    if "email=student%40example.test&password=workshop-test" != body:
        return HTMLResponse(
            document("Sign in failed", '<p role="alert">Invalid credentials.</p>'), 401
        )
    result = RedirectResponse("/account", status_code=303)
    result.set_cookie("workshop-session", "sandbox", httponly=True, samesite="lax")
    return result


def benchmark_document(title: str, content: str) -> str:
    return document(title, content).replace('<a href="/">Workshop</a>', "<span>Workshop</span>")


@app.get("/case/{page}", response_class=HTMLResponse)
async def case(page: str):
    for path, title, content in SCENARIOS:
        if path == page:
            if page == "guide" and getattr(app.state, "fixed_guide", False):
                content = content.replace('href="/missing"', 'href="/faq"')
            for target in ("missing", "faq", "wizard-next"):
                content = content.replace(f'href="/{target}"', f'href="/case-end/{target}"')
            return benchmark_document(title, content)
    return HTMLResponse(benchmark_document("Case unavailable", ""), 404)


@app.get("/case-end/{page}", response_class=HTMLResponse)
async def case_end(page: str):
    if page == "wizard-next":
        return RedirectResponse("/case-end/missing", status_code=302)
    if page == "faq":
        return HTMLResponse(
            benchmark_document("FAQ", "<p>Workshop documentation is available.</p>")
        )
    return HTMLResponse(
        benchmark_document("Page unavailable", "<p>Page could not be loaded.</p>"), 404
    )
