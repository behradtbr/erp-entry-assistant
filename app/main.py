import asyncio
import contextlib
import json
import secrets
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.contracts import Edit, Instruction, Proposal, Version, validate_fields
from app.erp import ERPRejected, ERPUncertain, write_entry
from app.inference import extractor
from app.settings import ROOT, Settings
from app.store import Store


def create_app(settings=None, *, http_client=None, model_extractor=None):
    settings = settings or Settings.from_env()
    settings.validate()
    forms, store = settings.forms(), Store(settings.database)
    client = http_client or httpx.AsyncClient(follow_redirects=False, trust_env=False, limits=httpx.Limits(max_connections=16))
    model = model_extractor or extractor(settings, client)
    # Demo tokens are ephemeral and never accepted in production.
    demo_token = secrets.token_urlsafe(32)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if http_client is None:
            await client.aclose()

    app = FastAPI(title="ERP Entry Assistant", version="0.1.0", lifespan=lifespan)
    app.state.store, app.state.settings = store, settings

    @app.middleware("http")
    async def security(request, call_next):
        if request.method in {"POST", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            expected = str(request.base_url).rstrip("/")
            if origin and origin != expected:
                return JSONResponse({"detail": "Cross-origin writes are not allowed."}, status_code=403)
            length = request.headers.get("content-length")
            if length and (not length.isdigit() or int(length) > 20000):
                return JSONResponse({"detail": "Request is too large."}, status_code=413)
            body = await request.body()
            if len(body) > 20000:
                return JSONResponse({"detail": "Request is too large."}, status_code=413)
        response = await call_next(request)
        response.headers.update({
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'self'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store",
        })
        return response

    async def auth(request: Request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or len(header) > 8192:
            raise HTTPException(401, "Sign in through your ERP to continue.")
        token = header[7:]
        if settings.mode == "demo":
            if not secrets.compare_digest(token, demo_token):
                raise HTTPException(401, "The demo session expired. Reconnect.")
            user = {"sub": "demo-operator", "tenant": "demo-workspace", "permissions": [f["permission"] for f in forms.values()]}
        else:
            try:
                result = await client.post(settings.auth_url, headers={"Authorization": header}, timeout=settings.erp_timeout)
                result.raise_for_status()
                user = result.json()
                if user.get("active") is not True:
                    raise ValueError("inactive")
                if not all(isinstance(user.get(k), str) and user[k] for k in ["sub", "tenant"]):
                    raise ValueError("identity")
                if not isinstance(user.get("permissions"), list) or not all(isinstance(p, str) for p in user["permissions"]):
                    raise ValueError("permissions")
            except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
                raise HTTPException(401, "ERP authentication could not be verified.")
        if not store.consume_budget(user, settings.rate_limit):
            raise HTTPException(429, "Too many requests. Wait a minute and retry.", headers={"Retry-After": "60"})
        return user, token

    def permit(user, name):
        form = forms.get(name)
        if not form:
            raise HTTPException(422, "Choose one supported form at a time.")
        if form["permission"] not in user["permissions"]:
            raise HTTPException(403, "You do not have permission to create this entry.")
        return form

    def get(id, user):
        draft = store.get(id, user)
        if not draft:
            raise HTTPException(404, "Entry not found.")
        return draft

    def ensure_fresh(draft):
        if time.time() - draft["created_at"] > settings.draft_ttl:
            raise HTTPException(410, "This draft expired. Create a new entry.")

    def change(id, user, version, allowed, fn):
        try:
            draft = store.change(id, user, version, allowed, fn)
        except ValueError as e:
            raise HTTPException(409, str(e))
        if draft is None:
            raise HTTPException(404, "Entry not found.")
        return draft

    def event(draft, name, **details):
        draft["trace"].append({"event": name, "at": time.time(), **details})

    @app.get("/health")
    async def health():
        return {"status": "ok", "mode": settings.mode, "extractor": settings.extractor, "model_verified": False}

    @app.get("/api/session")
    async def session(identity=Depends(auth)):
        user, _ = identity
        return {"user": user["sub"], "tenant": user["tenant"], "mode": settings.mode, "extractor": settings.extractor,
                "forms": {n: {"label": f["label"], "fields": f["fields"]} for n, f in forms.items() if f["permission"] in user["permissions"]}}

    @app.post("/api/demo-session")
    async def demo_session():
        if settings.mode != "demo":
            raise HTTPException(404, "Not found")
        return {"token": demo_token}

    @app.get("/api/drafts")
    async def drafts(identity=Depends(auth)):
        return store.list(identity[0])

    @app.post("/api/drafts", status_code=201)
    async def propose(body: Instruction, identity=Depends(auth)):
        user, _ = identity
        allowed = {name: f for name, f in forms.items() if f["permission"] in user["permissions"]}
        start = time.perf_counter()
        try:
            async with asyncio.timeout(settings.model_timeout + 0.1):
                proposal, metrics = await model.extract(body.message, allowed)
            proposal = Proposal.model_validate(proposal)
        except (httpx.HTTPError, ValueError, KeyError, TypeError, TimeoutError):
            raise HTTPException(503, "Extraction is unavailable. No ERP write was attempted. Try again later.")
        form = permit(user, proposal.form)
        clean, errors = validate_fields(form, proposal.fields)
        # Preserve unknown fields to prevent validation from being bypassed by confirm.
        proposal.fields = {**proposal.fields, **clean}
        trace = [{"event": "extract", "tool": "extract_fields", "form": proposal.form, "arguments": proposal.fields,
                  "result": "ok", "metrics": metrics, "at": time.time()},
                 {"event": "validate", "result": "invalid" if errors else "valid", "at": time.time()}]
        draft = store.create(user, proposal, body.message, errors, trace)
        draft["latency_ms"] = round((time.perf_counter() - start) * 1000, 2)
        return draft

    @app.get("/api/drafts/{id}")
    async def read(id: str, identity=Depends(auth)):
        return get(id, identity[0])

    @app.patch("/api/drafts/{id}")
    async def edit(id: str, body: Edit, identity=Depends(auth)):
        user, _ = identity
        def update(draft, db):
            ensure_fresh(draft)
            form = permit(user, draft["form"])
            clean, errors = validate_fields(form, body.fields)
            draft.update(fields={**body.fields, **clean}, errors=errors, status="needs_input" if errors else "ready")
            event(draft, "edit", result=draft["status"])
        return change(id, user, body.version, {"ready", "needs_input"}, update)

    @app.post("/api/drafts/{id}/cancel")
    async def cancel(id: str, body: Version, identity=Depends(auth)):
        def update(draft, db):
            draft["status"] = "cancelled"
            event(draft, "cancel", result="cancelled")
        return change(id, identity[0], body.version, {"ready", "needs_input"}, update)

    @app.post("/api/drafts/{id}/confirm")
    async def confirm(id: str, body: Version, identity=Depends(auth)):
        user, token = identity
        draft = get(id, user)
        form = permit(user, draft["form"])
        if draft["status"] == "saved":
            return draft  # Replaying a completed confirmation is harmless.
        def claim(draft, db):
            ensure_fresh(draft)
            clean, errors = validate_fields(form, draft["fields"])
            if errors:
                raise HTTPException(422, "Correct the highlighted fields before saving.")
            draft.update(status="executing", fields=clean)
            event(draft, "tool_call", tool="create_entry", form=draft["form"], arguments=clean, idempotency_key=draft["id"])
        draft = change(id, user, body.version, {"ready"}, claim)

        if settings.mode == "demo":
            def commit(draft, db):
                reference = "DEMO-" + draft["id"][:8].upper()
                db.execute("INSERT INTO records VALUES(?,?,?,?,?)", (reference, draft["id"], user["tenant"], draft["form"], json.dumps(draft["fields"])))
                draft.update(status="saved", record_id=reference)
                event(draft, "tool_result", tool="create_entry", result="success", record_id=reference)
            return change(id, user, draft["version"], {"executing"}, commit)

        status, reference, error = "saved", None, None
        try:
            reference = await write_entry(settings, client, token, draft, form)
        except ERPRejected as e:
            status, error = "rejected", str(e)
        except ERPUncertain as e:
            status, error = "uncertain", str(e)
        except (asyncio.CancelledError, Exception):
            # Preserve ambiguity even if the request disconnects or the worker is interrupted.
            status, error = "uncertain", "Request interrupted. Reconcile this entry with the ERP before resubmitting."
        def finish(draft, db):
            draft.update(status=status, record_id=reference, error=error)
            event(draft, "tool_result", tool="create_entry", result=status, record_id=reference)
        return change(id, user, draft["version"], {"executing"}, finish)

    @app.get("/")
    async def index():
        return FileResponse(ROOT / "app/static/index.html")

    app.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")
    return app
