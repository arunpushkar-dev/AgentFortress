"""FastAPI backend tests - Phase 10. Offline (TestClient, no network)."""

from __future__ import annotations

import pytest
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


def test_ftes_includes_manager():
    # The built-in Manager orchestrator is always present (synthesised if absent).
    roles = {f["role"] for f in client.get("/api/ftes").json()}
    assert "Manager" in roles


def test_guardrails_and_matrix():
    names = {p["name"] for p in client.get("/api/guardrails").json()}
    assert {"default", "read-only", "pentest-active"} <= names
    matrix = client.get("/api/matrix").json()
    assert matrix.get("Manager") == ["*"]  # Manager may activate any agent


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
    r = client.post("/api/ftes/_template/icon", json={"icon": choice})
    assert r.status_code == 200 and r.json()["icon_file"] == choice
    # persisted + reflected
    recon = next(f for f in client.get("/api/ftes").json() if f["folder"] == "_template")
    assert recon["icon_url"].endswith(choice)
    # unknown icon rejected, unknown folder 404
    assert client.post("/api/ftes/_template/icon", json={"icon": "nope.zzz"}).status_code == 400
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
    d = client.get("/api/ftes/_template/prompt").json()
    assert d["editable"] is True
    # The Fortress controls are shown as un-weakenable, independent of the agent.
    assert "jailbreak_detection" in d["fortress_controls"]
    assert d["fortress_controls"]["jailbreak_detection"]["mandatory"] is True
    assert isinstance(d["permitted_context"], list)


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


# --- output guardrails: Fortress level vs agent level (segregated) ---------- #


def test_output_security_is_fortress_level_and_readonly():
    d = client.get("/api/output-security").json()
    assert d["enabled"] is True and d["fail_closed"] is True
    # the mandatory security controls are present and locked
    for name in ("secret_detection", "pii_masking", "content_moderation"):
        assert d["controls"][name]["mandatory"] is True
    # there is no mutating route for this policy (admin/file-controlled only)
    assert client.put("/api/output-security").status_code in (404, 405)


def test_get_agent_output_contract_shows_fortress_bounds():
    d = client.get("/api/ftes/_template/output-contract").json()
    assert d["editable"] is True
    # agent level is additive; the Fortress controls are shown as un-weakenable
    assert "secret_detection" in d["fortress_controls"]
    assert d["fortress_controls"]["secret_detection"]["mandatory"] is True
    assert "formats" in d


def test_put_agent_output_contract_rejects_contradiction_without_writing():
    from pathlib import Path

    from harness.config import REPO_ROOT

    agent_yaml = REPO_ROOT / "ftes" / "_template" / "agent.yaml"
    before = Path(agent_yaml).read_text(encoding="utf-8")

    # A field both required and forbidden contradicts itself -> rejected.
    r = client.put(
        "/api/ftes/_template/output-contract",
        json={"expected_format": "json", "required_fields": ["id"], "forbidden_fields": ["id"]},
    ).json()
    assert r["ok"] is False and any(
        "required and forbidden" in v["reason"] for v in r["violations"]
    )

    # Schema/field constraints on a non-structured format contradict the format.
    r2 = client.put(
        "/api/ftes/_template/output-contract",
        json={"expected_format": "text", "required_fields": ["id"]},
    ).json()
    assert r2["ok"] is False

    # There is no field by which the agent could weaken a Fortress control: a body
    # carrying a Fortress-control key is rejected at the boundary (422), not written.
    r3 = client.put(
        "/api/ftes/_template/output-contract", json={"secret_detection": {"action": "allow"}}
    )
    assert r3.status_code == 422  # extra="forbid" on the request model

    assert Path(agent_yaml).read_text(encoding="utf-8") == before  # nothing written


