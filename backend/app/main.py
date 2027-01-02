import os
import time
import os as _os

from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel
from typing import List, Optional

from . import qwen, store, scout, llm
from .proxy import router as proxy_router
from .auth import router as auth_router, require_user, require_admin
from .electronic import router as electronic_router
from .settings import CORS_ORIGINS

# NO PUBLIC API DOCUMENTATION IN PRODUCTION (2026-09-06). `authz_audit.py` found
# https://jobhuntwow.com/openapi.json serving the complete route list, parameter names and schemas
# to anyone -- including, until today, `/api/chat`'s `model` field and `/api/electronic/*`'s
# `email` query parameter. That is the map an attacker would otherwise have to guess at, and it is
# how the two exposed doors were found by whoever found them. FastAPI enables /docs, /redoc and
# /openapi.json by DEFAULT; disabling them is one argument each. Set JHW_API_DOCS=1 in a dev
# environment to get them back. (Hiding docs is not a control -- the locks are the control, and
# they are asserted by tests/test_chat_open_wallet.py -- but publishing the map is a gift.)
_DOCS = os.getenv("JHW_API_DOCS", "") == "1"
app = FastAPI(title="JobHuntWOW API", version="0.1.0",
              docs_url="/docs" if _DOCS else None,
              redoc_url="/redoc" if _DOCS else None,
              openapi_url="/openapi.json" if _DOCS else None)

# PERSEUS SIDECAR — blocks what the hub published and reports every request to the
# shared event log, which is what makes this project visible in cybergod.ai ->
# Admin -> Fleet and what lets the ONE alerting brain page the operator about it.
# It holds no credentials and sends nothing itself. Wrapped because a defence that
# stops the site it protects is worse than no defence -- but the failure is PRINTED,
# because a swallowed import is how this ran unguarded while reporting success.
# ONE WRITER PER REQUEST, DECIDED IN CODE AND NOT IN A COMPOSE FILE. Both this sidecar and
# observability's middleware append evt=http to the same shared log; for weeks every count derived
# from it was doubled for this project, and the only thing stopping it was PERSEUS_OBSERVE_HTTP=0
# in docker-compose.web.yml -- so running the image any other way (local, a different compose, a
# bare uvicorn) silently double-counted again. The nomination is made HERE, and only if
# observability is actually importable: if it is not, the sidecar keeps writing, because one writer
# is better than none and a silent log is the failure this whole stack exists to prevent.
# IMPORTABLE IS NOT INSTALLED. The nomination is made here because perseus_client reads the env
# var at import time, but it is CONDITIONAL: main.py silences the sidecar's access line only if the
# observability middleware actually goes in (see the `_event_writer_installed` assertion further
# down). If that install fails, the nomination is UNDONE and the sidecar writes again, because one
# writer is better than none and a silent event log is the failure this whole stack exists to stop.
_event_writer = {"nominated": False, "installed": False}
try:
    from . import observability as _obs_probe       # noqa: F401  (probe: is the writer available?)
    __import__("os").environ["PERSEUS_OBSERVE_HTTP"] = "0"
    _event_writer["nominated"] = True
except Exception as _obs_missing:
    print('{"evt":"event_writer","writer":"perseus_client","why":"observability not importable: %s"}'
          % repr(_obs_missing)[:120], flush=True)

try:
    from . import perseus_client
    app.add_middleware(perseus_client.Middleware)
except Exception as _perseus_exc:  # never take the app down over telemetry
    print('PERSEUS SIDECAR NOT WIRED: %r' % (_perseus_exc,), flush=True)
from . import hosts as _hosts          # MODULE level: _DEFAULT_ORIGINS below is evaluated at
                                       # import, and the existing `from . import hosts` sits
                                       # inside install() at line ~194 - far below this line.
                                       # MODULE ORDER IS EXECUTION ORDER (class 48): reading the
                                       # name here without this would raise NameError on boot.
# THE CANONICAL HOST COMES FROM ITS ONE HOME (hosts.py), not from a second copy here. This list
# held only the jobhuntwow.com pair, so after the 6 Dec 2026 move to jobhw.org a browser on the
# live domain would have been refused by CORS on every credentialed request - the site loads and
# then nothing works, which is the hardest shape of this bug to read from a log.
_DEFAULT_ORIGINS = (["https://%s" % _hosts.CANONICAL]
                    + ["https://%s" % h for h in sorted(_hosts.REDIRECT_HOSTS)]
                    + ["http://localhost:5173", "http://127.0.0.1:5173",
                       "http://localhost:8090", "http://127.0.0.1:8090"])
_CORS_ORIGINS = ([o.strip() for o in CORS_ORIGINS.split(",") if o.strip()]
                 if CORS_ORIGINS and CORS_ORIGINS != "*" else _DEFAULT_ORIGINS)

app.add_middleware(
    CORSMiddleware,
    # Session cookies REQUIRE allow_credentials=True, and the spec forbids pairing that with "*",
    # so we always send an explicit origin list. In prod the SPA and API are the SAME origin
    # (one container behind Caddy), so this really only matters for local vite dev.
    allow_origins=_CORS_ORIGINS,
    allow_methods=["*"], allow_headers=["*"], allow_credentials=True,
)

# OpenAI-compatible proxy the local agent points at (keeps the DO key server-side).
app.include_router(proxy_router)

# Auth: open self-signup (email + own password) + 6-digit OTP 2FA, signed session cookie.
# Adds /api/auth/signup, /api/auth/login, /api/auth/verify, /api/auth/logout, /api/me.
app.include_router(auth_router)
app.include_router(electronic_router)
from .electronic_chat import router as electronic_chat_router  # noqa: E402  the in-site Electronic chat
app.include_router(electronic_chat_router)
from .profile_routes import router as profile_router  # noqa: E402  every answer, per user, on DO
app.include_router(profile_router)
from .vault_routes import router as vault_router  # noqa: E402  ATS passwords, per user, encrypted
app.include_router(vault_router)
from .mailconnect import router as mailconnect_router  # noqa: E402
app.include_router(mailconnect_router)

# WHO IS ACTUALLY USING THIS — visitors against bots, three buckets, plus the browser probe.
# Its own middleware (see visitors.py: observability.py is read-only on the operator's machine) and
# two routes. Detection only: nothing here blocks a request.
try:
    from . import visitors as _visitors
    _visitors.install(app)
