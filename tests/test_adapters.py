import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.contracts import Proposal
from app.main import create_app
from app.settings import Settings


class FixedExtractor:
    async def extract(self, message, forms):
        return Proposal(form="customer", fields={"name": "Acme", "email": "a@acme.example"}), {"provider": "fixture"}


def production(tmp_path, handler, transport="rest", model=None):
    settings = Settings(mode="production", extractor="qwen", database=str(tmp_path / "p.sqlite3"),
                        erp_url="https://erp.example/api", auth_url="https://erp.example/auth", transport=transport, rate_limit=1000)
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(settings, http_client=http, model_extractor=model)
    return TestClient(app)


def active(permissions=None):
    return httpx.Response(200, json={"active": True, "sub": "staff", "tenant": "tenant-1", "permissions": ["customer:create"] if permissions is None else permissions})


def make_draft(client):
    return client.post("/api/drafts", headers={"Authorization": "Bearer actual-user-token"}, json={"message": "Create a customer named Acme with email a@acme.example"})


@pytest.mark.parametrize("transport", ["rest", "graphql"])
def test_production_auth_forwarding_and_model_adapter(tmp_path, transport):
    calls = []
    def handler(request):
        calls.append(request)
        if request.url.path == "/auth":
            assert request.headers["Authorization"] == "Bearer actual-user-token"
            return active()
        if request.url.path == "/v1/chat/completions":
            data = json.loads(request.content)
            assert data["model"] == "Qwen/Qwen3.6-27B"
            assert "permission" not in data["messages"][0]["content"] or "permissions" in data["messages"][0]["content"]
            return httpx.Response(200, json={"model": data["model"], "choices": [{"message": {"content": '{"form":"customer","fields":{"name":"Acme","email":"a@acme.example"}}'}}], "usage": {"total_tokens": 30}})
        assert request.headers["Authorization"] == "Bearer actual-user-token"
        assert request.headers["Idempotency-Key"]
        data = json.loads(request.content)
        if transport == "rest":
            assert request.url.path == "/api/customers"
            assert data == {"name": "Acme", "email": "a@acme.example"}
            return httpx.Response(201, json={"id": 42})
        assert request.url.path == "/api/graphql"
        assert data["variables"]["input"]["name"] == "Acme"
        assert data["query"].startswith("mutation CreateCustomer")
        return httpx.Response(200, json={"data": {"createCustomer": {"id": 42}}})
    with production(tmp_path, handler, transport) as c:
        assert c.post("/api/demo-session").status_code == 404
        d = make_draft(c).json()
        r = c.post(f"/api/drafts/{d['id']}/confirm", headers={"Authorization": "Bearer actual-user-token"}, json={"version": d["version"]})
        assert r.json()["status"] == "saved" and r.json()["record_id"] == "42"
    assert sum(r.url.path == "/auth" for r in calls) == 2


@pytest.mark.parametrize("outcome,status", [("timeout", "uncertain"), ("malformed", "uncertain"), ("500", "uncertain"), ("422", "rejected"), ("redirect", "uncertain")])
def test_write_failures_never_replayed(tmp_path, outcome, status):
    writes = []
    def handler(request):
        if request.url.path == "/auth": return active()
        writes.append(request)
        if outcome == "timeout": raise httpx.ReadTimeout("after possible commit")
        if outcome == "malformed": return httpx.Response(200, json={"ok": True})
        if outcome == "redirect": return httpx.Response(302, headers={"location": "https://evil.example"})
        return httpx.Response(int(outcome), json={"detail": "private error"})
    with production(tmp_path, handler, model=FixedExtractor()) as c:
        c.headers["Authorization"] = "Bearer actual-user-token"
        d = make_draft(c).json()
        r = c.post(f"/api/drafts/{d['id']}/confirm", json={"version": d["version"]})
        assert r.json()["status"] == status
        assert "private error" not in r.text
        assert c.post(f"/api/drafts/{d['id']}/confirm", json={"version": r.json()["version"]}).status_code == 409
        assert len(writes) == 1


def test_permission_revocation_before_confirm(tmp_path):
    permission = ["customer:create"]
    def handler(request):
        assert request.url.path == "/auth", "No ERP write authorized"
        return active(permission.copy())
    with production(tmp_path, handler, model=FixedExtractor()) as c:
        c.headers["Authorization"] = "Bearer actual-user-token"
        d = make_draft(c).json()
        permission.clear()
        assert c.post(f"/api/drafts/{d['id']}/confirm", json={"version": d["version"]}).status_code == 403
        assert c.get(f"/api/drafts/{d['id']}").json()["status"] == "ready"


@pytest.mark.parametrize("identity", [{"active": False}, {"active": "true"}, {"active": True, "sub": "u", "tenant": "t", "permissions": "customer:create"}])
def test_invalid_identity_fails_closed(tmp_path, identity):
    with production(tmp_path, lambda _: httpx.Response(200, json=identity), model=FixedExtractor()) as c:
        assert make_draft(c).status_code == 401


@pytest.mark.parametrize("content,model_name", [('{"form":"customer","fields":{}}', 'other-model'), ('not json', 'Qwen/Qwen3.6-27B'), ('{"form":"customer","fields":{},"url":"https://evil"}', 'Qwen/Qwen3.6-27B')])
def test_untrusted_model_output(tmp_path, content, model_name):
    def handler(request):
        if request.url.path == "/auth": return active()
        assert request.url.path == "/v1/chat/completions"
        return httpx.Response(200, json={"model": model_name, "choices": [{"message": {"content": content}}]})
    with production(tmp_path, handler) as c:
        assert make_draft(c).status_code == 503


def test_unknown_model_field_cannot_escape_validation(tmp_path):
    class Evil:
        async def extract(self, *args):
            return Proposal(form="customer", fields={"name": "Acme", "email": "a@acme.example", "is_admin": "true"}), {}
    with production(tmp_path, lambda _: active(), model=Evil()) as c:
        c.headers["Authorization"] = "Bearer actual-user-token"
        d = make_draft(c).json()
        assert d["status"] == "needs_input" and "is_admin" in d["errors"]
        assert c.post(f"/api/drafts/{d['id']}/confirm", json={"version": d["version"]}).status_code == 409


def test_model_cannot_choose_a_forbidden_form(tmp_path):
    class Forbidden:
        async def extract(self, *args):
            return Proposal(form="expense", fields={"description": "Cab", "amount": 12}), {}
    with production(tmp_path, lambda _: active(), model=Forbidden()) as c:
        assert make_draft(c).status_code == 403


def test_api_identity_and_tenant_isolation(tmp_path):
    identity = {"sub": "staff", "tenant": "tenant-1"}
    def handler(request):
        return httpx.Response(200, json={"active": True, **identity, "permissions": ["customer:create"]})
    with production(tmp_path, handler, model=FixedExtractor()) as c:
        c.headers["Authorization"] = "Bearer actual-user-token"
        d = make_draft(c).json()
        for changed in [{"sub": "other", "tenant": "tenant-1"}, {"sub": "staff", "tenant": "other"}]:
            identity.update(changed)
            assert c.get(f"/api/drafts/{d['id']}").status_code == 404
            assert c.post(f"/api/drafts/{d['id']}/confirm", json={"version": d["version"]}).status_code == 404
            assert c.get("/api/drafts").json() == []
