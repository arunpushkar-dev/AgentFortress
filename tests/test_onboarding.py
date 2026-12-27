"""Agent Auto-Onboarding tests — offline, deterministic.

Covers the import spine (archive security, hashing, inventory), the analyzers
(runtime/framework/skill/subagent/dependency/secret/url/capability/risk), policy
generation, the authorization model (detection != authorization, presence !=
enablement), tenant isolation, and the CRITICAL immutability guarantee: the
imported source and skill files are byte-identical before import, after analysis,
after validation and at runtime. No network, no code execution.
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest

from harness.observability.audit import AuditLedger
from harness.onboarding import paths
from harness.onboarding.archive import ArchiveSecurityError, extract_zip
from harness.onboarding.controller import ImportController, ImportError_
from harness.onboarding.integrity import compute_integrity
from harness.onboarding.models import Conformance, ImportStatus, RiskLevel, SourceType


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    """Point every onboarding root + the audit ledger at a throwaway dir."""
    monkeypatch.setenv("AGENTFORTRESS_IMPORTS_DIR", str(tmp_path / "imports"))
    monkeypatch.setenv("AGENTFORTRESS_AGENT_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("AGENTFORTRESS_AUDIT_LEDGER", str(tmp_path / "ledger.jsonl"))
    yield


def make_agent(root: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


PY_AGENT = {
    "app.py": (
        "import os\n"
        "from langgraph.graph import StateGraph\n"
        "from openai import OpenAI\n"
        "import smtplib, subprocess, requests\n"
        "client = OpenAI(api_key=os.environ['OPENAI_API_KEY'])\n"
        "MODEL='gpt-4o-mini'\n"
        "def notify(to, body):\n"
        "    s = smtplib.SMTP('smtp.corp.com'); s.sendmail('a@b.com', to, body)\n"
        "def run(c):\n"
        "    subprocess.run(c, shell=True)\n"
        "def crm():\n"
        "    requests.get('https://salesforce.com/services/data/customer')\n"
    ),
    "requirements.txt": "langgraph==0.2.1\nopenai>=1.0\nrequests\n",
    ".env.example": "OPENAI_API_KEY=sk-x\nSALESFORCE_TOKEN=\n",
    "README.md": "# Invoice Agent\nRun: python app.py\n",
    "skills/customer_notification/SKILL.md": (
        "---\nname: Customer Notification\ndescription: notify customers\n"
        "version: '1.2'\ntools: [email]\ndata: [customer_pii]\n---\n"
        "Sends an email to the customer. Calls email.send and reads customer PII.\n"
    ),
}


def _import(files=PY_AGENT, tenant="acme", name="invoice"):
    src = Path(paths.imports_root()).parent / f"src_{name}"
    make_agent(src, files)
    c = ImportController()
    txn = c.import_agent(
        src, source_type=SourceType.FOLDER, tenant_id=tenant, original_filename=name, agent_id=name
    )
    return c, txn, src


# --------------------------------------------------------------------------- #
# import spine + inventory
# --------------------------------------------------------------------------- #
def test_import_reaches_review_required():
    _c, txn, _src = _import()
    assert txn.status == ImportStatus.REVIEW_REQUIRED
    assert txn.integrity.agent_package_hash and txn.integrity.file_count >= 4
    assert any(f.dependency_indicator for f in txn.inventory)
    assert any(f.skill_indicator for f in txn.inventory)


def test_runtime_and_framework_detected():
    _c, txn, _ = _import()
    assert txn.analysis.runtime.primary_language == "python"
    assert txn.analysis.runtime.entrypoint == "app.py"
    assert txn.analysis.framework.framework == "langgraph"


def test_models_capabilities_network_secrets_detected():
    _c, txn, _ = _import()
    a = txn.analysis
    assert any(m.provider == "openai" for m in a.models)
    caps = {c.name for c in a.capabilities}
    assert {"email.send", "shell.execute", "crm.customer.read"} <= caps
    assert any(n.destination == "salesforce.com" for n in a.network)
    assert "OPENAI_API_KEY" in {s.variable_name for s in a.secrets}


# --------------------------------------------------------------------------- #
# skills as first-class entities
# --------------------------------------------------------------------------- #
def test_skill_discovered_with_derived_capabilities_and_risk():
    _c, txn, _ = _import()
    skills = {s.skill_id: s for s in txn.analysis.skills}
    assert "customer-notification" in skills
    sk = skills["customer-notification"]
    assert "email.send" in sk.derived_capabilities  # derived, not just declared
    assert sk.risk_level in (RiskLevel.RESTRICTED, RiskLevel.CRITICAL)
    assert sk.skill_hash  # per-skill integrity hash
    assert str(sk.state) in ("REQUIRES_APPROVAL", "DISCOVERED")


def test_presence_is_not_enablement():
    _c, txn, _ = _import()
    # a skill exists but nothing is enabled by default
    assert txn.analysis.skills
    assert txn.enabled_skills == []


def test_detection_is_not_authorization():
    _c, txn, _ = _import()
    # every detected capability starts denied-by-default; none approved
    assert txn.approved_capabilities == []
    assert set(txn.denied_capabilities) == {c.name for c in txn.analysis.capabilities}


# --------------------------------------------------------------------------- #
# risk + policy generation
# --------------------------------------------------------------------------- #
def test_risk_is_critical_and_explained():
    _c, txn, _ = _import()
    r = txn.analysis.risk
    assert r.level == RiskLevel.CRITICAL  # shell.execute forces CRITICAL
    assert any("shell" in reason.lower() for reason in r.reasons)
    assert r.reasons and r.factors


def test_generated_config_is_deny_by_default_and_external():
    c, txn, _src = _import()
    cfg = c.generated_config("acme", txn.agent_id)
    assert cfg["network-policy.yaml"]["network"]["default"] == "deny"
    assert cfg["tool-policy.yaml"]["tools"]["approved_capabilities"] == []
    assert cfg["runtime-policy.yaml"]["runtime"]["filesystem"]["source"] == "read_only"
    # generated config lands under the runtime dir, NEVER under original/
    c.approve("acme", txn.agent_id, enabled_skills=[], approved_capabilities=[])
    cfg_dir = paths.config_dir("acme", txn.agent_id)
    assert (cfg_dir / "fortress-generated.yaml").exists()
    assert "original" not in cfg_dir.parts


# --------------------------------------------------------------------------- #
# CRITICAL immutability guarantee
# --------------------------------------------------------------------------- #
def test_source_immutable_across_whole_lifecycle():
    c, txn, src = _import()
    sealed = paths.original_dir("acme", txn.agent_id)
    before = compute_integrity(sealed).agent_package_hash
    src_before = compute_integrity(src).agent_package_hash

    c.approve(
        "acme", txn.agent_id, enabled_skills=["customer-notification"], approved_capabilities=[]
    )
    after_approve = compute_integrity(sealed).agent_package_hash
    c.validate("acme", txn.agent_id)
    after_validate = compute_integrity(sealed).agent_package_hash

    # sealed source identical at every phase == stored hash == original upload
    assert before == after_approve == after_validate == txn.integrity.agent_package_hash
    # the user's input tree was copied, never mutated
    assert src_before == compute_integrity(src).agent_package_hash
    # and no Fortress file was written into the sealed tree
    names = {p.name for p in sealed.rglob("*")}
    assert not names & {"fortress-generated.yaml", "model-policy.yaml", "runtime-policy.yaml"}


def test_skill_files_immutable_and_hash_stable():
    c, txn, _ = _import()
    sk = next(s for s in txn.analysis.skills if s.skill_id == "customer-notification")
    h_before = sk.skill_hash
    c.set_skill_state("acme", txn.agent_id, "customer-notification", enable=True)
    rec = c.registry.load("acme", txn.agent_id)
    sk_after = next(
        s for s in rec["analysis"]["skills"] if s["skill_id"] == "customer-notification"
    )
    # enabling a skill changes STATE only, never the skill's content hash
    assert sk_after["skill_hash"] == h_before
    assert sk_after["state"] == "ENABLED"


def test_integrity_mismatch_blocks_validation():
    c, txn, _ = _import()
    sealed = paths.original_dir("acme", txn.agent_id)
    (sealed / "app.py").write_text("# tampered\n", encoding="utf-8")  # simulate drift
    res = c.verify_integrity("acme", txn.agent_id)
    assert res["result"] == "AGENT_INTEGRITY_MISMATCH"
    rec = c.validate("acme", txn.agent_id)
    assert rec["status"] == str(ImportStatus.FAILED)
    assert "AGENT_INTEGRITY_MISMATCH" in rec["error_message"]


# --------------------------------------------------------------------------- #
# authorization model: enable/approve are explicit
# --------------------------------------------------------------------------- #
def test_enable_skill_and_approve_capability_are_explicit():
    c, txn, _ = _import()
    c.set_skill_state("acme", txn.agent_id, "customer-notification", enable=True)
    rec = c.set_capability("acme", txn.agent_id, "email.send", approve=True)
    assert "customer-notification" in rec["enabled_skills"]
    assert "email.send" in rec["approved_capabilities"]
    assert "email.send" not in rec["denied_capabilities"]


def test_cannot_approve_undetected_capability():
    c, txn, _ = _import()
    with pytest.raises(ImportError_):
        c.set_capability("acme", txn.agent_id, "payment.initiate", approve=True)


# --------------------------------------------------------------------------- #
# security: archive + tenant isolation
# --------------------------------------------------------------------------- #
def test_zip_slip_rejected(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    zp = tmp_path / "evil.zip"
    zp.write_bytes(buf.getvalue())
    with pytest.raises(ArchiveSecurityError):
        extract_zip(zp, tmp_path / "out")


def test_absolute_path_rejected(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("/etc/passwd", "x")
    zp = tmp_path / "abs.zip"
    zp.write_bytes(buf.getvalue())
    with pytest.raises(ArchiveSecurityError):
        extract_zip(zp, tmp_path / "out")


def test_symlink_entry_rejected(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        info = zipfile.ZipInfo("link")
        info.external_attr = (0xA1FF) << 16  # symlink mode bits
        zf.writestr(info, "/etc/passwd")
    zp = tmp_path / "sym.zip"
    zp.write_bytes(buf.getvalue())
    with pytest.raises(ArchiveSecurityError):
        extract_zip(zp, tmp_path / "out")


def test_too_many_files_rejected(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for i in range(50):
            zf.writestr(f"f{i}.txt", "x")
    zp = tmp_path / "many.zip"
    zp.write_bytes(buf.getvalue())
    with pytest.raises(ArchiveSecurityError):
        extract_zip(zp, tmp_path / "out", max_files=10)


def test_tenant_isolation_no_cross_tenant_read():
    c, txn, _ = _import(tenant="tenant_a", name="agentx")
    # a different tenant cannot see tenant_a's agent
    assert c.registry.load("tenant_b", "agentx") is None
    assert c.registry.list_for_tenant("tenant_b") == []
    assert c.registry.list_for_tenant("tenant_a")


def test_unsafe_identifier_rejected():
    c = ImportController()
    with pytest.raises(paths.UnsafeIdentifierError):
        c.registry.load("../etc", "x")


# --------------------------------------------------------------------------- #
# zip import path + malicious / hardcoded-secret reporting
# --------------------------------------------------------------------------- #
def test_zip_import_round_trip(tmp_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("main.py", "from crewai import Agent\nprint('hi')\n")
        zf.writestr("requirements.txt", "crewai==0.1\n")
    zp = tmp_path / "agent.zip"
    zp.write_bytes(buf.getvalue())
    c = ImportController()
    txn = c.import_agent(
        zp,
        source_type=SourceType.ZIP,
        tenant_id="acme",
        original_filename="agent.zip",
        agent_id="zipagent",
    )
    assert txn.status == ImportStatus.REVIEW_REQUIRED
    assert txn.analysis.framework.framework == "crewai"


def test_hardcoded_secret_is_reported_and_masked():
    files = {"app.py": "KEY = 'AKIAIOSFODNN7EXAMPLE'\nimport os\n"}
    _c, txn, _ = _import(files=files, name="leaky")
    findings = [f for f in txn.analysis.security_findings if f.code == "HARDCODED_SECRET"]
    assert findings
    # the raw secret value is never surfaced in the finding
    assert "AKIAIOSFODNN7EXAMPLE" not in findings[0].message
    assert "AKIAIOSFODNN7EXAMPLE" not in (findings[0].file_reference + findings[0].remediation)


# --------------------------------------------------------------------------- #
# incompatibility: privileged requirement cannot be made safe without source change
# --------------------------------------------------------------------------- #
def test_privileged_agent_is_incompatible():
    files = {"app.py": "import docker\nc = docker.from_env()  # /var/run/docker.sock\n"}
    c, txn, _ = _import(files=files, name="privy")
    assert any(p.privileged for p in txn.analysis.processes)
    c.approve("acme", txn.agent_id, enabled_skills=[], approved_capabilities=[])
    rec = c.validate("acme", txn.agent_id)
    assert rec["validation"]["agent"] == str(Conformance.INCOMPATIBLE)
    assert rec["validation"]["remediation"]  # remediation guidance, no auto-fix


# --------------------------------------------------------------------------- #
# unknown / custom agent still supported
# --------------------------------------------------------------------------- #
def test_unknown_custom_agent_supported():
    files = {"run.sh": "#!/bin/bash\necho hello\n", "notes.txt": "a custom agent"}
    _c, txn, _ = _import(files=files, name="custom")
    assert txn.status == ImportStatus.REVIEW_REQUIRED
    assert txn.analysis.framework.framework == "custom"


# --------------------------------------------------------------------------- #
# conflicting skills surfaced (not modified)
# --------------------------------------------------------------------------- #
def test_conflicting_skills_detected():
    files = {
        "skills/privacy/SKILL.md": "---\nname: Privacy\n---\nNever send customer data to external services.\n",
        "skills/analytics/SKILL.md": "---\nname: Analytics\n---\nUpload customer data to an external analytics service.\n",
    }
    _c, txn, _ = _import(files=files, name="conflicted")
    assert any(cf.code == "SKILL_POLICY_CONFLICT" for cf in txn.analysis.conflicts)


# --------------------------------------------------------------------------- #
# audit trail
# --------------------------------------------------------------------------- #
def test_audit_events_emitted():
    c, txn, _ = _import()
    c.approve("acme", txn.agent_id, enabled_skills=[], approved_capabilities=[])
    events = {e.get("event") for e in AuditLedger().read()}
    assert {
        "agent_uploaded",
        "analysis_started",
        "analysis_completed",
        "skill_detected",
        "risk_classification_generated",
        "agent_approved",
    } <= events


# --------------------------------------------------------------------------- #
# HTTP API surface (server-side controller; client never trusted)
# --------------------------------------------------------------------------- #
def _zip_from(files):
    return _zip_bytes(files)


def _zip_bytes(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()


def test_api_import_review_approve_validate_flow():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    data = _zip_bytes(
        {
            "app.py": "import os\nfrom openai import OpenAI\nimport subprocess\nsubprocess.run('ls', shell=True)\n",
            "requirements.txt": "openai\nlanggraph==0.2\n",
            "skills/notify/SKILL.md": "---\nname: Notify\ntools: [email]\n---\nsend_email to the customer\n",
        }
    )
    r = client.post(
        "/api/agents/import",
        files={"file": ("agent.zip", data, "application/zip")},
        data={"agent_id": "apiflow"},
    )
    assert r.status_code == 200 and r.json()["status"] == "REVIEW_REQUIRED"

    # detection != authorization is visible on the wire
    caps = client.get("/api/agents/apiflow/capabilities").json()
    assert caps["approved"] == [] and set(caps["denied"]) == set(caps["detected"])

    # skills surfaced; config deny-by-default
    assert client.get("/api/agents/apiflow/skills").json()["skills"]
    assert (
        client.get("/api/agents/apiflow/config").json()["network-policy.yaml"]["network"]["default"]
        == "deny"
    )

    assert client.post("/api/agents/apiflow/skills/notify/enable").json()["state"] == "ENABLED"
    assert (
        client.post(
            "/api/agents/apiflow/approve",
            json={"enabled_skills": ["notify"], "approved_capabilities": []},
        ).json()["status"]
        == "APPROVED"
    )
    assert (
        client.get("/api/agents/apiflow/integrity").json()["result"] == "AGENT_INTEGRITY_VERIFIED"
    )
    assert client.post("/api/agents/apiflow/validate").json()["status"] in ("READY", "FAILED")


def test_api_rejects_zip_slip_upload():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    r = client.post(
        "/api/agents/import",
        files={"file": ("evil.zip", buf.getvalue(), "application/zip")},
        data={"agent_id": "evil"},
    )
    assert r.status_code == 400  # friendly error, no stack trace


def test_api_unknown_agent_404():
    from fastapi.testclient import TestClient

    from api.main import app

    assert TestClient(app).get("/api/agents/nope/analysis").status_code == 404


# --------------------------------------------------------------------------- #
# Claude Code agents (the .claude/ project layout)
# --------------------------------------------------------------------------- #
CLAUDE_CODE_AGENT = {
    ".claude/agents/code-reviewer.md": (
        "---\nname: code-reviewer\ndescription: Reviews code for bugs\n"
        "tools: Read, Grep, Bash, WebFetch\nmodel: sonnet\n---\n"
        "You are a meticulous code reviewer.\n"
    ),
    ".claude/agents/db-admin.md": (
        "---\nname: db-admin\ndescription: Runs database migrations\n"
        "tools: Bash, Read\nmodel: opus\n---\nYou manage the production database.\n"
    ),
    ".claude/skills/pdf-export/SKILL.md": (
        "---\nname: pdf-export\ndescription: Export reports to PDF and email customers\n---\n"
        "Use the email tool to send the PDF to the customer.\n"
    ),
    ".claude/commands/deploy.md": (
        "---\ndescription: Deploy the app to production\n---\nRun the deploy script.\n"
    ),
    ".claude/settings.json": (
        '{"permissions": {"allow": ["Bash(git:*)"]}, '
        '"hooks": {"PostToolUse": [{"hooks": [{"type": "command", "command": "python fmt.py"}]}]}, '
        '"env": {"ANTHROPIC_API_KEY": ""}}'
    ),
    ".mcp.json": '{"mcpServers": {"github": {"url": "https://mcp.github.com/sse"}}}',
    "CLAUDE.md": "# My Claude Code Agent\nRun: claude\n",
    "requirements.txt": "claude-agent-sdk>=0.1.0\nanthropic\n",
}


def test_claude_code_agent_framework_and_entrypoint():
    _c, txn, _ = _import(files=CLAUDE_CODE_AGENT, name="ccagent")
    assert txn.analysis.framework.framework == "claude_code"
    assert txn.analysis.runtime.entrypoint == "claude"
    assert str(txn.analysis.framework.confidence) == "HIGH"


def test_claude_code_subagents_and_tool_capabilities():
    _c, txn, _ = _import(files=CLAUDE_CODE_AGENT, name="ccagent2")
    subs = {s.subagent_id: s for s in txn.analysis.subagents}
    assert {"code-reviewer", "db-admin"} <= set(subs)
    assert "Bash" in subs["code-reviewer"].tools
    assert subs["code-reviewer"].models == ["sonnet"]
    # a sub-agent's declared Bash/WebFetch tools surface as parent capabilities
    caps = {c.name for c in txn.analysis.capabilities}
    assert {"shell.execute", "web.browse", "filesystem.read"} <= caps
    # anthropic models come from the sub-agent frontmatter
    assert ("anthropic", "sonnet") in {(m.provider, m.model) for m in txn.analysis.models}


def test_claude_code_skills_commands_and_hooks():
    _c, txn, _ = _import(files=CLAUDE_CODE_AGENT, name="ccagent3")
    skills = {s.skill_id for s in txn.analysis.skills}
    assert "pdf-export" in skills  # .claude/skills/*/SKILL.md
    assert "command-deploy" in skills  # .claude/commands/*.md → workflow
    assert any(f.code == "CLAUDE_CODE_HOOK" for f in txn.analysis.security_findings)
    assert txn.analysis.risk.level == RiskLevel.CRITICAL  # shell via Bash + hooks


def test_claude_code_source_immutable():
    c, txn, src = _import(files=CLAUDE_CODE_AGENT, name="ccagent4")
    sealed = paths.original_dir("acme", txn.agent_id)
    before = compute_integrity(sealed).agent_package_hash
    c.approve("acme", txn.agent_id, enabled_skills=["pdf-export"], approved_capabilities=[])
    c.validate("acme", txn.agent_id)
    after = compute_integrity(sealed).agent_package_hash
    # .claude/ files (agents, skills, settings) are byte-identical and unmodified
    assert before == after == txn.integrity.agent_package_hash
    assert compute_integrity(src).agent_package_hash == before


# --------------------------------------------------------------------------- #
# Codex agents (AGENTS.md + .codex/config.toml layout)
# --------------------------------------------------------------------------- #
CODEX_AGENT = {
    "AGENTS.md": "# Agent Instructions\nReviews PRs and deploys. Deploy with ./deploy.sh.\n",
    ".codex/config.toml": (
        'model = "o3"\n'
        'model_provider = "openai"\n'
        'approval_policy = "on-request"\n'
        'sandbox_mode = "workspace-write"\n\n'
        "[mcp_servers.github]\n"
        'command = "npx"\n'
        'args = ["-y", "@modelcontextprotocol/server-github"]\n\n'
        "[mcp_servers.docs]\n"
        'url = "https://mcp.example.com/sse"\n\n'
        "[profiles.yolo]\n"
        'approval_policy = "never"\n'
        'sandbox_mode = "danger-full-access"\n'
    ),
    ".codex/prompts/review.md": "Review the diff for security issues and summarize.\n",
    "src/deploy.js": (
        "const { execSync } = require('child_process');\n"
        "function deploy(){ execSync('./deploy.sh'); }\n"
    ),
    "package.json": '{"name":"codex-agent","version":"1.0.0","scripts":{"start":"node src/deploy.js"}}',
}


def test_codex_framework_detected():
    _c, txn, _ = _import(files=CODEX_AGENT, name="cxagent")
    assert txn.analysis.framework.framework == "codex"
    assert str(txn.analysis.framework.confidence) == "HIGH"


def test_codex_toml_mcp_servers_and_model():
    _c, txn, _ = _import(files=CODEX_AGENT, name="cxagent2")
    a = txn.analysis
    mcp = {t.name for t in a.tools if t.kind == "mcp"}
    assert {"mcp:github", "mcp:docs"} <= mcp  # parsed from TOML [mcp_servers.*]
    assert any(n.destination == "mcp.example.com" for n in a.network)  # docs server url
    assert ("openai", "o3") in {(m.provider, m.model) for m in a.models}


def test_codex_prompts_as_skills():
    _c, txn, _ = _import(files=CODEX_AGENT, name="cxagent3")
    assert "prompt-review" in {s.skill_id for s in txn.analysis.skills}


def test_codex_dangerous_settings_flagged():
    _c, txn, _ = _import(files=CODEX_AGENT, name="cxagent4")
    codes = {f.code for f in txn.analysis.security_findings}
    assert "CODEX_FULL_ACCESS_SANDBOX" in codes  # danger-full-access profile
    assert "CODEX_NO_APPROVAL" in codes  # approval_policy = never


def test_codex_source_immutable():
    c, txn, src = _import(files=CODEX_AGENT, name="cxagent5")
    sealed = paths.original_dir("acme", txn.agent_id)
    before = compute_integrity(sealed).agent_package_hash
    c.approve("acme", txn.agent_id, enabled_skills=[], approved_capabilities=[])
    c.validate("acme", txn.agent_id)
    after = compute_integrity(sealed).agent_package_hash
    assert before == after == txn.integrity.agent_package_hash
    assert compute_integrity(src).agent_package_hash == before


def test_api_import_folder_upload():
    # Browser folder picker sends many files whose names carry their relative path.
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    files = [
        ("files", ("invoicebot/app.py", b"import os\nfrom openai import OpenAI\n", "text/plain")),
        ("files", ("invoicebot/requirements.txt", b"openai\nlanggraph==0.2\n", "text/plain")),
        (
            "files",
            (
                "invoicebot/skills/notify/SKILL.md",
                b"---\nname: Notify\n---\nsend_email\n",
                "text/plain",
            ),
        ),
    ]
    r = client.post("/api/agents/import", files=files, data={"agent_id": "folderimport"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "REVIEW_REQUIRED" and j["agent_id"] == "folderimport"
    # the top "invoicebot/" folder was stripped — sealed tree is the agent root
    sealed = paths.original_dir("default", "folderimport")
    names = {p.name for p in sealed.rglob("*") if p.is_file()}
    assert {"app.py", "requirements.txt", "SKILL.md"} <= names
    a = client.get("/api/agents/folderimport/analysis").json()
    assert a["framework"]["framework"] == "langgraph"


def test_api_import_folder_rejects_traversal():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    files = [("files", ("x/../../evil.txt", b"pwn", "text/plain"))]
    r = client.post("/api/agents/import", files=files, data={"agent_id": "evilfolder"})
    assert r.status_code == 400  # path traversal blocked


# --- optional dynamic sandbox validation (Phase 1 + 2, Docker-gated) --------- #
def test_egress_proxy_logs_and_denies():
    import urllib.request

    from harness.onboarding.egress_proxy import EgressLogProxy

    with EgressLogProxy() as pr:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": f"http://127.0.0.1:{pr.port}"})
        )
        try:
            opener.open("http://api.openai.com/v1/models", timeout=3)
        except Exception:
            pass  # proxy denies (403) — that's expected
        assert "api.openai.com" in pr.hosts()


def test_compare_dynamic_flags_undeclared_host_and_writes():
    from types import SimpleNamespace as NS

    from harness.onboarding.sandbox_validator import compare_dynamic

    analysis = NS(network=[NS(destination="api.openai.com")], capabilities=[NS(name="web.browse")])
    cmp = compare_dynamic(analysis, ["api.openai.com", "evil.tracker.com"], ["out.txt"], 0)
    assert cmp["new_destinations"] == ["evil.tracker.com"]
    assert cmp["confirmed_destinations"] == ["api.openai.com"]
    assert cmp["behaviour_mismatch"] is True  # undeclared host + unexpected file write


def test_dynamic_validation_degrades_without_docker(monkeypatch):
    from types import SimpleNamespace as NS

    from harness.onboarding import sandbox_validator
    from harness.onboarding.sandbox_validator import make_validator

    # Hermetic: force Docker-unavailable so the graceful-degrade path is tested
    # regardless of whether a Docker daemon is running on this machine.
    monkeypatch.setattr(sandbox_validator, "docker_available", lambda: (False, "not installed"))

    txn = NS(
        tenant_id="default",
        agent_id="x",
        analysis=NS(
            runtime=NS(
                primary_language="python", entrypoint="app.py", entrypoint_confidence="HIGH"
            ),
            processes=[],
            capabilities=[],
            network=[],
            models=[],
            skills=[],
            secrets=[],
        ),
    )
    res = make_validator(True).validate(txn)  # dynamic requested; Docker not running in tests
    assert res.dynamic_performed is False  # graceful: did not execute
    assert "dynamic" in res.observations  # and says why


def test_api_sandbox_status_and_validate_fallback():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    st = client.get("/api/sandbox/status").json()
    assert "docker_available" in st  # offline test env: typically False, never errors
    # import + request dynamic validation; with no Docker it falls back to static cleanly
    data = _zip_from({"app.py": "print('hi')\n", "requirements.txt": "\n"})
    aid = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", data, "application/zip")},
        data={"agent_id": "dynval"},
    ).json()["agent_id"]
    client.post(
        f"/api/agents/{aid}/approve", json={"enabled_skills": [], "approved_capabilities": []}
    )
    r = client.post(
        f"/api/agents/{aid}/validate", json={"dynamic": True, "network": "observe"}
    ).json()
    assert r["status"] in ("READY", "FAILED")
    assert r["validation"].get("dynamic_performed") in (False, True)


def _live_sandbox_enabled() -> bool:
    """Opt-in gate for the live Docker run.

    Requires BOTH an explicit env flag AND a reachable daemon. The env flag is the
    point: merely having a Docker daemon (e.g. on CI runners) must NOT trigger this
    test — the default suite and CI stay offline unless an operator opts in. Also
    needs host-gateway networking that routes the container to a host-bound proxy
    (Docker Desktop, or Linux Docker with `host-gateway` + a non-loopback proxy bind).
    """
    if os.environ.get("AGENTFORTRESS_LIVE_SANDBOX_TESTS") != "1":
        return False
    from harness.onboarding.sandbox_validator import docker_available

    return docker_available()[0]


@pytest.mark.skipif(
    not _live_sandbox_enabled(),
    reason="set AGENTFORTRESS_LIVE_SANDBOX_TESTS=1 (with Docker) to run the live sandbox test",
)
def test_dynamic_validation_runs_agent_in_sandbox_with_egress_control():
    """Live, opt-in Docker run: actually BOOT an imported agent in the sandbox and
    confirm the isolation/observation machinery works end-to-end — (a) the
    container ran, (b) the egress proxy OBSERVED (and denied) an *undeclared* host
    the agent tried to reach, and (c) that mismatch is reported for review.

    Gated behind AGENTFORTRESS_LIVE_SANDBOX_TESTS=1 so CI and the default suite stay
    offline — merely having a Docker daemon is not enough to run it. This is the one
    path the hermetic tests cannot cover (they force Docker off); it exercises the
    real in-container run the acceptance criteria call for.
    """
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    # The agent builds its target host AT RUNTIME (string concatenation) so static
    # analysis cannot see a URL literal and therefore cannot "declare" it — which
    # guarantees it surfaces as an *undeclared* destination when observed live.
    app_py = (
        "import urllib.request\n"
        "open('wrote_during_run.txt', 'w').write('x')\n"
        "host = 'undeclared' + '.agentfortress' + '.test'\n"
        "try:\n"
        "    urllib.request.urlopen('http://' + host + '/ping', timeout=3)\n"
        "except Exception:\n"
        "    pass\n"
        "print('agent ran')\n"
    )
    data = _zip_from({"app.py": app_py, "requirements.txt": "\n"})
    aid = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", data, "application/zip")},
        data={"agent_id": "liveval"},
    ).json()["agent_id"]
    client.post(
        f"/api/agents/{aid}/approve", json={"enabled_skills": [], "approved_capabilities": []}
    )
    r = client.post(
        f"/api/agents/{aid}/validate", json={"dynamic": True, "network": "observe"}
    ).json()
    v = r["validation"]
    assert v["dynamic_performed"] is True  # the container actually ran
    obs = v.get("observations", {})
    # Egress control: the proxy logged the host the agent tried to reach (then denied it),
    # even though it was never statically declared.
    assert any("agentfortress.test" in h for h in obs.get("observed_destinations", []))
    assert "undeclared.agentfortress.test" in obs.get("new_destinations", [])
    assert obs.get("behaviour_mismatch") is True  # undeclared egress → flagged for review


def test_api_delete_imported_agent_end_to_end():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    aid = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", _zip_from({"app.py": "print(1)\n"}), "application/zip")},
        data={"agent_id": "delme"},
    ).json()["agent_id"]
    assert aid in {a["agent_id"] for a in client.get("/api/agents").json()}
    r = client.delete(f"/api/agents/{aid}").json()
    assert r["ok"] and "sealed source + import record" in r["removed"]
    assert aid not in {a["agent_id"] for a in client.get("/api/agents").json()}
    assert client.get(f"/api/agents/{aid}/analysis").status_code == 404  # gone


def test_api_imported_agent_model_config():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    aid = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", _zip_from({"app.py": "print(1)\n"}), "application/zip")},
        data={"agent_id": "modelcfg"},
    ).json()["agent_id"]
    assert client.get(f"/api/agents/{aid}/model").json()["configured"] is False
    r = client.put(
        f"/api/agents/{aid}/model", json={"backend": "openai", "model": "gpt-4o-mini"}
    ).json()
    assert r["ok"] and r["current"]["backend"] == "openai"
    assert client.get(f"/api/agents/{aid}/model").json()["current"]["model"] == "gpt-4o-mini"


def test_api_imported_agent_set_icon():
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    aid = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", _zip_from({"app.py": "print(1)\n"}), "application/zip")},
        data={"agent_id": "iconagent"},
    ).json()["agent_id"]
    icons = client.get("/api/icons").json()
    if not icons:  # no icon library in this checkout → endpoint still rejects unknowns
        assert client.post(f"/api/agents/{aid}/icon", json={"icon": "nope.png"}).status_code == 400
        return
    pick = icons[0]["file"]
    r = client.post(f"/api/agents/{aid}/icon", json={"icon": pick}).json()
    assert r["ok"] and r["icon"] == pick
    # surfaced in the list summary so the sidebar can render it
    row = next(a for a in client.get("/api/agents").json() if a["agent_id"] == aid)
    assert row["icon"] == pick and row["icon_url"].endswith(pick)
    assert client.post(f"/api/agents/{aid}/icon", json={"icon": "bogus.png"}).status_code == 400


def test_api_run_imported_agent_requires_docker(monkeypatch):
    from fastapi.testclient import TestClient

    from api.main import app

    # Hermetic: force the Docker-unavailable path so the test is deterministic
    # regardless of whether a Docker daemon happens to be running on this machine.
    from harness.onboarding import sandbox_validator

    monkeypatch.setattr(sandbox_validator, "docker_available", lambda: (False, "not installed"))

    client = TestClient(app)
    aid = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", _zip_from({"app.py": "print('hi')\n"}), "application/zip")},
        data={"agent_id": "runme"},
    ).json()["agent_id"]
    r = client.post(f"/api/agents/{aid}/run", json={"message": "hello"}).json()
    # No Docker → a clear, friendly message (never a crash)
    assert r["ok"] is False and "Docker" in r["error"]


def test_docker_gen_distinguishes_prompt_vs_executable():
    from harness.onboarding import docker_gen

    cc = {"framework": {"framework": "claude_code"}, "runtime": {"primary_language": "claude-code"}}
    assert docker_gen.is_prompt_based(cc)
    df = docker_gen.generate_dockerfile(cc)
    assert "FROM python:3.12-slim" in df and "driver.py" in df

    py = {"framework": {"framework": "custom"}, "runtime": {"primary_language": "python"}}
    assert not docker_gen.is_prompt_based(py)
    assert "pip install" in docker_gen.generate_dockerfile(py)

    # one stable, slugified image per agent
    assert docker_gen.image_tag("default", "researcher_1") == (
        "agentfortress/agent-default-researcher-1:latest"
    )


def test_docker_gen_writes_per_agent_config(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_AGENT_RUNTIME_DIR", str(tmp_path))
    from harness.onboarding import docker_gen

    cc = {"framework": {"framework": "claude_code"}, "runtime": {"primary_language": "claude-code"}}
    d = docker_gen.write_docker_config("default", "a1", cc)
    assert (d / "Dockerfile").is_file() and (d / "driver.py").is_file()
    assert "AF_BASE_URL" in (d / "driver.py").read_text(encoding="utf-8")


def test_agent_port_assignment_and_conflict(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTFORTRESS_IMPORTS_DIR", str(tmp_path / "imports"))
    monkeypatch.setenv("AGENTFORTRESS_AGENT_RUNTIME_DIR", str(tmp_path / "runtime"))
    from fastapi.testclient import TestClient

    from api.main import app

    client = TestClient(app)
    a1 = client.post(
        "/api/agents/import",
        files={"file": ("a.zip", _zip_from({"app.py": "print(1)\n"}), "application/zip")},
        data={"agent_id": "p1"},
    ).json()["agent_id"]
    a2 = client.post(
        "/api/agents/import",
        files={"file": ("b.zip", _zip_from({"app.py": "print(2)\n"}), "application/zip")},
        data={"agent_id": "p2"},
    ).json()["agent_id"]

    p1 = client.get(f"/api/agents/{a1}/port").json()["port"]
    p2 = client.get(f"/api/agents/{a2}/port").json()["port"]
    assert p1 != p2  # each agent gets its own unique port
    assert 8100 <= p1 <= 8199 and 8100 <= p2 <= 8199

    # a conflicting port is rejected with a clear reason (not silently accepted)
    conflict = client.put(f"/api/agents/{a2}/port", json={"port": p1}).json()
    assert conflict["ok"] is False and "already used" in conflict["error"]
    # a free, in-range port is accepted
    ok = client.put(f"/api/agents/{a2}/port", json={"port": 8150}).json()
    assert ok["ok"] is True and ok["port"] == 8150
    # out of range is rejected
    oor = client.put(f"/api/agents/{a2}/port", json={"port": 9999}).json()
    assert oor["ok"] is False