except Exception as _e:
    print('{"evt":"visitors_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


@app.post("/api/probe")
async def api_probe(request: Request):
    """The page reports what its own browser could do. PUBLIC, tiny, and it stores no address.

    `judge_probe` compares the WebRTC-visible address to the request address HERE and keeps only
    the boolean — the revealed address is never logged, emitted or stored (GDPR; the whole point of
    the technique is that it unmasks, so the unmasked value must not survive the comparison)."""
    # A PUBLIC endpoint reads a bounded body or nothing at all. 2 KB is far more than the dozen
    # booleans probe.js sends, and an oversized or unparsable body is simply an empty report.
    try:
        raw = await request.body()
        body = __import__("json").loads(raw[:2048]) if raw else {}
        if not isinstance(body, dict):
            body = {}
    except Exception:
        body = {}
    try:
        from . import observability as _obs
        ip = _obs.client_ip(request)
    except Exception:
        ip = ""
    # THE WEBRTC HALF IS OFF BY DEFAULT, DELIBERATELY. It unmasks an address the user chose to
    # hide, it cannot see a scripted client at all (no JavaScript runs in one), and it accuses
    # corporate networks that block UDP. The sibling estate evaluated the same technique and
    # declined it for those reasons. The HTTP/3, webdriver and headless signals cost nobody
    # anything and stay. JHW_PROBE_WEBRTC=1 turns the rest back on, as a deliberate act.
    if _os.environ.get("JHW_PROBE_WEBRTC", "") not in ("1", "true", "yes", "on"):
        for _k in ("ice", "srflx", "publicIp"):
            body.pop(_k, None)
    out = _visitors.judge_probe(body, ip)
    _visitors.remember_probe(ip, out["verdict"])
    try:
        from . import observability as _obs2
        _obs2.emit(evt="probe", verdict=out["verdict"], why=out["why"][:80], **out["signals"])
    except Exception:
        pass
    if out["verdict"] == "automation":
        try:
            from . import alerts as _al
            _al.fire("automation_probe", ip, "Automated browser on jobhuntwow.com",
                     ["Address: %s" % (ip or "-"), "Why    : %s" % out["why"],
                      "Signals: %s" % out["signals"],
                      "", "Detection only — nothing was blocked."], severity="INFO")
        except Exception:
            pass
    # The page gets nothing back it could use to tune itself.
    return {"ok": True}


@app.get("/api/visitors")
def api_visitors(hours: float = 24.0, user: str = Depends(require_user)):
    """Three buckets over the window: visitors, clients (bots), and NOT DETERMINABLE."""
    return _visitors.window(hours)


# The application tracker: /api/applications — one row per application, from the job description to
# the documents we sent. The Pipeline and the CRM read THIS, not a folder of manifests.
try:
    from .tracker import router as _tracker_router
    if _tracker_router is not None:
        app.include_router(_tracker_router)
except Exception as _e:      # a bookkeeping module must never stop the portal from booting
    print('{"evt":"tracker_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


# ---- observability: visitor telemetry + security alerting (observability.py, 1:1 from cybergod.ai)
# One JSON evt='http' per request (ip/country/device/bot/status/ms/user) -> EVENTS_LOG -> promtail ->
# Loki -> Grafana, and the SAME event feeds the alert rules (DDoS, scanners, IDOR, exfil, spray,
# OTP brute force). Detection only: never blocks a request, never touches the firewall.
# SERVICE + EVENTS_LOG come from the environment (docker-compose sets them for prod).
try:
    from . import observability as obs

    def _session_user(request):
        try:
            from .auth import SESSION_COOKIE, read_session
            tok = request.cookies.get(SESSION_COOKIE)
            return read_session(tok) if tok else ""
        except Exception:
            return ""

    obs.configure(
        app_name="jobhuntwow",
        service=_os.environ.get("SERVICE", "jhw-web"),
        events_log=_os.environ.get("EVENTS_LOG", ""),
        grafana_hint=_os.environ.get("OBS_GRAFANA_HINT",
                                     "https://herkos.net/observe/d/jobhuntwow"),
    )
    # ADDED BEFORE observability's middleware ON PURPOSE. Starlette runs the last-added
    # middleware outermost, so adding the redirect here puts it INSIDE the observer: a visitor who
    # typed jobhw.org produces a real evt=http line carrying host=jobhw.org and status=301, and
    # then gets bounced. Added after, the redirect would answer above the only writer and the short
    # domain would be invisible again.
    try:
        from . import hosts as _hosts
        _hosts.install(app)
        print('{"evt":"canonical_host","canonical":"%s","redirected":%d}'
              % (_hosts.CANONICAL, len(_hosts.REDIRECT_HOSTS)), flush=True)
    except Exception as _he:
        print('{"evt":"canonical_host","result":"not_wired","err":"%s"}' % repr(_he)[:120],
              flush=True)

    obs.install_middleware(app, session_user_fn=_session_user)
    _event_writer["installed"] = True
    print('{"evt":"event_writer","writer":"observability","sidecar_http_write":"off"}', flush=True)

    # Daily "who used the platform and what did they run" report -> ALERT_EMAIL.
    # In-app asyncio task on purpose: no cron in the container, no systemd unit on the droplet
    # that would drift out of this repo.
    # WATCH TWO SOURCES, HOURLY. Our meter says who; the vendor's balance says whether. A
    # meter-only watcher reports a normal fortnight while the invoice triples - which is what
    # happened, and the bank statement found it six days late.
    # THE MAILBOX. Read-only, opt-in, polled -- see backend/app/mailwatch.py for why polling and
    # not Pub/Sub push, and why nothing it reads is ever allowed to move a card.
    from . import mailwatch as _mail

    @app.on_event("startup")
    async def _start_mail_watch():
        import asyncio as _aio
        _aio.create_task(_mail.scheduler())

    from . import spend_watch as _spend

    @app.on_event("startup")
    async def _start_spend_watch():
        import asyncio as _aio
        _aio.create_task(_spend.scheduler())

    from . import daily_report as _daily

    @app.on_event("startup")
    async def _start_daily_report():
        import asyncio as _aio
        _aio.create_task(_daily.scheduler())

    # THE APPLICATION DIGEST — the evening of any day we actually sent resumes, and once a week
    # when we did not. Same reasoning as above: an asyncio task, so there is no cron on the droplet
    # that can drift out of this repo. The decision is recomputed from the tracker every time, so a
    # restart can neither double-send nor skip.
    from . import digest as _digest

    @app.on_event("startup")
    async def _start_application_digest():
        import asyncio as _aio
        _aio.create_task(_digest.scheduler())

    # THE DAILY WATCH (1 Jan 2027): new jobs for his titles and places, found and handed over without him (watch.py)
    from . import watch as _watch

    @app.on_event("startup")
    async def _start_watch():
        import asyncio as _aio
        _watch._task = _aio.create_task(_watch.scheduler())

    # WHY HE SAID NO (26 Dec 2026): once a day, 03:40 UTC, his rejections are studied (whyno.py)
    from . import whyno as _whyno

    @app.on_event("startup")
    async def _start_whyno():
        import asyncio as _aio
        _aio.create_task(_whyno.scheduler())
except Exception as _e:      # observability must NEVER stop the app from booting
    print('{"evt":"telemetry_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


# ---- OLD DOCUMENTS ARE REBUILT BY THE SERVER (rebuild.py, 2026-12-20): every 30 min for the main account(s),
# in place, nothing sent. Its own try: a rebuild that cannot start must never stop the app from booting.
try:
    from . import rebuild as _rebuild

    @app.on_event("startup")
    async def _start_rebuild():
        import asyncio as _aio
        _t = _aio.create_task(_rebuild.scheduler())
        _rebuild._tasks.add(_t)                  # a strong reference, or the scheduler can be collected
except Exception as _e:
    print('{"evt":"rebuild_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


# ---- Job Scout's ATS index (ats_feed.py): one daemon thread downloads job-board-aggregator's
# daily feed into DATA_DIR/ats_index.sqlite and rebuilds only when the feed moves. Its own try:
# a feed that cannot be fetched must never stop the app from booting.
try:
    from . import ats_feed as _ats_feed

    @app.on_event("startup")
    async def _start_ats_feed():
        _ats_feed.start_background()
except Exception as _e:
    print('{"evt":"ats_feed_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)

# ---- The ATS boards directory (boards_sweep.py): 31k verified company boards on 12 ATS, swept
# daily into DATA_DIR/boards_index.sqlite; ats_feed.search() reads it beside the daily feed.
try:
    from . import boards_sweep as _boards_sweep

    @app.on_event("startup")
    async def _start_boards_sweep():
        _boards_sweep.start_background()
except Exception as _e:
    print('{"evt":"boards_sweep_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)

# ---- Israeli startups (startup_db.py): tensorspace-ai/startup-db's ~1,900 company websites ->
# the job boards they link to, verified against the ATS endpoint, added to the nightly sweep.
try:
    from . import startup_db as _startup_db

    @app.on_event("startup")
    async def _start_startup_db():
        _startup_db.start_background()
except Exception as _e:
    print('{"evt":"startupdb_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)

# ---- Israeli tech jobs (techmap.py): mluggy/techmap's daily jobs/*.csv, incl. Comeet boards.
try:
    from . import techmap as _techmap

    @app.on_event("startup")
    async def _start_techmap():
        _techmap.start_background()
except Exception as _e:
    print('{"evt":"techmap_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)

# ---- Stapply (stapply.py): the CC0 daily dataset, EU + Israel + CH/NO/IS/LI/GB only, every 2 days.
try:
    from . import stapply as _stapply

    @app.on_event("startup")
    async def _start_stapply():
        _stapply.start_background()
except Exception as _e:
    print('{"evt":"stapply_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


# ---- security headers. LAST middleware added == OUTERMOST, and that ordering is the point: it has
# to decorate the 404s the SPA probe guard returns as well as the pages the app serves, or every
# refused-scanner response would go out bare. Ten headers, one of which (CSP) is written from the
# origins this site demonstrably loads - read security_headers.py's header for what differs from
# the sibling's policy and why. Measured before this: jobhuntwow sent NONE of them while serving
# candidate CVs behind a login.
try:
    from . import security_headers as _sec
    _sec.install(app)
    # NAME THE FILE THE HASH CAME FROM. If the landing policy ever silently falls back to
    # 'unsafe-inline' because /app/landing.html could not be read, this line is how anyone finds
    # out - a feature nobody has seen working is off.
    print('{"evt":"security_headers","result":"installed","landing_csp":"%s","landing_src":"%s"}'
          % (_sec.LANDING_MODE, _sec.LANDING_SOURCE), flush=True)
except Exception as _e:      # a header is never worth refusing to boot over
    print('{"evt":"security_headers","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


@app.on_event("startup")
async def _startup_selfcheck():
    """Say out loud, at boot, whether OTP email can actually work.

    A silent mailer is how 'Could not send the verification email.' reached a user: google-auth
    was present but its requests transport was not, and the ImportError was swallowed per-request.
    This emits evt=mailer_selfcheck so the failure is visible in logs/Grafana before anyone signs up.
    """
    try:
        from .auth import mailer_selfcheck
        mailer_selfcheck()
    except Exception as e:  # never block startup on a diagnostic
        import json as _j
        print(_j.dumps({"evt": "mailer_selfcheck", "result": "error", "err": repr(e)[:200]}),
              flush=True)

# ---------- models ----------
class Msg(BaseModel):
    role: str
    content: str

class ChatReq(BaseModel):
    messages: List[Msg]
    model: Optional[str] = ""

class ConnReq(BaseModel):
    section: str
    patch: dict

class ScoutReq(BaseModel):
    query: str = ""
    location: str = ""
    remote: bool = True          # legacy field, kept so an old client still validates
    remote_only: bool = False
    ats: list[str] = []
    limit: int = 50
    company: str = ""
    include: str = ""            # ANY of these words in the title
    exclude: str = ""            # NONE of these words in the title
    levels: list[str] = []       # intern / entry / mid / senior
    days: int | None = None      # posted within N days; never more than ats_feed.MAX_AGE_DAYS
    hide_recruiters: bool = False
    live: bool = False           # also ask the Ever Jobs sidecar (LinkedIn, Indeed, Glassdoor, ...)
    translate: bool = True       # also match a known role in other languages (titles.py)
    engagement: str = "any"      # engagement.MODES: any / contract / freelance / interim / contract_to_hire / fixed_term / permanent
    engagement_unknown: bool = False   # contract modes: also keep jobs whose listing does not say

class ApplyReq(BaseModel):
    job_id: str
    confirm: bool = False

# A REFUSED BUDGET IS A 429, NEVER A 500. resume_consensus and llm.complete raise
# llm_meter.BudgetExceeded from deep inside the tailor chain; without this handler the user would
# read "internal server error" for a deliberate, correct refusal, and the operator would go looking
# for a crash that never happened. Retry-After names when it is worth trying again.
try:
    from . import llm_meter as _llm_meter

    @app.exception_handler(_llm_meter.BudgetExceeded)
    async def _budget_exceeded(request: Request, exc):
        return JSONResponse({"error": "ai_budget", "detail": str(exc)},
                            status_code=429, headers={"Retry-After": "3600"})
except Exception as _e:                                   # a handler is not worth an outage
    print('{"evt":"budget_handler","result":"not_wired","err":"%s"}' % repr(_e)[:120], flush=True)


# THE UNDO. If the nominated writer was silenced but never installed, nobody writes the access
# line at all -- the worst of the three possible states, and invisible. The sidecar is already
# imported by now, so re-enabling means putting its flag back AND telling the module, since it read
# the env var once at import.
if _event_writer["nominated"] and not _event_writer["installed"]:
    try:
        __import__("os").environ["PERSEUS_OBSERVE_HTTP"] = "1"
        perseus_client.OBSERVE_HTTP = True
        print('{"evt":"event_writer","writer":"perseus_client","why":"observability imported but '
              'its middleware did not install - the sidecar keeps writing"}', flush=True)
    except Exception:
        print('{"evt":"event_writer","writer":"NONE","level":"error","why":"observability did not '
              'install and the sidecar could not be re-enabled - no request is being recorded"}',
              flush=True)


# ---------- the operator's security console ----------
# READ-ONLY, ADMIN-ONLY, and it reads the same event record everything else in the stack consumes.
# "I want to see every user trying to enter jobhw.org or jobhuntwow.com, and all the defences"
# is answered here: per-host traffic, three-bucket classification, attack classes by shape, what
# the shield did, whether anybody was actually told, and what the models cost.
@app.get("/api/security/overview")
def security_overview(request: Request, hours: float = 24.0,
                      admin: str = Depends(require_admin)):
    from . import security as _sec
    try:
        h = max(0.25, min(168.0, float(hours or 24.0)))
    except Exception:
        h = 24.0
    return _sec.overview(window_h=h)


# ---------- the administrator's user view ----------
# Every account, who is on the site now, from which addresses, and what each one made. ADMIN-ONLY on
# the server (require_admin on every route); reading another user's document is LOGGED.
@app.get("/api/admin/users")
def admin_users_list(request: Request, admin: str = Depends(require_admin)):
    from . import admin_users as _au
    return _au.overview()


@app.get("/api/admin/users/{email}")
def admin_user_detail(email: str, request: Request, admin: str = Depends(require_admin)):
    from . import admin_users as _au
    return _au.detail(email)


@app.get("/api/admin/users/{email}/artifacts/{job_id}/{filename}")
def admin_user_artifact(email: str, job_id: str, filename: str, request: Request,
                        admin: str = Depends(require_admin)):
    from . import electronic as _el
    from .auth import log as _alog
    _alog(evt="admin_artifact_read", admin=admin, owner=email, job_id=job_id, file=filename[:120])
    return _el.artifact(job_id, filename, email=email)


# ---------- the administrator's FLEET: every user's Electronic (2026-12-15) ----------
# His order: "inside users ... full gui monitoring and also logs exactly like we have on my page ... for every
# user including metrics of their chrome ... are they up or not how much cpu and ram and storage ... same
# mechanisms for restart". ADMIN-ONLY on the server; every read of another user's log and every restart is LOGGED.
@app.get("/api/admin/fleet")
def admin_fleet(request: Request, admin: str = Depends(require_admin)):
    from . import pool as _pool
    return _pool.fleet_view()


@app.get("/api/admin/mailboxes")
def admin_mailboxes(request: Request, admin: str = Depends(require_admin)):
    """May this server send from each person's own address? Google is asked, no mail is sent (members.check)."""
    from . import members as _mb
    return {"boxes": _mb.check()}


@app.get("/api/admin/users/{email}/electronic")
def admin_user_electronic(email: str, request: Request, admin: str = Depends(require_admin)):
    from . import autopilot as _ap, pool as _pool
    email = str(email or "").strip().lower()
    fleet = _pool.fleet_view()
    mine = _ap.is_main(email)
    slot = "main" if mine else _pool.slot_of(email)
    try:
        cps = (_ap.status(email, events=0) or {}).get("campaigns") or []
        cp = cps[0] if cps else {}
        campaign = {"query": cp.get("query", ""), "state": cp.get("state", ""), "counts": cp.get("counts") or {},
                    "total": cp.get("total", 0), "created": cp.get("created"),
                    "working": [{"title": w.get("title"), "company": w.get("company"), "stage": w.get("stage"),
                                 "worker": w.get("worker")} for w in (cp.get("working") or [])][:6]} if cp else {}
    except Exception as e:
        campaign = {"error": "%s: %s" % (type(e).__name__, str(e)[:120])}
    return {"email": email, "main": mine, "slot": slot, "pool": _pool.view(email),
            "containers": _pool.user_containers(email, fleet), "measured": fleet["measured"], "stale": fleet["stale"],
            "age_s": fleet["age_s"], "logs": _ap.user_log_index(email), "campaign": campaign,
            "restart": _pool.restart_view("" if mine else (slot + ":" if slot else "none:"))}


@app.get("/api/admin/users/{email}/logs/{kind}")
def admin_user_log(email: str, kind: str, request: Request, tail: int = 0, admin: str = Depends(require_admin)):
    from fastapi.responses import Response as _Resp
    from . import autopilot as _ap
    from .auth import log as _alog
    email = str(email or "").strip().lower()
    if kind not in _ap.user_kinds(email):
        raise HTTPException(status_code=404, detail="unknown log")
    if not tail:
        _alog(evt="admin_log_read", admin=admin, owner=email, kind=kind)
        return _Resp(content=_ap.read_user_log(email, kind), media_type="text/plain; charset=utf-8",
                     headers={"Content-Disposition": 'attachment; filename="electronic-%s-%s-%s.log"'
                              % (email.split("@")[0][:30], kind, time.strftime("%Y%m%d-%H%M"))})
    return _Resp(content=_ap.read_user_log(email, kind, tail=min(max(int(tail), 1000), 1_000_000)),
                 media_type="text/plain; charset=utf-8")


@app.post("/api/admin/users/{email}/reset-profile")
def admin_user_reset_profile(email: str, request: Request, admin: str = Depends(require_admin)):
    """His test account, for a re-run or an education video: the Electronic profile and conversation start over
    (the onboarding asks again from question 1). Searches, jobs and documents stay. NEVER his own account - his
    candidate.md is a file he wrote, not this store."""
    from . import members as _mb
    from .auth import log as _alog
    email = str(email or "").strip().lower()
    out = _mb.start_over(email)
    if not out["ok"]:
        raise HTTPException(status_code=403, detail=out["why"])
    p, c = out["profile"], out["chat"]
    _alog(evt="admin_reset_profile", admin=admin, owner=email, answers=p.get("answers"), chat=c.get("chat_msgs"))
    return out


class AdminRestartReq(BaseModel):
    what: str


@app.post("/api/admin/users/{email}/restart")
def admin_user_restart(email: str, req: AdminRestartReq, request: Request, admin: str = Depends(require_admin)):
    """worker | browser | all - on HIS stack for his account, on the slot a user HOLDS for anyone else."""
    from . import autopilot as _ap, pool as _pool
    from .auth import log as _alog
    email = str(email or "").strip().lower()
    if req.what not in _pool.RESTART_WHAT:
        raise HTTPException(status_code=400, detail="unknown restart target")
    if _ap.is_main(email):
        out = _pool.request_restart(req.what, admin)
    else:
        slot = _pool.slot_of(email)
        if not slot:
            raise HTTPException(status_code=409, detail="this user holds no browser slot right now - nothing runs to restart")
        out = _pool.request_restart("%s:%s" % (slot, req.what), admin, target=email)
    _alog(evt="admin_restart", admin=admin, owner=email, what=req.what, ok=bool(out.get("ok")))
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("why") or "refused")
    return out


# ---------- health / config ----------
def _build_stamp() -> str:
    """The build this container is running, written into the payload by deploy_direct at ship time.

    "unknown" when the file is absent (a local run, or an image built some other way) -- never a
    guess, and never today's date pretending to be the build date."""
    try:
        with open(os.path.join(os.path.dirname(__file__), "BUILD_STAMP"), encoding="utf-8") as fh:
            return fh.read().strip()[:80] or "unknown"
    except Exception:
        return "unknown"


BUILD = _build_stamp()


@app.get("/api/health")
def health(request: Request):
    """LIVENESS FOR EVERYONE, DETAIL FOR THE SIGNED IN (2026-12-13, his question: "why is this accessible
    to all?"). Every probe - docker's healthcheck, the deploy verify, the staging gate, the uptime
    check - reads only `"ok":true`, so that is ALL an anonymous caller gets. The build stamp (which
    commit is live) is for a signed-in cabinet's sidebar; the model routing table (which vendors and
    model ids we pay for) is an administrator's - publishing it told a stranger exactly what to name
    on the paid proxy (the open-wallet incident, 2026-09)."""
    from .auth import current_user, is_admin
    try:
        email = current_user(request)
    except Exception:
        email = None                       # an unreadable session is anonymous - fails CLOSED
    if not email:
        return {"ok": True}
    d = {"ok": True, "build": BUILD, "qwen_configured": qwen.configured()}
    if is_admin(email):
        d["models"] = llm.routing_table()
    return d

@app.get("/api/models")
async def models(user: str = Depends(require_user)):
    # THE OPEN WALLET (2026-09-01/03, found 2026-09-06). This endpoint was PUBLIC and returned
    # DigitalOcean's ENTIRE catalogue -- 75 ids including deepseek-v4-pro-0813 and glm-5.3-flash --
    # and /api/chat below was public too and forwarded whatever model the caller named, on our
    # key, with no allowlist. Anyone who found the endpoint had free inference on every model DO
    # sells. Both ids that spent >96% of the account's tokens are exact catalogue slugs, which is
    # precisely what a caller gets from this listing. Now: session required, allowlist only.
    d = await qwen.list_models()
    allow = llm.allowed_models()
    if isinstance(d, dict) and d.get("models"):
        d["models"] = [m for m in d["models"] if m in allow]
    return d

# ---------- connections: MEASURED, never a stored flag ----------
# 2026-12-14, his Dashboard: WhatsApp said "connected" (we never had WhatsApp - typing a phone number
# into the old form set connected=True and nothing ever checked it), Telegram said "not set" while
# his bot was answering him every day (the bot's token lives in the twin's env, the flag in a JSON
# file nobody wrote), and a "Qwen" card advertised a model this site no longer uses. A connection
# state is now read from the thing itself: the twin's Telegram conversation log arriving, the
# models the site actually routes to. A source we cannot read is "unknown", never "disconnected".
TG_FRESH_S = int(os.getenv("JHW_TG_FRESH_S", "1200"))   # the twin uploads its logs every minute


def _telegram_state(user: str, now: float = None) -> dict:
    """What proves Telegram works for THIS account. Only his account has a Telegram bot (the
    candidate bot on the twin); everyone else talks to Electronic in the site's own chat."""
    import time as _t
    now = _t.time() if now is None else now
    try:
        from . import autopilot as _ap
        mine = _ap.is_main(user)
    except Exception as e:
        return {"state": "unknown", "connected": None, "detail": "could not tell whose account this is (%s)" % type(e).__name__}
    if not mine:
        return {"state": "off", "connected": False,
                "detail": "Telegram is not set up for this account - talk to Electronic in the chat on this site"}
    try:
        path = os.path.join(_ap.logs_dir(), "telegram.log")
        age = now - os.path.getmtime(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, os.path.getsize(path) - 65536))
            tail = fh.read().decode("utf-8", "replace")
    except FileNotFoundError:
        return {"state": "unknown", "connected": None,
                "detail": "no Telegram log has arrived from the twin yet, so it cannot be confirmed either way"}
    except Exception as e:
        return {"state": "unknown", "connected": None, "detail": "the Telegram log could not be read (%s)" % type(e).__name__}
    if not tail.strip():
        return {"state": "unknown", "connected": None, "detail": "the Telegram log from the twin is empty"}
    mins = int(age // 60)
    if age > TG_FRESH_S:
        return {"state": "unknown", "connected": None,
                "detail": "no word from the twin's Telegram bot for %d min - it may be down" % mins}
    return {"state": "connected", "connected": True,
            "detail": "your Telegram bot on the twin is live - its conversation log arrived %s" %
                      ("under a minute ago" if mins < 1 else "%d min ago" % mins)}


def _models_state() -> dict:
    try:
        names = sorted(set(llm.routing_table().values()))
    except Exception as e:
        return {"state": "unknown", "connected": None, "models": [], "detail": "model table unreadable (%s)" % type(e).__name__}
    key = bool(os.getenv("DO_INFERENCE_KEY"))
    return {"state": "connected" if (names and key) else ("off" if not key else "unknown"),
            "connected": bool(names and key), "models": names,
            "detail": ("%d models from %d vendors, inference key present" % (len(names), len({n.split('-')[0] for n in names})))
                      if key else "no inference key on the server"}


@app.get("/api/connections")
def connections(user: str = Depends(require_user)):
    pub = store.get_public()
    return {"electronic": _models_state(),
            "telegram": _telegram_state(user),
            "linkedin": pub.get("linkedin", {"connected": False})}

@app.post("/api/connections")
def set_connection(req: ConnReq, user: str = Depends(require_user)):
    if req.section not in ("linkedin",):
        # Qwen, WhatsApp and the old on/off "hermes" flag are gone; Telegram is MEASURED, not typed in.
        raise HTTPException(400, "only LinkedIn cookies can be set here")
    if not (req.patch or {}).get("cookies"):
        raise HTTPException(400, "paste the LinkedIn cookies to connect")
    store.update("linkedin", {"has_cookies": True, "connected": True})  # never echo the cookies back
    return connections(user)

# ---------- Hermes chat (real Qwen, streamed) ----------
@app.post("/api/chat")
async def chat(req: ChatReq, request: Request, user: str = Depends(require_user)):
    # Session required (see /api/models). And the model is checked against the ONE allowlist BEFORE
    # anything is forwarded; a refusal is recorded with who asked and from where, and pages, exactly
    # like the proxy's -- because this door and the proxy are the same door in different clothes.
    mdl = (req.model or "").strip()
    if mdl and mdl not in llm.allowed_models():
        ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
              or (request.client.host if request.client else ""))[:64]
        try:
            from . import llm_events
            llm_events.record(mdl, None, caller="chat.REFUSED", status="403", user=user or ip)
        except Exception:
            pass
        try:
            from . import notify
            notify.telegram("CABINET CHAT REFUSED A MODEL\n\nrequested : %s\nuser      : %s\n"
                            "from IP   : %s\nallowed   : %s\n\nBLOCKED, cost nothing."
                            % (mdl[:80], (user or "?")[:80], ip or "unknown",
                               ", ".join(sorted(llm.allowed_models()))[:200]))
        except Exception:
            pass
        raise HTTPException(403, {"error": "model not permitted", "requested": mdl[:80],
                                  "allowed": sorted(llm.allowed_models())})
    msgs = [m.model_dump() for m in req.messages]
    async def gen():
        async for chunk in qwen.chat_stream(msgs, model=mdl, user=user):
            yield chunk
    return StreamingResponse(gen(), media_type="text/plain; charset=utf-8")

# ---------- job scout + apply (v0.1 stubs, real agent plugs in) ----------
@app.post("/api/scout")
def do_scout(req: ScoutReq, user: str = Depends(require_user)):
    return scout.search(req.query, req.location, remote_only=req.remote_only, ats=req.ats, limit=req.limit,
                        company=req.company, include=req.include, exclude=req.exclude, levels=req.levels,
                        days=req.days, hide_recruiters=req.hide_recruiters, live=req.live,
                        engagement=req.engagement, engagement_unknown=req.engagement_unknown)

# A SEARCH AS A RUN (scout_run.py): live log + progress, Stop keeps what was found, Continue
# searches the boards the 3-minute budget left. Owner-checked on every route.
@app.post("/api/scout/run")
def scout_run_start(req: ScoutReq, user: str = Depends(require_user)):
    from . import scout_run as _sr, engagement as _eng
    rid = _sr.start(user, {"query": req.query, "location": req.location, "remote_only": req.remote_only,
                           "ats": req.ats, "company": req.company, "include": req.include,
                           "exclude": req.exclude, "levels": req.levels, "days": req.days,
                           "hide_recruiters": req.hide_recruiters, "live": req.live,
                           "translate": req.translate, "engagement": _eng.mode(req.engagement),
                           "engagement_unknown": bool(req.engagement_unknown)})
    return {"run_id": rid}


# THE DAILY WATCH (watch.py): the main account and nick@s4biz.io only, decided here
class WatchReq(BaseModel):
    titles: str = ""
    places: str = ""
    every_h: int = 24


def _watch_user(user: str) -> None:
    from . import watch as _w
    if not _w.allowed(user):
        raise HTTPException(status_code=403, detail="the daily watch is not part of this account")


@app.get("/api/watch")
def watch_view(user: str = Depends(require_user)):
    from . import watch as _w
    return _w.view(user)


def _care_user(user: str) -> None:
    from . import mailcare as _mc
    if not _mc.allowed(user):
        raise HTTPException(status_code=403, detail="mail health is not part of this account")


@app.get("/api/mailcare")
def mailcare_view(user: str = Depends(require_user)):
    from . import mailcare as _mc
    return _mc.view(user)


@app.post("/api/mailcare/check")
def mailcare_check(user: str = Depends(require_user)):
    from . import mailcare as _mc
    _care_user(user)
    _mc.check()
    return _mc.view(user)


@app.post("/api/mailcare/stop/{on}")
def mailcare_stop(on: str, user: str = Depends(require_user)):
    from . import mailcare as _mc
    _care_user(user)
    return {"ok": True, "stop": _mc.set_stop(on == "on", user)}


@app.post("/api/mailcare/appeal/{domain}")
def mailcare_appeal(domain: str, user: str = Depends(require_user)):
    from . import mailcare as _mc
    _care_user(user)
    return _mc.send_appeal(user, domain)


@app.get("/api/watch/log")
def watch_log(after: float = 0, user: str = Depends(require_user)):
    from . import watch as _w
    _watch_user(user)
    return _w.log(user, after)


@app.get("/api/watch/log.txt")
def watch_log_file(user: str = Depends(require_user)):
    import time as _t
    from fastapi.responses import Response as _R
    from . import watch as _w
    _watch_user(user)
    return _R(_w.log_text(user), media_type="text/plain; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="daily-watch-%s.log"' % _t.strftime("%Y%m%d-%H%M"), "Cache-Control": "no-store"})


@app.post("/api/watch")
def watch_save(req: WatchReq, user: str = Depends(require_user)):
    from . import autopilot as _ap, watch as _w
    _watch_user(user)
    if not _ap.is_main(user):
        from . import members as _mb, profiles as _prof
        if not _prof.complete(user):
            return {"ok": False, "why": "Finish your profile with Electronic first (the robot button, bottom right)"}
        if _mb.mail_off(user):
            return {"ok": False, "why": _mb.mail_off(user)}
    return _w.save(user, req.titles[:600], req.places[:300], req.every_h)


@app.post("/api/watch/{wid}/{what}")
def watch_act(wid: str, what: str, user: str = Depends(require_user)):
    from . import watch as _w
    _watch_user(user)
    return _w.act(user, wid, what)


# DECLARED BEFORE /{run_id}: Starlette matches in order, and "latest" would otherwise be a run id.
@app.get("/api/scout/run/latest")
def scout_run_latest(user: str = Depends(require_user)):
    from . import scout_run as _sr
    return _sr.latest(user)


@app.get("/api/scout/run/{run_id}")
def scout_run_state(run_id: str, after: int = 0, user: str = Depends(require_user)):
    from . import scout_run as _sr
    return _sr.state(run_id, user, after)


@app.get("/api/scout/run/{run_id}/results")
def scout_run_results(run_id: str, user: str = Depends(require_user)):
    from . import scout_run as _sr
    return _sr.results(run_id, user)


@app.post("/api/scout/run/{run_id}/stop")
def scout_run_stop(run_id: str, user: str = Depends(require_user)):
    from . import scout_run as _sr
    return {"stopped": _sr.stop(run_id, user)}


@app.post("/api/scout/run/{run_id}/continue")
def scout_run_continue(run_id: str, user: str = Depends(require_user)):
    from . import scout_run as _sr
    return {"continued": _sr.resume(run_id, user)}


@app.get("/api/scout/sources")
def scout_sources(user: str = Depends(require_user)):
    return scout.sources()

# ---- AUTOPILOT (autopilot.py, qualify.py): "Start Qualifying & Applying". His side needs his session
# AND his account on AUTOPILOT_USERS; the worker's side needs AUTOPILOT_TOKEN (Bearer). Anonymous = 401.
class AutopilotStartReq(BaseModel):
    run_id: str


class WorkerReq(BaseModel):
    worker: str = "twin"
    item: str = ""
    state: str = "working"
    stage: str = ""
    why: str = ""
    score: dict | None = None
    job_id: str = ""
    line: str = ""
    note: str = ""
    home: dict | None = None
    jd_text: str = ""
    profile: str = ""
    cover_format: str = "letter"
    fresh: bool = False                 # the first claim after the worker started
    epoch: int = 0                      # which claim this report belongs to (fencing); 0 = an older worker
    kind: str = ""                      # the kind of failure, decided by episodes.py on the worker


def require_worker(request: Request) -> str:
    """-> 'main' (his worker, the master token) or 'slot1'.. (a standby slot, its OWN derived token)."""
    from . import pool as _pool
    ident = _pool.identity(request.headers.get("authorization", ""))
    if not ident:
        raise HTTPException(status_code=401, detail="worker token required")
    return ident


def _full_worker_only(ident: str) -> None:
    """Emails and the search for people: his worker, and the slot of a member he named (members.py). Which job it may touch is asked by _ap_scoped."""
    from . import autopilot as _ap, pool as _pool
    if ident != "main" and not _ap.letters(_pool.owner_for(ident)):
        raise HTTPException(status_code=403, detail="not for a standby slot")


def _browser_for(user: str, out: dict, started: bool = True) -> dict:
    """A member asked for something only the worker can do: their private browser is taken now, or they wait in the queue."""
    from . import autopilot as _ap, pool as _pool
    if started and out.get("ok") and not _ap.is_main(user):
        out = dict(out, pool=_pool.acquire(user))
    return out


def _main_worker_only(ident: str) -> None:
    """His Telegram, his logs, his learned answers, his home bridge: never a standby slot's business."""
    if ident != "main":
        raise HTTPException(status_code=403, detail="not for a standby slot")


def _ap_scoped(ident: str, item_id: str) -> dict:
    """The item, if this worker may touch it at all: his worker his items, a slot its leaseholder's."""
    from . import autopilot as _ap, pool as _pool
    it = _ap.item_owner(item_id)
    if not it or not _pool.scope_ok(ident, it.get("owner", "")):
        raise HTTPException(status_code=409, detail="this worker does not hold that item")
    return it


def _ap_item_held(req: "WorkerReq", ident: str = "main") -> dict:
    it = _ap_scoped(ident, req.item)
    if it.get("state") != "working" or it.get("worker") != req.worker[:60] or (req.epoch and req.epoch != int(it.get("epoch") or 0)):
        raise HTTPException(status_code=409, detail="this worker does not hold that item")
    return it


@app.get("/api/autopilot/status")
def autopilot_status(page: int = 0, state: str = "", track: str = "", user: str = Depends(require_user)):
    from . import autopilot as _ap
    return _ap.status(user, events=400, page=page, state=state, track=track)   # the log window shows the run, not the last minute


class WorkerLogReq(BaseModel):
    worker: str = "twin"
    kind: str
    b64: str = ""


@app.post("/api/autopilot/worker/logs")
def autopilot_worker_logs(req: WorkerLogReq, _w: str = Depends(require_worker)):
    _main_worker_only(_w)
    import base64 as _b64
    from . import autopilot as _ap
    try:
        data = _b64.b64decode(req.b64 or "", validate=False)
    except Exception:
        raise HTTPException(status_code=400, detail="b64 does not decode")
    res = _ap.save_log(req.kind, data)
    if req.kind == "telegram" and res.get("ok"):
        from . import botcheck as _bc
        _bc.maybe()                       # every hour: errors of the conversation and new failed forms (in the background)
    return res


@app.get("/api/autopilot/logs/{kind}")
def autopilot_log_download(kind: str, tail: int = 0, user: str = Depends(require_user)):
    """One button per log on Job Scout. HIS account: his stack's logs. Anyone else (2026-12-15): THEIR OWN logs only -
    what their slot uploaded under their name, their model calls, their candidate.md - never his stack's."""
    from fastapi.responses import Response as _Resp
    from . import autopilot as _ap
    if not _ap.is_main(user):
        if not _ap.allowed(user):
            raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
        if kind not in _ap.user_kinds(user):
            raise HTTPException(status_code=404, detail="unknown log")
        if tail:
            return _Resp(content=_ap.read_user_log(user, kind, tail=min(max(int(tail), 1000), 1_000_000)),
                         media_type="text/plain; charset=utf-8")
        return _Resp(content=_ap.read_user_log(user, kind), media_type="text/plain; charset=utf-8",
                     headers={"Content-Disposition": 'attachment; filename="%s-%s.%s"' % (
                         "candidate" if kind == "candidate" else "electronic-" + kind, time.strftime("%Y%m%d-%H%M"),
                         "md" if kind == "candidate" else "log")})
    if kind not in _ap.LOG_KINDS:
        raise HTTPException(status_code=404, detail="unknown log")
    if tail:      # the LIVE window: inline, the newest bytes only (capped at 1 MB)
        return _Resp(content=_ap.read_log(kind, tail=min(max(int(tail), 1000), 1_000_000)),
                     media_type="text/plain; charset=utf-8")
    return _Resp(content=_ap.read_log(kind), media_type="text/plain; charset=utf-8",
                 headers={"Content-Disposition": ('attachment; filename="candidate-%s.md"' % time.strftime("%Y%m%d-%H%M"))
                          if kind == "candidate" else 'attachment; filename="autopilot-%s-%s.log"'
                          % (kind, time.strftime("%Y%m%d-%H%M"))})


@app.post("/api/autopilot/start")
def autopilot_start(req: AutopilotStartReq, user: str = Depends(require_user)):
    from . import autopilot as _ap, scout_run as _sr
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    # ONBOARDING FIRST (2026-12-14): a NEW user's applications need their own answers (contact, salary,
    # self-declarations, languages). Without them every form becomes a question. His account is exempt -
    # his candidate.md exists - but his answers still flow into the same store.
    if not _ap.is_main(user):
        from . import profiles as _prof
        if not _prof.complete(user):
            st = _prof.state(user)
            return JSONResponse(status_code=409, content={
                "detail": "profile_incomplete",
                "message": "Finish your profile with Electronic first (the robot button, bottom right)",
                "missing": st.get("missing_required", 0)})
    run = _sr._get(req.run_id, user)
    res = _sr.results(req.run_id, user)
    if not run or not res.get("known"):
        raise HTTPException(status_code=409, detail="that search is no longer in memory (the server restarted) - run it again")
    out = _ap.start(user, res.get("jobs") or [], query=str(run["params"].get("query") or ""), params=run["params"])
    if out.get("ok"):
        from . import pool as _pool
        out["pool"] = _pool.acquire(user)       # his own stack, a standby slot, or a place in the queue
    return out


@app.post("/api/autopilot/lowpay")
def autopilot_lowpay(dry_run: bool = False, user: str = Depends(require_user)):
    """HIS "Low Pay Reject" button (2026-12-20, his account only): consultant roles, Eastern Europe, LATAM, a
    stated salary under 120k EUR/USD, clearly hybrid jobs -> rejected with 'Low pay' / 'Hybrid'; jobs whose
    posting the server has never read are re-scored (the same rules run in the qualifier). Nothing is sent."""
    from . import autopilot as _ap
    if not _ap.full(user):
        raise HTTPException(status_code=403, detail="Low Pay Reject is not part of this account")
    out = _ap.lowpay_reject(user, dry_run=dry_run)
    if out.get("campaign"):
        from . import pool as _pool
        out["pool"] = _pool.acquire(user)
    return out


@app.post("/api/autopilot/repair")
def autopilot_repair(dry_run: bool = False, user: str = Depends(require_user)):
    """RE-TAILOR every unsent job whose documents predate the header fix, and RE-SCORE every job with no
    verdict (Models disagree / unavailable). Nothing is sent until he presses Send (2026-12-19)."""
    from . import autopilot as _ap
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    out = _ap.repair(user, dry_run=dry_run)
    if out.get("campaign"):
        from . import pool as _pool
        out["pool"] = _pool.acquire(user)
    return out


@app.post("/api/autopilot/rescore")
def autopilot_rescore(user: str = Depends(require_user)):
    """Re-judge every rejection an older qualifier made (his request, 2026-12-12)."""
    from . import autopilot as _ap
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    return _ap.rescore(user)


@app.post("/api/autopilot/campaign/{campaign}/{action}")   # own prefix: "worker/claim" must never match it
def autopilot_control(campaign: str, action: str, user: str = Depends(require_user)):
    from . import autopilot as _ap
    if action == "send":                   # the repair run's documents are checked: send them (2026-12-19)
        return {"ok": _ap.send_repaired(user, campaign)}
    state = {"pause": "paused", "resume": "active", "stop": "stopped"}.get(action)
    if not state:
        raise HTTPException(status_code=404, detail="unknown action")
    ok = _ap.set_campaign_state(user, campaign, state)
    from . import pool as _pool
    if ok and state == "active":
        _pool.acquire(user)
    elif ok and not any(cp["state"] == "active" for cp in _ap.status(user).get("campaigns", [])):
        # nothing of theirs is running any more: the standby slot is WIPED and goes back to the pool
        _pool.release_owner(user, "paused/stopped by the user")
    return {"ok": ok}


class BaselineReq(BaseModel):
    kind: str            # resume | cover
    name: str
    b64: str


def _baseline_text(name: str, b64: str) -> str:
    import base64 as _b64
    from . import attach as _at
    blob = _b64.b64decode(b64 or "", validate=False)
    if len(blob) > 8 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="the file is larger than 8 MB")
    text, _note = _at.extract(name, blob)
    return text or ""


@app.post("/api/autopilot/baseline/{campaign}")
def autopilot_baseline(campaign: str, req: BaselineReq, user: str = Depends(require_user)):
    """HIS baseline resume / cover letter for ONE search (Job Scout upload). The Tailor writes from it."""
    from . import autopilot as _ap
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    ok, why = _ap.set_baseline(user, campaign, req.kind, req.name, _baseline_text(req.name, req.b64))
    if not ok:
        raise HTTPException(status_code=400, detail=why)
    return {"ok": True, "kind": req.kind, "name": req.name}


class WorkerBaselineReq(BaseModel):
    worker: str = "twin"
    kind: str
    name: str
    b64: str


@app.post("/api/autopilot/worker/baseline")
def autopilot_worker_baseline(req: WorkerBaselineReq, _w: str = Depends(require_worker)):
    """The same, for a file he sent the Telegram bot: it belongs to his NEWEST search."""
    _main_worker_only(_w)
    from . import autopilot as _ap
    cp = next((_ap.latest_campaign(u) for u in sorted(_ap.USERS) if _ap.latest_campaign(u)), {})
    if not cp:
        raise HTTPException(status_code=409, detail="there is no search yet - run one on Job Scout first")
    ok, why = _ap.set_baseline(cp["owner"], cp["id"], req.kind, req.name, _baseline_text(req.name, req.b64))
    return {"ok": ok, "why": why, "campaign": cp["id"], "query": cp.get("query", "")}


class RouteReq(BaseModel):
    mode: str


@app.post("/api/autopilot/route")
def autopilot_route(req: RouteReq, user: str = Depends(require_user)):
    """auto | home | server - which address the job sites see (the Job Scout switch). The home address is his PC: for the
    main account and the members he named (members.py), each with a switch of their own."""
    from . import autopilot as _ap
    if not _ap.full(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    if not _ap.set_route(user, req.mode):
        raise HTTPException(status_code=400, detail="mode must be one of: auto, home, server")
    return {"ok": True, "route": req.mode}


@app.get("/api/autopilot/item/{item_id}")
def autopilot_item(item_id: str, user: str = Depends(require_user)):
    """The screen behind a two-word FIT / RESULT label: the full reasons, each model's vote, the job's log.
    Owner-checked in item_detail - another account learns nothing, not even that the id exists."""
    from . import autopilot as _ap
    return _ap.item_detail(user, item_id)


@app.post("/api/autopilot/item/{item_id}/skip")
def autopilot_skip(item_id: str, user: str = Depends(require_user)):
    """His Skip on a job the worker is on right now - it moves to the next one within ~20 s."""
    from . import autopilot as _ap
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    return {"ok": _ap.request_skip(user, item_id)}


@app.post("/api/autopilot/item/{item_id}/handoff/auto")
def autopilot_handoff_auto(item_id: str, user: str = Depends(require_user)):
    """'Finish it automatically': the engine fills AND sends this job, visible in the live browser."""
    return autopilot_handoff(item_id, user, auto=True)


@app.post("/api/autopilot/item/{item_id}/handoff")
def autopilot_handoff(item_id: str, user: str = Depends(require_user), auto: bool = False):
    """'Finish it in the live browser': refill this job, stop before Submit, keep it open, wait for him."""
    from . import autopilot as _ap
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    out = _ap.request_handoff(user, item_id, auto=auto is True)
    if out.get("ok") and not _ap.is_main(user):
        from . import pool as _pool
        out["pool"] = _pool.acquire(user)          # a pool user needs their browser for it
    return out


class RejectReq(BaseModel):
    reason: str = ""


@app.post("/api/autopilot/item/{item_id}/reject")
def autopilot_item_reject(item_id: str, req: RejectReq, user: str = Depends(require_user)):
    """His 'I rejected it' - WITH his reason, on any job (also one already sent: the employer said no). Its Pipeline
    card moves to Rejected too. Owner-checked in the one function."""
    from . import autopilot as _ap
    return _ap.reject_by_him(user, item_id, req.reason)


@app.post("/api/autopilot/item/{item_id}/letters")
def autopilot_item_letters(item_id: str, user: str = Depends(require_user)):
    """HIS "Send alt emails" on one job: jobs@/info@, VP or Head, HR and the manager, now. The rules of a letter stay in mailapply."""
    from . import mailrun as _mr
    return _browser_for(user, _mr.one(user, item_id))


class CountryReq(BaseModel):
    country: str = ""


@app.post("/api/autopilot/item/{item_id}/country")
async def autopilot_item_country(item_id: str, req: CountryReq, user: str = Depends(require_user)):
    """HIS "Wrong country resume": the right country is stored and learned, and both documents are written again for it. Nothing is sent."""
    from . import autopilot as _ap, countryfix as _cf, rebuild as _rb
    it = _ap.item_owner(item_id) or {}
    if str(it.get("owner") or "").lower() != str(user).lower():
        raise HTTPException(status_code=404, detail="no such job")
    out = _cf.save(user, it, req.country)
    if not out["ok"]:
        return out
    if not it.get("job_id"):
        return dict(out, redo=False, note="Saved. This job has no documents yet; they will be written for %s." % out["label"])
    if it.get("state") == "working":
        return dict(out, redo=False, note="Saved. Electronic is working on this job right now, so its documents are written again for %s after that." % out["label"])
    ok = _rb.redo(user, it["job_id"])
    return dict(out, redo=ok, note="Both documents are being written again for %s. It takes a few minutes." % out["label"] if ok else
                "Saved for the next jobs of this company. These documents were already sent, or are being written right now, so they stay.")


@app.post("/api/autopilot/item/{item_id}/applied")
def autopilot_item_applied(item_id: str, user: str = Depends(require_user)):
    """His 'I applied it myself' - on ANY job not yet applied, owner-checked (the one server function)."""
    from . import autopilot as _ap
    return _ap.mark_applied_by_him(user, item_id, via="button on the job screen")


class AppliedTextReq(BaseModel):
    text: str = ""
    ids: list[str] | None = None


@app.post("/api/autopilot/worker/applied-by-text")
def autopilot_worker_applied_text(req: AppliedTextReq, ident: str = Depends(require_worker)):
    """'I applied to 87seconds' typed on TELEGRAM -> the same mark_applied_by_him, on ONE match only.
    -> {"matched":[...], "applied": id|null, "why"}"""
    from . import autopilot as _ap, pool as _pool
    owners = sorted(_ap.USERS) if ident == "main" else [o for o in [_pool.owner_for(ident)] if o]
    for o in owners:
        hits = [{"id": i, "title": "", "company": "", "state": ""} for i in (req.ids or [])] or _ap.find_items(o, req.text)
        if not hits:
            continue
        if len(hits) > 1 and not _ap.same_job(hits):
            return {"matched": hits, "applied": None, "why": "%d of your jobs match - which one?" % len(hits)}
        out = _ap.mark_applied_by_him(o, hits[0]["id"], via="Telegram")
        return {"matched": hits[:1], "applied": hits[0]["id"] if out["ok"] else None, "why": out["why"]}
    return {"matched": [], "applied": None, "why": "no job of yours matches those words"}


@app.post("/api/autopilot/item/{item_id}/handoff/{outcome}")
def autopilot_handoff_end(item_id: str, outcome: str, user: str = Depends(require_user)):
    """His 'I submitted it' / 'Give up' while the filled form waits for him in the live browser."""
    from . import autopilot as _ap
    if outcome not in ("submitted", "gave_up"):
        raise HTTPException(status_code=404, detail="unknown outcome")
    return {"ok": _ap.end_handoff(user, item_id, outcome)}


@app.post("/api/autopilot/worker/resolve")
def autopilot_resolve(req: WorkerReq, _w: str = Depends(require_worker)):
    """The employer's OWN posting for a job a board listed - from our ATS index (resolve.py)."""
    from . import resolve as _rs
    it = _ap_item_held(req, _w)
    return _rs.employer_posting(it.get("title", ""), it.get("company", ""), location=it.get("location", ""))


@app.post("/api/autopilot/worker/pause")
def autopilot_worker_pause(req: WorkerReq, _w: str = Depends(require_worker)):
    from . import autopilot as _ap
    _ap_scoped(_w, req.item)
    return {"ok": _ap.worker_pause(req.worker, req.item, req.why)}


@app.get("/api/autopilot/worker/answers")
def autopilot_worker_answers(_w: str = Depends(require_worker)):
    """What the autopilot has LEARNED (uploaded by the twin) - `python ship.py` merges it into candidate.md."""
    _main_worker_only(_w)
    import json as _json
    from . import autopilot as _ap
    try:
        return _json.loads(_ap.read_log("answers_json").decode("utf-8", "replace") or "{}")
    except ValueError:
        return {"ok": False, "why": "the twin has not uploaded its answers yet", "answers": []}


@app.post("/api/autopilot/worker/requeue")
def autopilot_worker_requeue(req: WorkerReq, _w: str = Depends(require_worker)):
    """A parked job continues once his answers have arrived (snapshot.py: save -> learn -> continue)."""
    from . import autopilot as _ap
    _ap_scoped(_w, req.item)
    return {"ok": _ap.requeue(req.worker, req.item, req.why)}


@app.post("/api/autopilot/worker/confirm")
def autopilot_worker_confirm(req: WorkerReq, _w: str = Depends(require_worker)):
    """The postmortem: a saved page shows the SITE's confirmation -> the card is APPLIED (worker token only)."""
    from . import autopilot as _ap
    _ap_scoped(_w, req.item)
    return {"ok": _ap.confirm_applied(req.worker, req.item, req.why)}


@app.post("/api/autopilot/worker/claim")
def autopilot_claim(req: WorkerReq, _w: str = Depends(require_worker)):
    from . import autopilot as _ap, pool as _pool
    # WHOSE JOBS is decided by the TOKEN, not by anything the worker says (2026-12-13, the standby pool)
    name = req.worker[:60]
    if (_w != "main") != name.startswith("slot") or (_w != "main" and not name.startswith(_w + ":")):
        # a slot's worker NAME carries its slot (slot1:twin), so a release can re-queue exactly its jobs
        raise HTTPException(status_code=400, detail="worker name must be %s" % ("'<slot>:<name>'" if _w != "main" else "not slot-prefixed"))
    _ap.heartbeat(name, note="claiming")
    if req.fresh:
        _ap.release_own(name)
    owners = sorted(_ap.USERS) if _w == "main" else [o for o in [_pool.owner_for(_w)] if o]
    return _ap.claim(name, owners=owners, mail=req.note == "letters" and bool(owners) and _ap.letters(owners[0]), site=req.why == "web search")


@app.post("/api/autopilot/worker/heartbeat")
def autopilot_heartbeat(req: WorkerReq, _w: str = Depends(require_worker)):
    from . import autopilot as _ap
    _ap.heartbeat(req.worker, req.item, req.note)
    return {"ok": True}


@app.get("/api/autopilot/worker/mailboxes")
def autopilot_mailboxes(_w: str = Depends(require_worker)):
    """The same for `python ship.py`, printed after every release."""
    _main_worker_only(_w)
    from . import members as _mb
    return {"boxes": _mb.check()}


@app.post("/api/autopilot/worker/home")
def autopilot_home(req: WorkerReq, _w: str = Depends(require_worker)):
    """The twin's measurement of the home bridge (Tailscale through his PC) - shown on Job Scout."""
    _main_worker_only(_w)
    from . import autopilot as _ap
    _ap.home_bridge(req.worker, req.home or {})
    return {"ok": True}


@app.post("/api/autopilot/worker/report")
def autopilot_report(req: WorkerReq, _w: str = Depends(require_worker)):
    from . import autopilot as _ap
    _ap_scoped(_w, req.item)
    return _ap.report(req.worker, req.item, req.state, req.stage, req.why, req.score, req.job_id, req.line, epoch=req.epoch, kind=req.kind)


@app.post("/api/autopilot/worker/qualify")
async def autopilot_qualify(req: WorkerReq, _w: str = Depends(require_worker)):
    """The DECISION is made here, deterministically, from the models' scores (qualify.py)."""
    from . import qualify as _q, llm_meter as _lm, autopilot as _ap, members as _mb
    it = _ap_item_held(req, _w)
    _lm.set_current_user(it.get("owner", ""), lane="electronic")   # the item OWNER's budget, Electronic's lane
    # THE SEARCH'S ENGAGEMENT GOES WITH IT (2026-12-18): a contract search refuses a posting that says
    # permanent, and the reverse - by code, from the campaign's own params.
    mode = str(_ap.campaign_params(it.get("campaign", "")).get("engagement") or "any")
    # HIS CONTRACT TERMS HAVE ONE HOME, the profile bank: a candidate.md without the section (his own is
    # hand-written) gets the bank's section appended, so the code gate sees what he answered on the site.
    prof = req.profile if isinstance(req.profile, str) else ""
    if "## contract_preferences" not in prof:
        from . import profiles as _prof
        prof += _prof.contract_section(it.get("owner", ""))
    # THE SAME JOB AGAIN? Asked before any model is paid (samejob.py)
    import asyncio as _aio
    from . import samejob as _sj
    same = await _aio.to_thread(_sj.check, it, req.jd_text)
    if same:
        return {"verdict": "rejected", "why": same, "rule": "one job, one application", "votes": [], "domain": [], "qv": _q.QUALIFIER_V, "engagement": {}, "track": ""}
    return await _q.qualify(it.get("title", ""), it.get("company", ""), req.jd_text, prof,
                            engagement_mode=mode, location=it.get("location", ""),
                            owner_rules=_ap.is_main(it.get("owner", "")), own=_mb.rules(it.get("owner", "")), url=it.get("url", ""),
                            lessons=_focus(prof, _lessons_for(it.get("owner", ""))))


def _focus(prof: str, lessons: dict) -> dict:
    """What he looks for NOW (candidate.md ## job_focus), in front of every scoring model."""
    from . import usjob as _us
    f = _us.presence(prof, "job_focus")
    if not f:
        return lessons
    return dict(lessons or {}, block="\n\nWHAT HE LOOKS FOR NOW, in his words. It OVERRIDES the calibration above. WANTS: %s. DOES NOT WANT (score 3 or lower): %s." % (
        f.get("wants", "-"), f.get("does_not_want", "-")) + str((lessons or {}).get("block") or ""))


def _lessons_for(owner: str) -> dict:
    """His lessons for the qualifier; a broken store is no lessons, never a failed qualify."""
    try:
        from . import lessons as _les
        return _les.for_owner(owner)
    except Exception as e:
        print('{"evt": "lessons_unreadable", "err": "%s"}' % type(e).__name__, flush=True)
        return {}


class LessonForgetReq(BaseModel):
    key: str


class AccountBaselineReq(BaseModel):
    name: str
    b64: str
    country: str = ""              # "" = the main one, "IL" = the one for jobs in Israel


@app.post("/api/autopilot/worker/account-baseline")
def autopilot_account_baseline(req: AccountBaselineReq, _w: str = Depends(require_worker)):
    """HIS baseline resume, pushed by `python ship.py` from agent/userdata/baseline_resume.* (gitignored). Main worker
    token only; stored for every main account. Returns what was stored, or the reason it was refused."""
    import base64 as _b64
    from . import autopilot as _ap, baseline as _bl, electronic as _el
    _main_worker_only(_w)
    blob = _b64.b64decode(req.b64 or "")
    if len(blob) > 8 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="larger than 8 MB")
    text, _kind = _el.extract_text(req.name, blob)
    try:
        return {o: _bl.save(o, req.name, text, req.country) for o in sorted(_ap.USERS)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/electronic/rebuild")
def electronic_rebuild_status(user: str = Depends(require_user)):
    """How many of HIS unsent cards still carry old documents, and the rebuild's progress."""
    from . import rebuild as _rb
    return _rb.status(user)


@app.post("/api/electronic/rebuild")
async def electronic_rebuild_start(user: str = Depends(require_user)):
    """Rebuild every stale, unsent card of THIS account now (rebuild.py) - in the background, nothing is sent."""
    import asyncio as _aio
    from . import rebuild as _rb
    _rb.request(user)
    _rb.start(user)                  # holds a STRONG reference to the task (a bare create_task can be collected)
    await _aio.sleep(0)
    return _rb.status(user)


@app.post("/api/electronic/rebuild/card/{job_id}")
async def electronic_rebuild_card(job_id: str, user: str = Depends(require_user)):
    """One card of his, written again from today's CV. Nothing is sent, the card stays in its column."""
    import asyncio as _aio
    from . import rebuild as _rb
    ok = _rb.redo(user, job_id)
    await _aio.sleep(0)
    return {"ok": ok}


@app.get("/api/electronic/rebuild/log")
def electronic_rebuild_log(user: str = Depends(require_user)):
    """The rebuild's whole log for THIS account, as a download."""
    from fastapi.responses import Response
    from . import rebuild as _rb
    body = _rb.read_log(user) or "(the rebuild has not run for this account yet)\n"
    return Response(body, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="rebuild-%s.log"' % time.strftime("%Y%m%d-%H%M")})


@app.get("/api/autopilot/lessons")
def autopilot_lessons(user: str = Depends(require_user)):
    """What Electronic learned from HIS rejections (each account sees only its own)."""
    from . import lessons as _les
    from . import whyno as _w
    return {"lessons": _les.list_for(user), "rules": _w.rules_for(user, off=True)}


class RuleReq(BaseModel):
    kind: str
    value: str
    off: bool = True


@app.post("/api/autopilot/lessons/rule")
def autopilot_lessons_rule(req: RuleReq, user: str = Depends(require_user)):
    """He switches one learned rule off or on (each account only its own)."""
    from . import whyno as _w
    return {"ok": _w.switch(user, req.kind[:20], req.value[:80], req.off)}


@app.post("/api/autopilot/lessons/study")
async def autopilot_lessons_study(user: str = Depends(require_user)):
    """The daily study of the rejections of this account, now. It runs in the background and writes the log "What it learned"."""
    import asyncio as _aio
    from . import autopilot as _ap, whyno as _w
    if not _ap.full(user):
        raise HTTPException(status_code=403, detail="the study is not part of this account")
    if _w._BUSY.locked():
        return {"ok": False, "why": "a study is running already"}
    _STUDY.append(_aio.create_task(_w.run(only="" if _ap.is_main(user) else user.lower())))
    del _STUDY[:-3]
    return {"ok": True}


_STUDY: list = []                # a task nobody holds can be collected while it runs


@app.post("/api/autopilot/lessons/forget")
def autopilot_lessons_forget(req: LessonForgetReq, user: str = Depends(require_user)):
    from . import lessons as _les
    return {"ok": _les.forget(user, req.key)}


@app.post("/api/autopilot/worker/fresh-docs")
async def autopilot_fresh_docs(req: WorkerReq, _w: str = Depends(require_worker)):
    """The last question before a job is sent: are its documents today's and headed with the person's name? Redone here if not."""
    from . import rebuild as _rb
    from . import mailrun as _mr
    it = _ap_scoped(_w, req.item) if _mr.is_mine(req.worker, req.item) else _ap_item_held(req, _w)      # a letters job is held in its own table
    return await _rb.fresh(it["owner"], it)


@app.post("/api/autopilot/worker/tailor")
async def autopilot_tailor(req: WorkerReq, _w: str = Depends(require_worker)):
    """The SAME Tailor he uses, for the item's owner: the documents and the Pipeline row are his."""
    from . import electronic as _el, llm_meter as _lm
    it = _ap_item_held(req, _w)
    _lm.set_current_user(it.get("owner", ""), lane="electronic")
    # THE POSTING'S OWN IDENTITY GOES WITH IT (2026-12-11): the Tailor was handed bare text, so the
    # documents came out "employer not named, role -" from a 511-char scrape. Title, employer and
    # URL are facts the queue already holds; a thin scrape is padded with them, never invented.
    from . import jd_ingest as _ji
    text = (req.jd_text or "").strip()
    if len(text) < 400:
        text = ("Job title: %s\nEmployer: %s\nPosting: %s\n\n%s"
                % (it.get("title", ""), it.get("company", ""), it.get("url", ""), text)).strip()
    jd = _ji.from_text(text, title=it.get("title", ""), company=it.get("company", ""), url=it.get("url", ""))
    if not jd.get("location") and it.get("location"):
        jd["location"] = it["location"]              # the queue knows where the job is: US/Canada is decided from it
    # 'Remote' NAMES NO PLACE (2026-12-20, Bask Health: "Remote" on the board, "New York, New York, United States" on
    # the posting): ask the posting's own ATS where it is, so a US job gets his US paragraph and address.
    _loc2 = await _ji.posting_location(jd.get("location") or "", it.get("url", ""), title=it.get("title", ""), company=it.get("company", ""), text=text)
    if _loc2 and _loc2 != (jd.get("location") or ""):
        jd["location"] = _loc2
    from . import countryfix as _cf
    jd["location"] = _cf.of(item=it["id"]).get("place") or _cf.place(it["owner"], it.get("company", ""), jd.get("location") or it.get("location", ""), text, it.get("title", ""))
    # A US JOB'S FORMS get his US contact block (region). The LETTER's US/Canada paragraph is printed by
    # electronic.generate itself, word for word (2026-12-19) - no longer handed to a model to paraphrase.
    from . import usjob as _us
    reg = _us.region(jd.get("location") or it.get("location", ""), text, it.get("title", ""))       # 'US' / 'IL' / '' (his contact block per country)
    answers = None
    # THE BASELINE OF THIS SEARCH (2026-12-13): his own resume leads the profile, his cover letter is the voice.
    from . import autopilot as _ap0
    prof, extra, evidence = _ap0.baseline_tailor_inputs(_ap0.baseline_campaign(it.get("campaign", ""), it.get("id", "")),
                                                        req.profile, _us.country(jd.get("location") or "", text, it.get("title", "")))
    if extra:
        answers = dict(answers or {}, **extra)
    # RE-TAILORED IN PLACE (2026-12-19, the repair): a job that already has documents gets them rebuilt in
    # ITS OWN folder - same Pipeline card, the bad files replaced - never a second card beside the old one.
    _jid = str(it.get("job_id") or "")
    if _jid and not os.path.isdir(_el.job_dir(it["owner"], _jid)):
        _jid = ""
    g = _el.GenerateReq(jd=jd, profile=prof, cover_format=req.cover_format or "top5", answers=answers,
                        evidence=evidence or None, job_id=_jid, item=it["id"])
    out = await _el.generate(g, _user=it["owner"])
    files = []
    try:
        files = sorted(os.listdir(_el.job_dir(it["owner"], out.get("job_id", ""))))
    except Exception:
        files = []
    return {"job_id": out.get("job_id", ""), "files": files, "warnings": out.get("warnings", []),
            "region": reg}


class WorkerAttachReq(BaseModel):
    worker: str = "twin"
    item: str
    name: str
    b64: str
    label: str = ""


@app.post("/api/autopilot/worker/attach")
def autopilot_attach(req: WorkerAttachReq, _w: str = Depends(require_worker)):
    """The proof, ON THE CARD: the final screen and the engine's log of what it answered."""
    import base64 as _b64
    from . import attach as _att, autopilot as _ap, electronic as _el, tracker as _tr
    it = _ap_scoped(_w, req.item)
    if not it.get("job_id") or it.get("worker") != req.worker[:60]:
        raise HTTPException(status_code=409, detail="this worker does not hold a tailored item by that id")
    try:
        blob = _b64.b64decode(req.b64, validate=True)
        meta = _att.save(_el.job_dir(it["owner"], it["job_id"]), req.name, blob)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)[:200])
    return {"ok": bool(_tr.record_attachment(it["job_id"], meta, label=req.label[:120])), "name": meta.get("name")}


@app.get("/api/autopilot/worker/artifact/{item}/{filename}")
def autopilot_artifact(item: str, filename: str, _w: str = Depends(require_worker)):
    from . import autopilot as _ap, electronic as _el
    it = _ap_scoped(_w, item)
    if not it.get("job_id"):
        raise HTTPException(status_code=404, detail="no documents for that item")
    if filename == "application.pdf":                 # letter + CV in one PDF, for a form with one upload box
        from fastapi.responses import Response as _Resp
        try:
            return _Resp(content=_el.one_file(it["owner"], it["job_id"]), media_type="application/pdf")
        except (OSError, ValueError) as e:
            raise HTTPException(status_code=404, detail="the two PDFs could not be joined: %s" % str(e)[:120])
    return _el.artifact(it["job_id"], filename, email=it["owner"])


# ============================================================== THE STANDBY POOL (pool.py, 2026-12-13)
@app.get("/api/autopilot/worker/kit")
def autopilot_worker_kit(_w: str = Depends(require_worker)):
    """A standby slot asks: whom do I work for, with which facts? Only that leaseholder's own data."""
    from . import pool as _pool
    if _w == "main":
        raise HTTPException(status_code=403, detail="his worker reads candidate.md, not a kit")
    return _pool.kit(_w)


@app.get("/api/autopilot/pool/desired")
def autopilot_pool_desired(_w: str = Depends(require_worker)):
    """The twin's host agent (master token only): which slots to run, which to WIPE. No e-mail addresses."""
    _main_worker_only(_w)
    from . import pool as _pool
    # + HIS restart button (2026-12-14): {"id","what"} for the host agent to run, or null
    return {"slots": _pool.desired(), "restart": _pool.pending_restart()}


class PoolWipedReq(BaseModel):
    slot: str


@app.post("/api/autopilot/pool/wiped")
def autopilot_pool_wiped(req: PoolWipedReq, _w: str = Depends(require_worker)):
    """The host agent removed that slot's containers, volumes and files - only now may it be reused."""
    _main_worker_only(_w)
    from . import pool as _pool
    return {"ok": _pool.wiped(req.slot)}


class PoolMetricsReq(BaseModel):
    host: dict = {}
    containers: list = []
    dirs: dict = {}


@app.post("/api/autopilot/pool/metrics")
def autopilot_pool_metrics(req: PoolMetricsReq, _w: str = Depends(require_worker)):
    """The host agent's measurement of every jhw-ap-* container (master token only)."""
    _main_worker_only(_w)
    from . import pool as _pool
    return _pool.save_metrics({"host": req.host, "containers": req.containers, "dirs": req.dirs})


class PoolLogReq(BaseModel):
    slot: str
    lease: str
    kind: str
    b64: str = ""


@app.post("/api/autopilot/pool/logs")
def autopilot_pool_logs(req: PoolLogReq, _w: str = Depends(require_worker)):
    """A slot's log tail, from the host agent (master token only). Filed under the LEASEHOLDER of THAT lease;
    a lease that is no longer current is refused, so the previous user's lines never reach the next one."""
    _main_worker_only(_w)
    import base64 as _b64
    from . import autopilot as _ap, pool as _pool
    owner = _pool.holder(req.slot, req.lease)
    if not owner:
        return {"ok": False, "why": "not the current lease of that slot"}
    try:
        data = _b64.b64decode(req.b64 or "", validate=False)
    except Exception:
        raise HTTPException(status_code=400, detail="b64 does not decode")
    return _ap.save_user_log(owner, req.kind, data)


class PoolRestartedReq(BaseModel):
    id: str
    ok: bool
    out: str = ""


@app.post("/api/autopilot/pool/restarted")
def autopilot_pool_restarted(req: PoolRestartedReq, _w: str = Depends(require_worker)):
    """The host agent ran his restart request: ok/failed and its last output lines."""
    _main_worker_only(_w)
    from . import pool as _pool
    return {"ok": _pool.restarted(req.id, req.ok, req.out)}


class RestartReq(BaseModel):
    what: str


@app.post("/api/autopilot/restart")
def autopilot_restart(req: RestartReq, user: str = Depends(require_user)):
    """The restart button: worker | browser | all. The main account: his stack on the twin. A member: the private browser they hold, never more."""
    from . import autopilot as _ap, pool as _pool
    if not _ap.full(user):
        raise HTTPException(status_code=403, detail="only the owner of the twin may restart it")
    if _ap.is_main(user):
        out = _pool.request_restart(req.what, user)
    else:
        slot = _pool.slot_of(user)
        if not slot or req.what not in _pool.RESTART_WHAT:
            raise HTTPException(status_code=409, detail="you hold no browser right now, press Start or Resume first" if not slot else "this part is restarted by the owner")
        out = _pool.request_restart("%s:%s" % (slot, req.what), user, target=user)
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("why") or "refused")
    return out


@app.get("/api/autopilot/restart")
def autopilot_restart_view(user: str = Depends(require_user)):
    from . import autopilot as _ap, pool as _pool
    if not _ap.full(user):
        raise HTTPException(status_code=403, detail="only the owner of the twin may restart it")
    return {"restart": _pool.restart_view("" if _ap.is_main(user) else (_pool.slot_of(user) or "none") + ":")}


class SkipTextReq(BaseModel):
    text: str


class WorkerMailReq(BaseModel):
    worker: str = "twin"
    item: str
    to: list[str] = []
    guessed: bool = True
    name: str = ""
    phone: str = ""
    gone: bool = False


@app.post("/api/autopilot/worker/email")
def autopilot_worker_email(req: WorkerMailReq, _w: str = Depends(require_worker)):
    """APPLY BY EMAIL (his order, 2026-12-24): this job's resume and cover letter from his mailbox. His worker only."""
    _full_worker_only(_w)
    from . import mailapply as _ma
    it = _ap_scoped(_w, req.item)
    from . import mailrun as _mr
    if (it.get("state") != "working" or it.get("worker") != req.worker[:60]) and not _mr.is_mine(req.worker, req.item):
        raise HTTPException(status_code=409, detail="this worker does not hold that item")
    from . import rebuild as _rb
    old = _rb.old_papers(str(it.get("owner") or "").lower(), it.get("job_id") or "")
    if old:
        return {"ok": False, "why": "its documents are from an old CV (%s)" % old[0]}
    return _ma.send(dict(it, gone=req.gone), [str(x)[:200] for x in req.to[:4]], bool(req.guessed), name=req.name[:80], phone=req.phone[:40])


class WorkerPeopleReq(BaseModel):
    worker: str = "twin"
    item: str
    people: list[dict] = []
    nobody: dict = {}
    profiles: list[dict] = []        # everybody who was proven, also without an email address: for his LinkedIn messages
    name: str = ""
    phone: str = ""
    gone: bool = False


@app.post("/api/autopilot/worker/email-people")
def autopilot_worker_email_people(req: WorkerPeopleReq, _w: str = Depends(require_worker)):
    """The three letters to people (VP or Head, HR, manager) of a job whose general mail went out. His worker only."""
    _full_worker_only(_w)
    from . import mailapply as _ma
    it = _ap_scoped(_w, req.item)
    from . import mailrun as _mr
    if (it.get("state") != "working" or it.get("worker") != req.worker[:60]) and not _mr.is_mine(req.worker, req.item):
        raise HTTPException(status_code=409, detail="this worker does not hold that item")
    from . import linkedin as _li
    try:
        n = _li.record(it, req.profiles or req.people)
        if n:
            from . import autopilot as _ap
            with _ap._lock, _ap._con() as c:
                _ap._event(c, it["id"], it.get("campaign", ""), "LINKEDIN: %d responsible person(s) found, the messages are ready in this job" % n)
    except Exception as e:
        print('{"service": "jhw-web", "evt": "linkedin_record", "err": "%s"}' % type(e).__name__, flush=True)
    if _li.only_search(req.worker, req.item):                 # his "Find them on LinkedIn": nobody is mailed
        return {"sent": 0, "why": ""}
    return _ma.send_people(dict(it, gone=req.gone), req.people[:3], {str(k)[:10]: str(v) for k, v in list(req.nobody.items())[:3]}, name=req.name[:80], phone=req.phone[:40])


class PeopleReq(BaseModel):
    item: str = ""
    kind: str = "search"
    round: int = 0
    uses: int = 3
    prompt: str = ""
    not_model: str = ""
    key: str = ""
    result: dict = {}
    by: dict = {}
    lines: list[str] = []


@app.post("/api/autopilot/worker/people-search")
async def autopilot_people_search(req: PeopleReq, _w: str = Depends(require_worker)):
    """One AI web search for the people a letter goes to (people_search.py). His worker only: it is paid."""
    _full_worker_only(_w)
    from . import llm_meter as _lm, people_search as _ps
    it = _ap_scoped(_w, req.item)
    _lm.set_current_user(it.get("owner", ""), lane="electronic")
    try:
        return await _ps.ask(req.model_dump())
    except _lm.BudgetExceeded as e:
        raise HTTPException(status_code=429, detail=str(e), headers={"Retry-After": "3600"})


@app.post("/api/autopilot/worker/people-cache")
def autopilot_people_cache(req: PeopleReq, _w: str = Depends(require_worker)):
    _full_worker_only(_w)
    from . import people_search as _ps
    return _ps.cache_get(req.key)


@app.post("/api/autopilot/worker/people-done")
def autopilot_people_done(req: PeopleReq, _w: str = Depends(require_worker)):
    _full_worker_only(_w)
    from . import people_search as _ps
    _ap_scoped(_w, req.item)
    _ps.finished(req.item, req.key, req.result, req.by, req.lines)
    return {"ok": True}


@app.post("/api/autopilot/worker/gone")
def autopilot_worker_gone(req: WorkerReq, _w: str = Depends(require_worker)):
    """There is no job behind the link any more (flows/gone.py). -> {did: letters | rejected}"""
    from . import mailrun as _mr
    _ap_item_held(req, _w)
    return {"did": _mr.gone(req.worker, req.item, req.why, req.job_id)}


@app.post("/api/autopilot/worker/employer")
def autopilot_worker_employer(req: WorkerReq, _w: str = Depends(require_worker)):
    """The employer an agency's posting had hidden (employer_mail.uncover). His worker only."""
    _full_worker_only(_w)
    from . import mailrun as _mr
    _ap_scoped(_w, req.item)
    return {"ok": _mr.employer(req.worker, req.item, req.why)}


@app.post("/api/autopilot/worker/mail-done")
def autopilot_worker_mail_done(req: WorkerReq, _w: str = Depends(require_worker)):
    """One job of a letters run is finished (mailrun.py). His worker only."""
    _full_worker_only(_w)
    from . import mailrun as _mr
    _ap_scoped(_w, req.item)
    from . import linkedin as _li
    ok = _li.finish(req.worker, req.item) or _mr.finish(req.worker, req.item, req.state, req.why)
    from . import autopilot as _ap, mailapply as _ma
    with _ap._lock, _ap._con() as c:
        return {"ok": ok, "mails": _ma.status_of(c, req.item)["mails"]}         # for the message on Telegram


@app.post("/api/autopilot/alt-email/{action}")
def autopilot_alt_email(action: str, user: str = Depends(require_user)):
    """His buttons 'Restart alt email' (preview, start, stop) and 'Send all missing emails' (missing-preview, missing-start, missing-start-all = also jobs whose form went out)."""
    from . import autopilot as _ap, mailrun as _mr
    if not _ap.letters(user):
        raise HTTPException(status_code=403, detail="connect your email first: Connections, My email")
    if action not in ("preview", "start", "stop", "missing-preview", "missing-start", "missing-start-all"):
        raise HTTPException(status_code=404, detail="unknown action")
    if action.startswith("missing"):
        return _browser_for(user, _mr.fill(user, dry=action == "missing-preview", sent=action.endswith("all")), action != "missing-preview")
    return _mr.stop(user) if action == "stop" else _browser_for(user, _mr.start(user, dry=action == "preview"), action == "start")


@app.post("/api/autopilot/worker/send-repaired")
def autopilot_worker_send_repaired(_w: str = Depends(require_worker)):
    """'send' typed on Telegram: the repaired applications that wait for his word go out. -> how many jobs that is."""
    _main_worker_only(_w)
    from . import autopilot as _ap
    return {"queued": sum(_ap.send_all_repaired(o) for o in sorted(_ap.USERS))}


class ConsentReq(BaseModel):
    action: str = "status"
    confirm: str = ""


def _consent_action(owner: str, req: ConsentReq, channel: str) -> dict:
    from . import autopilot as _ap
    if req.action not in ("on", "off", "status"):
        raise HTTPException(status_code=400, detail="on, off or status")
    if req.action == "on" and req.confirm.strip().lower() != "yes":
        raise HTTPException(status_code=400, detail="automatic sending needs an explicit yes")
    return _ap.consent(owner) if req.action == "status" else _ap.set_consent(owner, req.action == "on", channel)


@app.post("/api/autopilot/consent")
def autopilot_consent(req: ConsentReq, user: str = Depends(require_user)):
    """The switch on Job Scout: automatic sending for the signed-in account, stored with its time, taken back at any moment."""
    from . import autopilot as _ap
    if not _ap.allowed(user):
        raise HTTPException(status_code=403, detail="the autopilot is not enabled for this account")
    return _consent_action(user, req, "website")


@app.post("/api/autopilot/worker/consent")
def autopilot_worker_consent(req: ConsentReq, _w: str = Depends(require_worker)):
    """'auto on' / 'auto off' typed on HIS Telegram: his account only, never a pool user's."""
    _main_worker_only(_w)
    from . import autopilot as _ap
    got = [_consent_action(o, req, "telegram") for o in sorted(_ap.USERS)]
    return dict(got[0], waiting=sum(int(g.get("waiting") or 0) for g in got)) if got else {"on": False}


@app.post("/api/autopilot/worker/ticks")
def autopilot_worker_ticks(ident: str = Depends(require_worker)):
    """'ticks' typed on Telegram: his applications that wait only for a captcha, one after another in the live browser."""
    from . import autopilot as _ap, pool as _pool
    owners = sorted(_ap.USERS) if ident == "main" else [o for o in [_pool.owner_for(ident)] if o]
    return {"queued": sum(_ap.start_ticks(o) for o in owners)}


@app.post("/api/autopilot/ticks")
def autopilot_ticks(user: str = Depends(require_user)):
    """The same from the site, for every account."""
    from . import autopilot as _ap
    return {"queued": _ap.start_ticks(user)}


@app.post("/api/autopilot/worker/skip-by-text")
def autopilot_worker_skip_text(req: SkipTextReq, ident: str = Depends(require_worker)):
    """'skip the 87seconds job' typed on TELEGRAM: the bot (worker token) resolves it against the token's
    owner's OWN jobs with the SAME autopilot.find_items the web chat uses, and skips only on ONE match.
    -> {"matched":[{id,title,company,state}], "skipped": id|null, "why"}"""
    from . import autopilot as _ap, pool as _pool
    owners = sorted(_ap.USERS) if ident == "main" else [o for o in [_pool.owner_for(ident)] if o]
    if not owners:
        return {"matched": [], "skipped": None, "why": "this stack has no user right now"}
    hits = [(o, x) for o in owners for x in _ap.find_items(o, req.text)]
    m = [x for _o, x in hits]
    if len(m) != 1:
        return {"matched": m, "skipped": None,
                "why": "no job of yours matches those words" if not m else "%d jobs match - say which one" % len(m)}
    out = _ap.skip_item(hits[0][0], m[0]["id"], via="Telegram")
    return {"matched": m, "skipped": m[0]["id"] if out["ok"] else None, "why": out["why"]}


class RejectTextReq(BaseModel):
    text: str = ""
    reason: str | None = None
    ids: list[str] | None = None


@app.post("/api/autopilot/worker/reject-by-text")
def autopilot_worker_reject_text(req: RejectTextReq, ident: str = Depends(require_worker)):
    """'reject 87seconds - French jobs' typed on TELEGRAM: the SAME autopilot.reject_by_text the web chat uses.
    -> {"matched","rejected":[ids],"needs_reason","reason","rule_saved":[langs],"vetoable":[...],"why"}.
    ids = reject exactly those (the bot's pending reason / 'yes, reject them all'), owner-checked."""
    from . import autopilot as _ap, pool as _pool
    owners = sorted(_ap.USERS) if ident == "main" else [o for o in [_pool.owner_for(ident)] if o]
    empty = {"matched": [], "rejected": [], "needs_reason": False, "reason": None, "rule_saved": [], "vetoable": []}
    if not owners:
        return dict(empty, why="this stack has no user right now")
    if req.ids:
        for o in owners:
            r = _ap.reject_by_text(o, "", reason=req.reason, ids=req.ids, via="Telegram")
            if r["matched"]:
                return r
        return dict(empty, why="none of those jobs is yours")
    found = [(o, _ap.find_items(o, req.text)) for o in owners]
    found = [(o, h) for o, h in found if h]
    if not found:
        return dict(empty, why="no job of yours matches those words")
    return _ap.reject_by_text(found[0][0], req.text, reason=req.reason, via="Telegram")


# THE LIVE BROWSER (novnc.py): /novnc/* -> the autopilot's Chromium on the twin, over the VPC,
# for a signed-in autopilot account only. Mounted here, BEFORE serve.py's SPA catch-all.
try:
    from .novnc import router as _novnc_router
    app.include_router(_novnc_router)
except Exception as _e:
    print('{"evt":"novnc_init","result":"error","err":"%s"}' % repr(_e)[:160], flush=True)


# PUBLIC BY DESIGN (2026-12-10): the attribution our sources' licences (CC BY, ODbL, MIT, Apache)
# require us to show EVERYONE - signed in or not. Static, no user data, no cost. Named in
# authz_audit.PUBLIC_OK and the wallet test, so adding it was a deliberate act, not a missing guard.
@app.get("/api/credits")
def public_credits():
    from . import credits
    return credits.public()

@app.get("/api/scout/status")
def scout_status(user: str = Depends(require_user)):
    """Per source and per ATS: last updated, updating now, % and ETA (datastatus.py)."""
    from . import datastatus
    return datastatus.snapshot()

@app.post("/api/apply")
def do_apply(req: ApplyReq, user: str = Depends(require_user)):
    if not req.confirm:
        return {"status": "needs_confirmation",
                "message": "Human gate: confirm before the Apply Driver submits.",
                "job_id": req.job_id}
    # v0.1: simulated step log. Real path = the LLM-driven agent driving the ATS (next phase).
    steps = [
        "read DOM - detected multi-step ATS form",
        "map fields to verified profile data",
        "fill name / email / experience (from evidence)",
        "attach truth-gated resume.pdf",
        "answer screening questions (grounded)",
        "SUBMITTED - captured confirmation number",
    ]
    return {"status": "submitted", "job_id": req.job_id, "steps": steps,
            "note": "v0.1 simulated. Real submit runs through the LLM-driven apply agent."}
