"""FastAPI backend tests - Phase 10. Offline (TestClient, no network)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json() == {"status": "ok"}


def test_fortress_and_backends():
    f = client.get("/api/fortress").json()
    assert f["name"] == "AgentFortress"
    ids = {b["id"] for b in client.get("/api/backends").json()}
    assert {"ollama", "openai", "kimi"} <= ids


def test_ftes_includes_pentest_crew():
    roles = {f["role"] for f in client.get("/api/ftes").json()}
    assert {"Pentest Lead", "Recon", "Scanner", "Reporter"} <= roles


def test_guardrails_and_matrix():
    names = {p["name"] for p in client.get("/api/guardrails").json()}
    assert {"default", "read-only", "pentest-active"} <= names
    matrix = client.get("/api/matrix").json()
    assert "Scanner" in matrix["Recon"]


def test_evals_endpoint_all_pass():
    results = client.get("/api/evals").json()
    assert results and all(r["passed"] for r in results)


def test_scope_authorize_and_list(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENTFORTRESS_SCOPES", str(tmp_path / "scopes.json"))
    r = client.post("/api/scope", json={"target": "example.com"})
    assert r.json()["target"] == "example.com"
    listed = client.get("/api/scope").json()
    assert any(a["target"] == "example.com" for a in listed)


def test_validate_manifest_ok_and_bad():
    good = """
apiVersion: "agentfortress/v1"
kind: "AIFTE"
identity: {role: "Imported", icon: "📦"}
intent: "test"
guardrails: {profile: "read-only"}
tools: {allow: ["read"]}
"""
    ok = client.post("/api/ftes/validate", json={"yaml": good}).json()
    assert ok["ok"] is True and ok["role"] == "Imported"

    bad = client.post("/api/ftes/validate", json={"yaml": "apiVersion: nope\nkind: X"}).json()
    assert bad["ok"] is False and bad["errors"]


def test_dashboard_served():
    r = client.get("/")
    assert r.status_code == 200
    assert "AgentFortress" in r.text
