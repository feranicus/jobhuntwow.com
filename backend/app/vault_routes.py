"""The vault's doors (backend/app/vault.py holds the rules). Every route is signed-in (the user's OWN entries) or
worker-token (that token's OWN user: his worker -> his account, a slot -> its current leaseholder). Nothing is
public, and no response but `reveal` and the worker read ever carries a password."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel

from . import vault as V
from .auth import log as _alog, require_user
from .profile_routes import _worker, worker_owner

router = APIRouter()


def _closed(e) -> HTTPException:
    return HTTPException(status_code=503, detail=str(e))


@router.get("/api/vault")
def vault_list(user: str = Depends(require_user)):
    return dict(V.status(), entries=V.entries(user))


class EntryReq(BaseModel):
    url: str
    username: str
    password: str


@router.post("/api/vault/entry")
def vault_add(req: EntryReq, user: str = Depends(require_user)):
    try:
        out = V.put(user, req.url, req.username, req.password, source="added by you")
    except V.VaultClosed as e:
        raise _closed(e)
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("why") or "refused")
    _alog(evt="vault_put", owner=user, site=out.get("site"), via="page")
    return out


@router.post("/api/vault/import")
async def vault_import(file: UploadFile = File(...), user: str = Depends(require_user)):
    data = await file.read(V.MAX_IMPORT_BYTES + 1)
    try:
        out = V.import_export(user, data)
    except V.VaultClosed as e:
        raise _closed(e)
    finally:
        data = b""                              # the export holds EVERY password the user has - drop it now
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("why") or "refused")
    _alog(evt="vault_import", owner=user, format=out.get("format"), stored=out.get("stored"),
          updated=out.get("updated"), ignored=out.get("ignored"))
    return out


@router.get("/api/vault/entry/{cid}/reveal")
def vault_reveal(cid: str, user: str = Depends(require_user)):
    try:
        pw = V.reveal(user, cid)
    except V.VaultClosed as e:
        raise _closed(e)
    if not pw:
        raise HTTPException(status_code=404, detail="no such entry of yours")
    _alog(evt="vault_reveal", owner=user, id=cid)       # the READ is recorded, never the value
    return {"password": pw}


@router.delete("/api/vault/entry/{cid}")
def vault_delete(cid: str, user: str = Depends(require_user)):
    if not V.delete(user, cid):
        raise HTTPException(status_code=404, detail="no such entry of yours")
    _alog(evt="vault_delete", owner=user, id=cid)
    return {"ok": True}


# ------------------------------------------------------------------ the worker's doors (token-scoped)
@router.get("/api/autopilot/worker/vault")
def worker_vault_get(url: str, ident: str = Depends(_worker)):
    owner = worker_owner(ident)
    if not owner:
        raise HTTPException(status_code=409, detail="this worker serves nobody right now")
    try:
        out = V.for_url(owner, url)
    except V.VaultClosed as e:
        raise _closed(e)
    _alog(evt="vault_worker_read", owner=owner, site=out.get("site"), found=bool(out.get("found")), worker=ident)
    return out


class WorkerPutReq(BaseModel):
    url: str
    username: str
    password: str
    created: bool = True


@router.post("/api/autopilot/worker/vault")
def worker_vault_put(req: WorkerPutReq, ident: str = Depends(_worker)):
    """An account Electronic signed in with or CREATED for the user: kept for them, and they are told (no password)."""
    owner = worker_owner(ident)
    if not owner:
        raise HTTPException(status_code=409, detail="this worker serves nobody right now")
    try:
        out = V.put(owner, req.url, req.username, req.password,
                    source="created by Electronic" if req.created else "used by Electronic")
    except V.VaultClosed as e:
        raise _closed(e)
    if out.get("ok") and out.get("created") and req.created:
        try:
            from . import electronic_chat as _ec
            _ec.chat_add(owner, "assistant",
                         "I created your account at %s (user name %s) to apply there. The password is in your "
                         "Vault (Connections -> ATS passwords) - you can open it there and sign in yourself."
                         % (out.get("site"), req.username))
        except Exception:
            pass
    _alog(evt="vault_worker_put", owner=owner, site=out.get("site"), ok=bool(out.get("ok")), worker=ident)
    return {"ok": bool(out.get("ok")), "site": out.get("site"), "why": out.get("why", "")}
