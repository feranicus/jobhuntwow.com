#!/usr/bin/env python3
"""SIGN-UP IS OPEN, so "signed in" means "anybody". Two doors asked for nothing more (found 1 Jan 2027):

  1. the Tailor page's link reader opened any address for him, also this server's own neighbours, and gave back the text;
  2. a card of the board could be read, moved, re-read and its notes deleted by every account that knew its id.

Real app, real requests, no network: the "internal service" is a small server on this machine.
"""
import asyncio
import http.server
import os
import socket
import sys
import tempfile
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(ROOT, "backend"))
_T = tempfile.mkdtemp(prefix="jhwstranger")
os.environ.update(JHW_TRACKER_DB=os.path.join(_T, "t.sqlite"), DATA_DIR=_T, EVENTS_LOG=os.path.join(_T, "e.log"))
FAILS, HITS = [], []
MARK = "only-for-the-inside"
PAGE = ("<title>x</title><p>" + ("Job description. Responsibilities: you will run the team. Requirements: experience and skills. Qualifications. %s. " % MARK) * 6).encode()


def ck(cond, msg, detail=""):
    print(("  ok    " if cond else "  FAIL  ") + msg + (("   [%s]" % (detail,)) if detail != "" else ""))
    if not cond:
        FAILS.append(msg)


class Inside(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        HITS.append(self.path)
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGE)

    def log_message(self, *a):
        pass


def main() -> int:
    from fastapi.testclient import TestClient
    from app.main import app
    from app.auth import require_user
    from app import autopilot as AP, electronic as E, jd_ingest as J, netguard as N, tracker as T
    srv = http.server.HTTPServer(("127.0.0.1", 0), Inside)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_port
    who = [""]
    app.dependency_overrides[require_user] = lambda: who[0]
    c = TestClient(app)
    T.init()

    print("[strangers] the link reader opens the open internet only")
    who[0] = "stranger@example.net"
    old_ports, N.PORTS = N.PORTS, (80, 443, port)          # so that the ADDRESS is what refuses here, not the port
    try:
        r = c.post("/api/electronic/jd", json={"url": "http://127.0.0.1:%d/a" % port})
        ck(MARK not in r.text and r.json().get("status") == "error" and not HITS, "an address of this machine is not opened", (r.json().get("status"), HITS))
        g = asyncio.run(E._fetch_link("http://localhost:%d/b" % port))
        ck(not g["ok"] and MARK not in g["text"] and not HITS, "a name that leads inside is not opened either (evidence link)", (g["note"], HITS))
    finally:
        N.PORTS = old_ports
    g = asyncio.run(E._fetch_link("http://127.0.0.1:%d/c" % port))
    ck(not g["ok"] and not HITS, "another port than 80 and 443 is no web page", g["note"])
    bad = ("127.0.0.1", "10.0.0.1", "172.18.0.4", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "::1", "fd00::1", "fe80::1", "::ffff:127.0.0.1", "::ffff:169.254.169.254", "2002:7f00:1::", "224.0.0.1", "no-address", "")
    ck([a for a in bad if N.public_ip(a)] == [], "no inside address counts as public", [a for a in bad if N.public_ip(a)])
    ck(all(N.public_ip(a) for a in ("1.1.1.1", "81.2.69.1", "2606:4700:4700::1111")), "real web addresses do")

    asked = []

    class Inner:
        async def connect_tcp(self, host, port_, **k):
            asked.append((host, port_))
            raise N.httpcore.ConnectError("stub")
    real = socket.getaddrinfo
    try:
        for answers, want in ((["81.2.69.1"], [("81.2.69.1", 443)]), (["81.2.69.1", "127.0.0.1"], []), ([], [])):
            asked.clear()
            socket.getaddrinfo = lambda *a, _x=answers, **k: [(2, 1, 6, "", (ip, 443)) for ip in _x]
            try:
                asyncio.run(N._Door(Inner()).connect_tcp("jobs.example.com", 443))
            except N.httpcore.ConnectError:
                pass
            ck(asked == want, "the name answers %s: the connection goes to %s" % (answers, want or "nobody"), asked)
    finally:
        socket.getaddrinfo = real
    t = N.transport()
    ck(isinstance(t._pool._network_backend, N._Door), "the door is in the transport that httpx uses today")
    for src, n in ((J.__file__, 1), (E.__file__, 1)):
        s = open(src, encoding="utf-8").read()
        ck(s.count("transport=netguard.transport()") == n, "%s opens typed addresses through the door" % os.path.basename(src))
    srv.shutdown()

    print("[strangers] a card belongs to one account")
    T.record_tailored({"job_id": "j-his", "email": "Owner@example.org", "jd": {"company": "Acme", "title": "PM", "url": "https://acme.example/1"}, "files": []}, jd_text="private posting")
    T.record_tailored({"job_id": "j-old", "email": "", "jd": {"company": "Old", "title": "PM", "url": "https://old.example/1"}, "files": []}, jd_text="a card from before the accounts")
    T.add_note("j-his", "salary talk on Thursday", author="owner@example.org")
    nid = T.notes_for("j-his")[0]["note_id"]
    for jid in ("j-his", "j-old"):
        p = "/api/applications/" + jid
        got = {"read": c.get(p).status_code, "move": c.patch(p, json={"stage": "rejected"}).status_code, "rename": c.patch(p, json={"employer": "X"}).status_code, "note": c.post(p + "/notes", json={"body": "x"}).status_code,
               "delete note": c.delete(p + "/notes/" + nid).status_code, "reread": c.post(p + "/reread").status_code, "file": c.get(p + "/attachments/a.pdf").status_code, "delete file": c.delete(p + "/attachments/a.pdf").status_code,
               "upload": c.post(p + "/attachments", files={"file": ("a.txt", b"x" * 50)}).status_code, "applied": c.post("/api/electronic/applied", json={"email": "", "job_id": jid, "status": "offer", "url": "https://acme.example/1"}).status_code}
        ck(set(got.values()) == {404}, "a stranger gets 404 for everything on %s" % jid, {k: v for k, v in got.items() if v != 404})
        ck(T.get(jid)["stage"] == "tailored" and T.get(jid)["employer"] in ("Acme", "Old"), "and nothing on it changed", T.get(jid)["stage"])
    ck(len(T.notes_for("j-his")) == 1, "the note is still there")
    ck(c.get("/api/applications/no-such").status_code == 404, "an id that does not exist looks the same")
    who[0] = "owner@example.org"
    ck(c.get("/api/applications/j-his").json().get("notes") and c.patch("/api/applications/j-his", json={"stage": "applied"}).status_code == 200, "the owner reads and moves his card, upper and lower case do not matter")
    ck(c.post("/api/electronic/applied", json={"email": "", "job_id": "j-his", "status": "applied", "url": "https://acme.example/1"}).status_code == 200, "and reports it as sent")
    ck(c.delete("/api/applications/j-his/notes/" + nid).status_code == 200, "and deletes his note")
    users, AP.USERS = AP.USERS, {"main@example.org"}
    try:
        who[0] = "main@example.org"
        ck(c.get("/api/applications/j-old").status_code == 200, "the main account keeps the old cards without an address")
        ck(c.get("/api/applications/j-his").status_code == 404, "but not the card of another person")
    finally:
        AP.USERS = users

    print("\n%s" % ("%d FAILED: %s" % (len(FAILS), FAILS) if FAILS else "ALL RIGHT"))
    return 1 if FAILS else 0


if __name__ == "__main__":
    raise SystemExit(main())
