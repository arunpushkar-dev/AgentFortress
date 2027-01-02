"""Built-in analyzers + the default registry.

``DEFAULT_ANALYZERS`` is the ordered plugin set the pipeline runs. To add support
for a new language/framework/skill format, write a class implementing
``AgentAnalyzer`` (``name``, ``version``, ``supports``, ``analyze``) and append it
here — nothing else in the pipeline changes. See ``docs/AGENT_ONBOARDING.md``.
"""

from __future__ import annotations

from harness.onboarding.analyzer import AgentAnalyzer
from harness.onboarding.analyzers.antigravity import AntigravityAnalyzer
from harness.onboarding.analyzers.claude_code import ClaudeCodeAnalyzer
from harness.onboarding.analyzers.codex import CodexAnalyzer
from harness.onboarding.analyzers.data_access import DataAccessAnalyzer
from harness.onboarding.analyzers.dependencies import DependencyAnalyzer
from harness.onboarding.analyzers.filesystem import FilesystemAnalyzer
from harness.onboarding.analyzers.framework import FrameworkAnalyzer
from harness.onboarding.analyzers.mcp_a2a import McpA2aAnalyzer
from harness.onboarding.analyzers.models import ModelAnalyzer
from harness.onboarding.analyzers.network import NetworkAnalyzer
from harness.onboarding.analyzers.process_shell import ProcessShellAnalyzer
from harness.onboarding.analyzers.runtime import RuntimeAnalyzer
from harness.onboarding.analyzers.secrets import SecretAnalyzer
from harness.onboarding.analyzers.skills import SkillAnalyzer
from harness.onboarding.analyzers.subagents import SubAgentAnalyzer
from harness.onboarding.analyzers.tools import ToolCapabilityAnalyzer


def default_analyzers() -> list[AgentAnalyzer]:
    return [
        RuntimeAnalyzer(),
        FrameworkAnalyzer(),
        ClaudeCodeAnalyzer(),
        CodexAnalyzer(),
        AntigravityAnalyzer(),
        DependencyAnalyzer(),
        ModelAnalyzer(),
        ToolCapabilityAnalyzer(),
        McpA2aAnalyzer(),
        NetworkAnalyzer(),
        SecretAnalyzer(),
        DataAccessAnalyzer(),
        FilesystemAnalyzer(),
        ProcessShellAnalyzer(),
        SkillAnalyzer(),
        SubAgentAnalyzer(),
    ]


DEFAULT_ANALYZERS = default_analyzers()

__all__ = [
    "DEFAULT_ANALYZERS",
    "default_analyzers",
    "RuntimeAnalyzer",
    "FrameworkAnalyzer",
    "ClaudeCodeAnalyzer",
    "CodexAnalyzer",
    "AntigravityAnalyzer",
    "DependencyAnalyzer",
    "ModelAnalyzer",
    "ToolCapabilityAnalyzer",
    "McpA2aAnalyzer",
    "NetworkAnalyzer",
    "SecretAnalyzer",
    "DataAccessAnalyzer",
    "FilesystemAnalyzer",
    "ProcessShellAnalyzer",
    "SkillAnalyzer",
    "SubAgentAnalyzer",
]
