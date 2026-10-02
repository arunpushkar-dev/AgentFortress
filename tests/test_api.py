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


def test_icons_library_listed():
    icons = client.get("/api/icons").json()
    files = {i["file"] for i in icons}
    assert any(f.lower().endswith((".png", ".svg")) for f in files)
    # each icon is actually served
    first = icons[0]["url"]
    assert client.get(first).status_code == 200


def test_ftes_carry_icon_url():
    ftes = client.get("/api/ftes").json()
    assert all("icon_url" in f for f in ftes)
    assert any(f["icon_url"] for f in ftes)  # at least defaults assigned


def test_change_agent_icon(monkeypatch, tmp_path):
    import api.main as m

    monkeypatch.setattr(m, "FTE_ICONS_FILE", tmp_path / "fte_icons.json")
    icons = client.get("/api/icons").json()
    if not icons:
        return  # no icon library on this machine
    choice = icons[-1]["file"]
    r = client.post("/api/ftes/recon/icon", json={"icon": choice})
    assert r.status_code == 200 and r.json()["icon_file"] == choice
    # persisted + reflected
    recon = next(f for f in client.get("/api/ftes").json() if f["folder"] == "recon")
    assert recon["icon_url"].endswith(choice)
    # unknown icon rejected, unknown folder 404
    assert client.post("/api/ftes/recon/icon", json={"icon": "nope.zzz"}).status_code == 400
    assert client.post("/api/ftes/ghost/icon", json={"icon": choice}).status_code == 404


def test_manager_is_default_first_agent():
    ftes = client.get("/api/ftes").json()
    assert ftes and ftes[0]["role"] == "Manager"
    assert ftes[0]["icon_url"]  # the Manager has an avatar too


def test_default_icons_are_stable_when_library_grows(monkeypatch, tmp_path):
    """Adding new icons must NOT reshuffle agents' existing (auto) icons."""
    import api.main as m

    monkeypatch.setattr(m, "FTE_ICONS_FILE", tmp_path / "fte_icons.json")
    folders = ["manager", "recon", "scanner"]
    icons7 = [f"FTE{i}.png" for i in range(1, 8)]
    first = dict(m.assign_icons(folders, icons7))
    # distinct where possible
    assert len(set(first.values())) == len(folders)

    # a new icon is added to the library (sorts after, or even before)
    icons9 = sorted(icons7 + ["FTE8.png", "AAA.png"])
    second = m.assign_icons(folders, icons9)
    assert {f: second[f] for f in folders} == first  # unchanged


def test_user_icon_choice_survives_library_growth(monkeypatch, tmp_path):
    import api.main as m

    monkeypatch.setattr(m, "FTE_ICONS_FILE", tmp_path / "fte_icons.json")
    m.assign_icons(["manager", "recon"], [f"FTE{i}.png" for i in range(1, 8)])
    m._save_icon_override("recon", "FTE7.png")  # user picks explicitly
    after = m.assign_icons(["manager", "recon"], sorted([f"FTE{i}.png" for i in range(1, 10)]))
    assert after["recon"] == "FTE7.png"  # user choice preserved


# --- agent-level prompt guardrails (right-click editor) --------------------- #


def test_get_agent_prompt_shows_fortress_bounds():
    d = client.get("/api/ftes/vuln_analyst/prompt").json()
    assert d["editable"] is True
    assert d["prompt"]["role"]["name"] == "vulnerability_analyzer"
    assert "jailbreak_detection" in d["fortress_controls"]
    assert d["fortress_controls"]["jailbreak_detection"]["mandatory"] is True
    assert "engagement_scope" in d["permitted_context"]


def test_put_agent_prompt_rejects_contradiction_without_writing():
    from pathlib import Path

    from harness.config import REPO_ROOT

    agent_yaml = REPO_ROOT / "ftes" / "_template" / "agent.yaml"
    before = Path(agent_yaml).read_text(encoding="utf-8")

    # Request context the profile does not permit -> rejected with a reason.
    r = client.put(
        "/api/ftes/_template/prompt", json={"context": {"request": ["payroll_database"]}}
    ).json()
    assert r["ok"] is False
    assert "payroll_database" in r["error"]

    # A disallowed rewrite op is likewise rejected.
    r2 = client.put(
        "/api/ftes/_template/prompt",
        json={"rewriting": {"enabled": True, "allowed_operations": ["exfiltrate"]}},
    ).json()
    assert r2["ok"] is False and "exfiltrate" in r2["error"]

    # Rejection must not have written anything.
    assert Path(agent_yaml).read_text(encoding="utf-8") == before


def test_write_prompt_block_preserves_other_content(tmp_path):
    import api.main as m

    p = tmp_path / "agent.yaml"
    p.write_text(
        "# header comment\n"
        'apiVersion: "agentfortress/v1"\n'
        'kind: "AIFTE"\n'
        'identity: {role: "X"}\n'
        'intent: "do things"\n'
        "guardrails:\n  profile: read-only\n"
        "prompt:\n  role:\n    name: old\n",
        encoding="utf-8",
    )
    m._write_agent_prompt_block(
        p, {"role": {"name": "new", "purpose": "pp"}, "context": {"request": ["engagement_scope"]}}
    )
    import yaml as _yaml

    doc = _yaml.safe_load(p.read_text(encoding="utf-8"))
    assert doc["prompt"]["role"]["name"] == "new"  # replaced
    assert doc["intent"] == "do things"  # other keys preserved
    assert "# header comment" in p.read_text(encoding="utf-8")  # comments preserved
