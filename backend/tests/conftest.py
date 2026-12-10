import asyncio
import socket

import pytest
import uvicorn
from fastapi import Request, WebSocket
from fastapi.responses import HTMLResponse, Response

from benchmarks.demo import app


@pytest.fixture
async def demo():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    async with asyncio.timeout(5):
        while not server.started:  # noqa: ASYNC110
            await asyncio.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        await task
        sock.close()


@app.websocket("/_stcore/stream")
async def streamlit_test_socket(websocket: WebSocket):
    await websocket.accept()
    if await websocket.receive_text() == "ping":
        await websocket.send_text("pong")
    await websocket.close()


@app.get("/__test__/headers")
async def repeated_headers():
    response = HTMLResponse("<title>Repeated headers</title><p>Browser reached the document</p>")
    response.headers.append("server-timing", "edge;dur=1")
    response.headers.append("server-timing", "origin;dur=2")
    response.set_cookie("first", "one")
    response.set_cookie("second", "two")
    return response


@app.get("/__test__/dropdown")
async def dropdown():
    return HTMLResponse(
        '<select aria-label="Delivery"><option>Standard</option><option>Express</option></select>'
    )


@app.api_route("/__test__/catalog", methods=["GET", "OPTIONS", "PUT"])
async def cross_origin_catalog(request: Request):
    headers = {
        "access-control-allow-origin": request.headers.get("origin", ""),
        "access-control-allow-methods": "GET, PUT",
        "access-control-allow-headers": "x-catalog-test",
    }
    body = {"GET": "catalog", "OPTIONS": "", "PUT": "unexpected write"}[request.method]
    return Response(body, headers=headers)