def test_write_output_contract_block_preserves_other_content(tmp_path):
    import api.main as m

    p = tmp_path / "agent.yaml"
    p.write_text(
        "# header comment\n"
        'intent: "do things"\n'
        "guardrails:\n  profile: read-only\n"
        "output_contract:\n  expected_format: text\n",
        encoding="utf-8",
    )
    m._write_agent_block(
        p, "output_contract", {"expected_format": "json", "required_fields": ["id"]}
    )
    import yaml as _yaml

    doc = _yaml.safe_load(p.read_text(encoding="utf-8"))
    assert doc["output_contract"]["expected_format"] == "json"  # replaced
    assert doc["intent"] == "do things"  # other keys preserved
    assert "# header comment" in p.read_text(encoding="utf-8")  # comments preserved


# --- agent deletion (end-to-end removal from the fortress) ------------------ #


def test_scrub_matrix_role_removes_caller_and_callee(tmp_path):
    import api.main as m

    mx = tmp_path / "interaction_matrix.yaml"
    mx.write_text(
        'Manager: ["*"]\n'
        'Pentest Lead: ["Recon", "Doomed", "Scanner"]\n'
        'Doomed: ["Reporter"]\n'
        "Recon: []\n",
        encoding="utf-8",
    )
    changed = m._scrub_matrix_role("Doomed", path=mx)
    text = mx.read_text(encoding="utf-8")
    assert "Doomed" not in text  # gone as both caller key and callee list entry
    assert '"Recon", "Scanner"' in text  # neighbours preserved, comma tidied
    assert "Pentest Lead" in text and "Manager" in text  # others untouched
    assert len(changed) == 2


def test_delete_manager_is_blocked():
    r = client.delete("/api/ftes/manager")
    assert r.status_code == 400
    assert "Manager" in r.json()["detail"]


def test_delete_unknown_agent_404():
    assert client.delete("/api/ftes/does-not-exist").status_code == 404


def test_delete_agent_removes_folder_state_and_icon(tmp_path, monkeypatch):
    import shutil

    import api.main as m
    from harness.config import REPO_ROOT

    # a disposable FTE under ftes/ (copied from the template, unique role)
    folder = REPO_ROOT / "ftes" / "zz_pytest_del"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    manifest = (REPO_ROOT / "ftes" / "_template" / "agent.yaml").read_text(encoding="utf-8")
    (folder / "agent.yaml").write_text(
        manifest.replace('role: "Template"', 'role: "ZZPytestDel"'), encoding="utf-8"
    )
    (folder / "system_prompt.md").write_text("# disposable\n", encoding="utf-8")
    # isolate runtime state + icon writes to tmp so we don't touch real .harness
    state_dir = tmp_path / "fte_state"
    state_dir.mkdir()
    (state_dir / "zz_pytest_del.json").write_text(
        '{"backend":"ollama","model":"x"}', encoding="utf-8"
    )
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(state_dir))
    icons_file = tmp_path / "fte_icons.json"
    icons_file.write_text('{"zz_pytest_del": "robot-01.png"}', encoding="utf-8")
    monkeypatch.setattr(m, "FTE_ICONS_FILE", icons_file)

    try:
        assert "ZZPytestDel" in {f["role"] for f in client.get("/api/ftes").json()}
        r = client.delete("/api/ftes/zz_pytest_del")
        assert r.status_code == 200 and r.json()["ok"] is True
        # folder, state, icon all gone — end to end
        assert not folder.exists()
        assert not (state_dir / "zz_pytest_del.json").exists()
        assert "zz_pytest_del" not in icons_file.read_text(encoding="utf-8")
        assert "ZZPytestDel" not in {f["role"] for f in client.get("/api/ftes").json()}
    finally:
        if folder.exists():
            shutil.rmtree(folder)


# --- per-agent model/backend configuration --------------------------------- #


def test_get_agent_backend_lists_catalog_and_suggested(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))  # hermetic: recon unconfigured
    d = client.get("/api/ftes/_template/backend").json()
    assert d["configured"] is False
    assert d["suggested"] == "ollama"
    assert {"openai", "anthropic", "google", "ollama", "kimi"} <= {b["name"] for b in d["catalog"]}


