"""Data model for Agent Auto-Onboarding.

Normalized, JSON-friendly dataclasses + string enums describing an imported agent:
the import transaction, file inventory, integrity, and every analyzer finding
(runtime, framework, skills, sub-agents, models, tools, network, secrets, data,
filesystem, process) plus the derived capability graph and risk assessment.

Two invariants are encoded structurally, not by convention:

* **Detection != authorization.** A :class:`Capability` carries a ``state`` that
  starts at ``DETECTED``; nothing here grants anything. Authorization is a
  separate, operator-driven decision recorded elsewhere.
* **Presence != enablement.** A :class:`Skill` starts ``DISCOVERED``; a skill
  being in the package never means it is enabled.

Every inferred finding carries a :class:`Confidence` and human-readable
``evidence`` so nothing low-confidence is ever presented as fact.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


def _now() -> str:
    return datetime.now(UTC).isoformat()


# --------------------------------------------------------------------------- #
# enums — StrEnum members serialize as their string value (json-friendly)
# --------------------------------------------------------------------------- #
class SourceType(StrEnum):
    FOLDER = "folder"
    ZIP = "zip"
    REPO_PATH = "repo_path"
    GIT_URL = "git_url"
    LOCAL_PATH = "local_path"
    CONTAINER_FOLDER = "container_folder"


class ImportStatus(StrEnum):
    RECEIVED = "RECEIVED"
    QUARANTINED = "QUARANTINED"
    INVENTORY_RUNNING = "INVENTORY_RUNNING"
    ANALYSIS_RUNNING = "ANALYSIS_RUNNING"
    ANALYSIS_COMPLETE = "ANALYSIS_COMPLETE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    APPROVED = "APPROVED"
    VALIDATING = "VALIDATING"
    READY = "READY"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class Confidence(StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


class RiskLevel(StrEnum):
    STANDARD = "STANDARD"
    RESTRICTED = "RESTRICTED"
    CRITICAL = "CRITICAL"


class GovernanceProfile(StrEnum):
    STANDARD = "standard"
    RESTRICTED = "restricted"
    CRITICAL = "critical"


class CapabilityState(StrEnum):
    DETECTED = "DETECTED"
    REQUESTED = "REQUESTED"
    APPROVED = "APPROVED"
    DENIED = "DENIED"


class SkillState(StrEnum):
    DISCOVERED = "DISCOVERED"
    ENABLED = "ENABLED"
    DISABLED = "DISABLED"
    REQUIRES_APPROVAL = "REQUIRES_APPROVAL"


class SkillCategory(StrEnum):
    KNOWLEDGE = "KNOWLEDGE"
    REASONING = "REASONING"
    WORKFLOW = "WORKFLOW"
    TOOL_USE = "TOOL_USE"
    DATA_ACCESS = "DATA_ACCESS"
    COMMUNICATION = "COMMUNICATION"
    CODE_EXECUTION = "CODE_EXECUTION"
    BROWSER_AUTOMATION = "BROWSER_AUTOMATION"
    SECURITY = "SECURITY"
    TRANSACTIONAL = "TRANSACTIONAL"
    DELEGATION = "DELEGATION"
    CUSTOM = "CUSTOM"


class NetworkKind(StrEnum):
    MODEL_PROVIDER = "MODEL_PROVIDER"
    TOOL_API = "TOOL_API"
    IDENTITY_PROVIDER = "IDENTITY_PROVIDER"
    DATABASE = "DATABASE"
    MCP_SERVER = "MCP_SERVER"
    A2A_AGENT = "A2A_AGENT"
    EXTERNAL_API = "EXTERNAL_API"
    UNKNOWN = "UNKNOWN"


class DataClass(StrEnum):
    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"
    RESTRICTED = "RESTRICTED"
    PII = "PII"
    FINANCIAL = "FINANCIAL"
    AUTHENTICATION = "AUTHENTICATION"
    HEALTH = "HEALTH"
    SOURCE_CODE = "SOURCE_CODE"
    CUSTOMER_DATA = "CUSTOMER_DATA"


class FsAccess(StrEnum):
    READ = "READ"
    WRITE = "WRITE"
    EXECUTE = "EXECUTE"
    UNKNOWN = "UNKNOWN"


class Conformance(StrEnum):
    COMPATIBLE = "COMPATIBLE"
    COMPATIBLE_WITH_RESTRICTIONS = "COMPATIBLE_WITH_RESTRICTIONS"
    INCOMPATIBLE = "INCOMPATIBLE"


# --------------------------------------------------------------------------- #
# evidence + findings
# --------------------------------------------------------------------------- #
@dataclass
class Evidence:
    """Why a finding exists. Keep it concrete: a file, a symbol, a dependency."""

    file: str = ""
    symbol: str = ""
    detail: str = ""
    line: int | None = None


@dataclass
class FileRecord:
    relative_path: str
    file_type: str = ""  # extension-derived, e.g. "python", "yaml"
    size: int = 0
    hash: str = ""  # sha256 of file bytes
    language: str = ""
    executable_indicator: bool = False
    configuration_indicator: bool = False
    dependency_indicator: bool = False
    prompt_indicator: bool = False
    skill_indicator: bool = False
    subagent_indicator: bool = False
    documentation_indicator: bool = False
    potential_secret_indicator: bool = False


@dataclass
class Integrity:
    agent_package_hash: str = ""
    file_hashes: dict[str, str] = field(default_factory=dict)  # rel_path -> sha256
    hash_algorithm: str = "SHA-256"
    hashed_at: str = field(default_factory=_now)
    file_count: int = 0
    total_bytes: int = 0


@dataclass
class RuntimeInfo:
    languages: list[str] = field(default_factory=list)
    primary_language: str = ""
    entrypoint: str = ""
    entrypoint_detection_method: str = ""
    entrypoint_confidence: Confidence = Confidence.LOW
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class Framework:
    framework: str = "custom"
    framework_version: str = ""
    detection_method: str = ""
    confidence: Confidence = Confidence.LOW
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class Capability:
    """A normalized action the agent *could* take (e.g. ``email.send``).

    ``state`` defaults to DETECTED — detection is never authorization.
    """

    name: str
    state: CapabilityState = CapabilityState.DETECTED
    confidence: Confidence = Confidence.MEDIUM
    source_skill: str = ""  # which skill (if any) uses it
    source_tool: str = ""  # which tool enables it
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class ModelDependency:
    provider: str
    model: str = ""
    source: str = ""  # import | config | env | url | docs | dependency
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class ToolDependency:
    name: str
    kind: str = ""  # http | mcp | email | database | shell | browser | ...
    capabilities: list[str] = field(default_factory=list)
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class NetworkDependency:
    destination: str  # host or url
    kind: NetworkKind = NetworkKind.UNKNOWN
    port: int | None = None
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class SecretReference:
    variable_name: str
    file_reference: str = ""
    usage_type: str = "env"  # env | config | hardcoded
    required: bool = True
    confidence: Confidence = Confidence.MEDIUM
    hardcoded_finding: bool = False  # True => a hardcoded secret was found (value masked)


@dataclass
class DataClassification:
    data_class: DataClass
    source: str = ""
    usage: str = ""
    confidence: Confidence = Confidence.LOW
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class FilesystemFinding:
    path: str
    access: FsAccess = FsAccess.UNKNOWN
    sensitive: bool = False
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class ProcessFinding:
    operation: str  # subprocess | os.system | child_process | docker_socket | ...
    privileged: bool = False
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class Skill:
    skill_id: str
    skill_name: str
    skill_type: str = "custom"
    description: str = ""
    source_path: str = ""
    framework: str = ""
    version: str = ""
    entrypoint: str = ""
    skill_hash: str = ""
    categories: list[SkillCategory] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    referenced_prompts: list[str] = field(default_factory=list)
    referenced_tools: list[str] = field(default_factory=list)
    referenced_models: list[str] = field(default_factory=list)
    referenced_data: list[str] = field(default_factory=list)
    referenced_subagents: list[str] = field(default_factory=list)
    referenced_skills: list[str] = field(default_factory=list)
    required_secrets: list[str] = field(default_factory=list)
    required_network_access: list[str] = field(default_factory=list)
    derived_capabilities: list[str] = field(default_factory=list)
    side_effects: list[str] = field(default_factory=list)
    risk_level: RiskLevel = RiskLevel.STANDARD
    risk_reasons: list[str] = field(default_factory=list)
    state: SkillState = SkillState.DISCOVERED
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class SubAgent:
    subagent_id: str
    name: str
    purpose: str = ""
    source_path: str = ""
    runtime: str = ""
    framework: str = ""
    models: list[str] = field(default_factory=list)
    tools: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    data: list[str] = field(default_factory=list)
    network: list[str] = field(default_factory=list)
    secrets: list[str] = field(default_factory=list)
    delegation_relationship: str = "child"
    confidence: Confidence = Confidence.MEDIUM
    evidence: list[Evidence] = field(default_factory=list)


@dataclass
class SecurityFinding:
    """Advisory. Reported, never auto-fixed (no source remediation)."""

    code: str  # e.g. HARDCODED_SECRET, UNRESTRICTED_SHELL
    severity: str = "medium"  # low | medium | high | critical
    message: str = ""
    file_reference: str = ""
    remediation: str = ""


@dataclass
class RiskAssessment:
    level: RiskLevel = RiskLevel.STANDARD
    recommended_profile: GovernanceProfile = GovernanceProfile.STANDARD
    reasons: list[str] = field(default_factory=list)
    factors: dict[str, Any] = field(default_factory=dict)
    confidence: Confidence = Confidence.MEDIUM


@dataclass
class ConflictFinding:
    code: str  # e.g. SKILL_POLICY_CONFLICT
    message: str
    left: str = ""
    right: str = ""


# --------------------------------------------------------------------------- #
# capability graph
# --------------------------------------------------------------------------- #
@dataclass
class GraphNode:
    id: str
    kind: str  # agent | skill | model | tool | data | network | secret | filesystem | subagent | capability
    label: str = ""
    attrs: dict[str, Any] = field(default_factory=dict)


@dataclass
class GraphEdge:
    src: str
    dst: str
    relation: str  # uses | requires | reads | delegates | enables ...


@dataclass
class CapabilityGraph:
    nodes: list[GraphNode] = field(default_factory=list)
    edges: list[GraphEdge] = field(default_factory=list)


# --------------------------------------------------------------------------- #
# aggregate analysis + transaction
# --------------------------------------------------------------------------- #
@dataclass
class AnalysisResult:
    runtime: RuntimeInfo = field(default_factory=RuntimeInfo)
    framework: Framework = field(default_factory=Framework)
    capabilities: list[Capability] = field(default_factory=list)
    models: list[ModelDependency] = field(default_factory=list)
    tools: list[ToolDependency] = field(default_factory=list)
    network: list[NetworkDependency] = field(default_factory=list)
    secrets: list[SecretReference] = field(default_factory=list)
    data: list[DataClassification] = field(default_factory=list)
    filesystem: list[FilesystemFinding] = field(default_factory=list)
    processes: list[ProcessFinding] = field(default_factory=list)
    skills: list[Skill] = field(default_factory=list)
    subagents: list[SubAgent] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    security_findings: list[SecurityFinding] = field(default_factory=list)
    conflicts: list[ConflictFinding] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    analyzers_run: list[str] = field(default_factory=list)
    graph: CapabilityGraph = field(default_factory=CapabilityGraph)
    risk: RiskAssessment = field(default_factory=RiskAssessment)


@dataclass
class ImportTransaction:
    import_id: str
    agent_id: str
    tenant_id: str
    source_type: SourceType
    submitted_by: str = ""
    original_filename: str = ""
    repository_reference: str = ""
    status: ImportStatus = ImportStatus.RECEIVED
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    agent_version: str = "0.0.0"
    integrity: Integrity = field(default_factory=Integrity)
    inventory: list[FileRecord] = field(default_factory=list)
    analysis: AnalysisResult = field(default_factory=AnalysisResult)
    # Authorization surfaces — kept strictly apart from detection.
    enabled_skills: list[str] = field(default_factory=list)
    skill_permissions: dict[str, dict[str, str]] = field(default_factory=dict)
    approved_capabilities: list[str] = field(default_factory=list)
    denied_capabilities: list[str] = field(default_factory=list)
    status_history: list[dict[str, str]] = field(default_factory=list)
    error_message: str = ""
    version_seq: int = 1  # live-version sequence; bumped on each adopted update

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
