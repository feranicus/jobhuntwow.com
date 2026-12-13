"""THE LIVE BROWSER, ON JOBHW.ORG (2026-12-11): "NoVNC Live Browser" opens a new tab at /novnc/
that shows the autopilot's Chromium on the staging twin - no ssh, no tunnel, no port on the internet.

    his browser --HTTPS + WSS--> jobhw.org /novnc/*  --DigitalOcean VPC (private)-->  twin :9090 (noVNC)

* Only a SIGNED-IN autopilot account (autopilot.USERS) gets through; everyone else 401/403. The
  twin publishes noVNC on 127.0.0.1 and its PRIVATE VPC address only (docker-compose.autopilot.yml),
  so the internet cannot reach it at all; this proxy is the one door, and it checks the session.
* Static noVNC files are fetched from the twin and passed through; the VNC stream is a WebSocket
  relayed byte for byte (`/novnc/websockify`).
* NOVNC_UPSTREAM is the twin's VPC address (DigitalOcean console: 10.114.0.3). An unreachable twin
  is a page that SAYS so, never a blank tab."""
from __future__ import annotations

import asyncio
import os

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket
from fastapi.responses import HTMLResponse, Response

from . import autopilot
from .auth import SESSION_COOKIE, read_session, require_user

UPSTREAM = os.getenv("NOVNC_UPSTREAM", "http://10.114.0.3:9090").rstrip("/")
router = APIRouter()
_PASS_HEADERS = ("content-type", "cache-control", "last-modified", "etag")


SLOT_PORT_BASE = int(os.getenv("NOVNC_SLOT_PORT_BASE", "9090"))     # slot1 -> 9091, slot2 -> 9092


def upstream_for(user: str) -> str:
    """WHOSE browser (2026-12-13, the standby pool): his account -> his Chrome; a pool user -> ONLY the
    slot they lease right now; anyone else -> '' (refused). Never decided by the URL, always by the session."""
    if autopilot.is_main(user):
        return UPSTREAM
    try:
        from . import pool
        v = pool.view(user)
    except Exception:
        return ""
    if v.get("mode") != "slot" or not str(v.get("slot", "")).startswith("slot"):
        return ""
    n = int(str(v["slot"])[4:] or 0)
    host = UPSTREAM.rsplit(":", 1)[0]
    return "%s:%d" % (host, SLOT_PORT_BASE + n)


def _allowed_or_403(user: str) -> str:
    up = upstream_for(user)
    if not up:
        raise HTTPException(status_code=403, detail="you have no live browser right now (start a search first)")
    return up


def _ws_url(up: str = "") -> str:
    return (up or UPSTREAM).replace("http://", "ws://", 1).replace("https://", "wss://", 1) + "/websockify"


LIVE = "/novnc/vnc.html?autoconnect=1&resize=scale&reconnect=1&path=novnc/websockify"


@router.get("/novnc/{path:path}")
async def novnc_file(path: str, request: Request, user: str = Depends(require_user)):
    up = _allowed_or_403(user)
    if path in ("", "live"):                         # the page the button opens, already connecting
        return Response(status_code=307, headers={"location": LIVE})
    if ".." in path or path.startswith("/") or "\\" in path:
        raise HTTPException(status_code=400, detail="bad path")
    qs = str(request.url.query or "")
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.get("%s/%s%s" % (up, path, ("?" + qs) if qs else ""))
    except Exception as e:
        return HTMLResponse("<h2>The live browser is not reachable</h2><p>jobhw.org could not reach the autopilot's "
                            "browser on the staging twin at %s (%s). It is down, restarting, or not deployed yet "
                            "(<code>python ship.py --autopilot</code>).</p>" % (up, type(e).__name__),
                            status_code=502)
    hdrs = {k: v for k, v in r.headers.items() if k.lower() in _PASS_HEADERS}
    return Response(content=r.content, status_code=r.status_code, headers=hdrs)


@router.websocket("/novnc/websockify")
async def novnc_stream(ws: WebSocket):
    user = read_session(ws.cookies.get(SESSION_COOKIE, "") or "")
    up_http = upstream_for(user) if user else ""
    if not up_http:
        await ws.close(code=4401)
        return
    try:
        try:
            from websockets.asyncio.client import connect
        except ImportError:                          # older websockets
            from websockets import connect
        up = await connect(_ws_url(up_http), subprotocols=["binary"], max_size=None, open_timeout=10)
    except Exception as e:
        await ws.accept()
        await ws.close(code=1011, reason=("twin unreachable: %s" % type(e).__name__)[:120])
        return
    await ws.accept(subprotocol="binary" if "binary" in (ws.scope.get("subprotocols") or []) else None)

    async def down():                                # twin -> him
        async for msg in up:
            if isinstance(msg, (bytes, bytearray)):
                await ws.send_bytes(bytes(msg))
            else:
                await ws.send_text(msg)

    async def upward():                              # him -> twin
        while True:
            m = await ws.receive()
            if m.get("type") == "websocket.disconnect":
                return
            if m.get("bytes") is not None:
                await up.send(m["bytes"])
            elif m.get("text") is not None:
                await up.send(m["text"])
    tasks = [asyncio.create_task(down()), asyncio.create_task(upward())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
        try:
            await up.close()
        except Exception:
            pass
        try:
            await ws.close()
        except Exception:
            pass