def test_set_agent_backend_catalog_and_custom(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    # catalog backend
    r = client.put(
        "/api/ftes/_template/backend", json={"backend": "openai", "model": "gpt-4o-mini"}
    )
    j = r.json()
    assert (
        j["ok"] and j["current"]["backend"] == "openai" and j["current"]["model"] == "gpt-4o-mini"
    )
    assert (tmp_path / "_template.json").exists()  # persisted to runtime state
    # custom OpenAI-compatible endpoint
    r2 = client.put(
        "/api/ftes/_template/backend",
        json={
            "backend": "custom",
            "model": "my-model",
            "base_url": "http://localhost:1234/v1",
            "api_key_env": "MY_LOCAL_KEY",
            "label": "LM Studio",
        },
    ).json()
    assert r2["ok"] and r2["current"]["backend"] == "custom"
    assert r2["current"]["base_url"] == "http://localhost:1234/v1"
    # clear → back to unconfigured
    assert client.delete("/api/ftes/_template/backend").json()["ok"] is True
    assert client.get("/api/ftes/_template/backend").json()["configured"] is False


def test_set_agent_backend_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    assert (
        client.put("/api/ftes/_template/backend", json={"backend": "nope", "model": "x"}).json()[
            "ok"
        ]
        is False
    )
    assert (
        client.put("/api/ftes/_template/backend", json={"backend": "custom", "model": "x"}).json()[
            "ok"
        ]
        is False
    )
    # a keyless backend rejects an API key
    assert (
        client.put(
            "/api/ftes/_template/backend",
            json={"backend": "ollama", "model": "llama3.1:8b", "api_key": "x"},
        ).json()["ok"]
        is False
    )


def test_api_key_written_to_dotenv_not_state(tmp_path, monkeypatch):
    import api.main as m

    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("OPENAI_API_KEY", "")  # registered so teardown restores it
    env_path = tmp_path / ".env"
    monkeypatch.setattr(m, "REPO_ROOT", tmp_path)  # redirect .env writes into tmp
    r = client.put(
        "/api/ftes/_template/backend",
        json={"backend": "openai", "model": "gpt-4o-mini", "api_key": "sk-secret-xyz"},
    ).json()
    assert r["ok"] is True
    # key lands in .env, applied to the live env, and NOT in the agent's state file
    assert "sk-secret-xyz" in env_path.read_text(encoding="utf-8")
    assert "sk-secret-xyz" not in (tmp_path / "_template.json").read_text(encoding="utf-8")
    import os as _os

    assert _os.environ.get("OPENAI_API_KEY") == "sk-secret-xyz"


def test_anthropic_is_a_named_provider_with_models():
    cat = {b["name"]: b for b in client.get("/api/ftes/_template/backend").json()["catalog"]}
    assert "anthropic" in cat and "google" in cat
    an = cat["anthropic"]
    assert an["base_url"].startswith("https://api.anthropic.com")  # OpenAI-compat endpoint
    assert an["api_key_env"] == "ANTHROPIC_API_KEY"
    assert "claude-opus-5-5" in an["models"]  # model suggestions provided


def test_configure_agent_for_claude(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    r = client.put(
        "/api/ftes/_template/backend", json={"backend": "anthropic", "model": "claude-opus-5-5"}
    ).json()
    assert r["ok"] and r["current"]["backend"] == "anthropic"
    assert r["current"]["model"] == "claude-opus-5-5"
    # resolves to a working client config pointed at Anthropic's compat endpoint
    from harness.config import load_settings
    from harness.fte import FTERegistry

    s = load_settings()
    fte = next(f for f in FTERegistry.discover(s).all() if f.folder_name == "_template")
    cfg, model = fte.resolve_backend_config(s)
    assert cfg.base_url.startswith("https://api.anthropic.com") and model == "claude-opus-5-5"


def test_catalog_includes_many_providers():
    cat = {b["name"] for b in client.get("/api/ftes/_template/backend").json()["catalog"]}
    assert {
        "openai",
        "anthropic",
        "google",
        "deepseek",
        "zai",
        "xai",
        "mistral",
        "groq",
        "openrouter",
        "kimi",
        "ollama",
    } <= cat


def test_list_backend_models_handles_offline_gracefully():
    # No network in tests → the endpoint returns a friendly error, never a 500.
    r = client.post("/api/ftes/_template/backend/models", json={"backend": "deepseek"})
    j = r.json()
    assert r.status_code == 200 and j["ok"] is False and "error" in j
    # unknown backend is rejected cleanly
    assert (
        client.post("/api/ftes/_template/backend/models", json={"backend": "nope"}).json()["ok"]
        is False
    )
    # custom without a base_url is rejected cleanly
    assert (
        client.post("/api/ftes/_template/backend/models", json={"backend": "custom"}).json()["ok"]
        is False
    )


def test_each_agent_configures_independently(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path))
    # Manager and a specialist get different, dedicated models — not shared.
    client.put(
        "/api/ftes/manager/backend", json={"backend": "anthropic", "model": "claude-opus-5-5"}
    )
    client.put("/api/ftes/_template/backend", json={"backend": "openai", "model": "gpt-4o-mini"})
    mgr = client.get("/api/ftes/manager/backend").json()["current"]
    rec = client.get("/api/ftes/_template/backend").json()["current"]
    assert mgr["backend"] == "anthropic" and mgr["model"] == "claude-opus-5-5"
    assert rec["backend"] == "openai" and rec["model"] == "gpt-4o-mini"
    # separate state files on disk
    assert (tmp_path / "manager.json").exists() and (tmp_path / "_template.json").exists()


# --- the dedicated Fortress system model (isolated from all agents) ---------- #


def test_fortress_model_configure_and_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fortress_model.json"))
    # unconfigured by default
    assert client.get("/api/fortress/model").json()["configured"] is False
    # configure the dedicated system model
    r = client.put(
        "/api/fortress/model", json={"backend": "anthropic", "model": "claude-opus-5-5"}
    ).json()
    assert r["ok"] and r["current"]["backend"] == "anthropic"
    # configure an agent with a DIFFERENT model
    client.put("/api/ftes/_template/backend", json={"backend": "openai", "model": "gpt-4o-mini"})

    from harness.config import load_settings
    from harness.fortress_model import resolve_fortress_backend_config
    from harness.fte import FTERegistry

    s = load_settings()
    fcfg, fmodel = resolve_fortress_backend_config(s)
    fte = next(f for f in FTERegistry.discover(s).all() if f.folder_name == "_template")
    acfg, amodel = fte.resolve_backend_config(s)
    assert fmodel == "claude-opus-5-5" and amodel == "gpt-4o-mini"  # different, dedicated
    assert fcfg.base_url != acfg.base_url
    # stored in its OWN file, separate from agent state
    assert (tmp_path / "fortress_model.json").exists()
    assert (tmp_path / "state" / "_template.json").exists()


def test_fortress_model_not_inherited_by_unconfigured_agent(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fortress_model.json"))
    client.put("/api/fortress/model", json={"backend": "anthropic", "model": "claude-opus-5-5"})
    # an agent with NO config falls back to its own suggested backend, never the fortress model
    from harness.config import load_settings
    from harness.fte import FTERegistry

    s = load_settings()
    fte = next(f for f in FTERegistry.discover(s).all() if f.folder_name == "_template")
    name, model = fte.resolve_backend(s)
    assert name == fte.manifest.backend.suggested  # ollama, NOT anthropic
    assert model != "claude-opus-5-5"


def test_fortress_model_unconfigured_raises_clear_error(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "none.json"))
    from harness.config import load_settings
    from harness.fortress_model import FortressModelError, resolve_fortress_backend_config

    with pytest.raises(FortressModelError):
        resolve_fortress_backend_config(load_settings())


def test_fortress_model_clear(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fm.json"))
    client.put("/api/fortress/model", json={"backend": "openai", "model": "gpt-4o-mini"})
    assert client.get("/api/fortress/model").json()["configured"] is True
    assert client.delete("/api/fortress/model").json()["ok"] is True
    assert client.get("/api/fortress/model").json()["configured"] is False


def test_fetch_models_without_key_is_friendly(tmp_path, monkeypatch):
    # No key → ask for the key; never send a dummy key or leak raw provider JSON.
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fm.json"))
    client.put(
        "/api/fortress/model", json={"backend": "ollama", "model": "llama3.1:8b"}
    )  # pass gate
    j = client.post("/api/ftes/_template/backend/models", json={"backend": "openai"}).json()
    assert j["ok"] is False
    assert "api key" in j["error"].lower() and "OPENAI_API_KEY" in j["error"]
    assert "not-needed" not in j["error"] and "{" not in j["error"]  # no dummy key, no raw JSON


def test_agent_fetch_requires_fortress_model(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fm.json"))  # unconfigured
    # agent-level model discovery is gated on the harness/Fortress model
    j = client.post("/api/ftes/_template/backend/models", json={"backend": "openai"}).json()
    assert j["ok"] is False and j.get("needs_fortress_model") is True
    assert "Fortress" in j["error"]
    # configure the Fortress model → the gate passes (outcome then depends on the
    # target provider's key/network, which tests must not rely on — assert only the gate)
    client.put("/api/fortress/model", json={"backend": "anthropic", "model": "claude-opus-5-5"})
    j2 = client.post("/api/ftes/_template/backend/models", json={"backend": "openai"}).json()
    assert not j2.get("needs_fortress_model")  # past the harness gate


def test_fortress_fetch_is_not_gated(tmp_path, monkeypatch):
    # Configuring the Fortress model itself must not be blocked by its own absence.
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fm.json"))  # unconfigured
    j = client.post("/api/fortress/model/models", json={"backend": "openai"}).json()
    assert not j.get("needs_fortress_model")  # ungated — never blocked by its own absence


def test_anthropic_probe_sends_version_header(tmp_path, monkeypatch):
    # Anthropic's native /models needs the anthropic-version header — ensure we send it.
    monkeypatch.setenv("AGENTFORTRESS_FORTRESS_MODEL", str(tmp_path / "fm.json"))
    client.put("/api/fortress/model", json={"backend": "ollama", "model": "x"})  # pass the gate
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    import openai

    captured = {}

    class _FakeModels:
        def list(self):
            return type("D", (), {"data": [type("M", (), {"id": "claude-opus-5-5"})()]})()

    class _FakeClient:
        def __init__(self, **kw):
            captured.update(kw)
            self.models = _FakeModels()

    monkeypatch.setattr(openai, "OpenAI", _FakeClient)
    r = client.post("/api/ftes/_template/backend/models", json={"backend": "anthropic"}).json()
    assert r["ok"] is True and "claude-opus-5-5" in r["models"]
    assert captured["default_headers"]["anthropic-version"] == "2023-06-01"


def test_imported_agent_peer_degrades_without_sandbox(monkeypatch):
    """The Manager delegating to an imported agent routes to the sandbox runner;
    if it cannot run (e.g. Docker down), the peer returns a clear, non-crashing
    result the Manager can relay verbatim."""
    import api.main as m
    from harness.onboarding import sandbox_validator

    monkeypatch.setattr(
        sandbox_validator, "run_agent", lambda *a, **k: {"ok": False, "error": "Docker not running"}
    )
    peer = m._ImportedAgentPeer("default", "researcher")
    out = peer.run("do the thing").final
    assert "researcher" in out and "Docker not running" in out


def test_imported_agent_peer_returns_stdout(monkeypatch):
    import api.main as m
    from harness.onboarding import sandbox_validator

    monkeypatch.setattr(
        sandbox_validator,
        "run_agent",
        lambda *a, **k: {"ok": True, "exit_code": 0, "stdout": "hello from agent", "stderr": ""},
    )
    peer = m._ImportedAgentPeer("default", "researcher")
    assert peer.run("hi").final == "hello from agent"


def test_conversation_memory_records_and_replays():
    import api.main as m

    m.CONVERSATIONS.clear()
    key = ("default", "Manager")
    m._record_turn(key, "research php2shell", "php2shell is a PHP web shell.")
    msgs = m._history_messages(key)
    assert [x.role for x in msgs] == ["user", "assistant"]
    assert "web shell" in msgs[1].content
    # the reset endpoint clears it
    r = client.post("/api/session/reset", json={"fte": "Manager", "task": ""}).json()
    assert r["ok"] is True
    assert m._history_messages(key) == []
