"""Shared, declarative detection signatures (deterministic, offline).

Pure data + regex so the analyzers stay small and new technologies are added by
editing a table, not code. Nothing here authorizes anything — these map source
evidence to *normalized capability names* and dependency/provider/network hints.
"""

from __future__ import annotations

import re

# --------------------------------------------------------------------------- #
# model providers: import/sdk/url token -> provider label
# --------------------------------------------------------------------------- #
MODEL_PROVIDERS: dict[str, str] = {
    "openai": "openai",
    "azure.ai": "azure_openai",
    "azure_openai": "azure_openai",
    "anthropic": "anthropic",
    "google.generativeai": "google_gemini",
    "google-genai": "google_gemini",
    "genai": "google_gemini",
    "vertexai": "vertex_ai",
    "aws_bedrock": "aws_bedrock",
    "bedrock": "aws_bedrock",
    "boto3": "aws_bedrock",
    "ollama": "ollama",
    "huggingface": "huggingface",
    "transformers": "huggingface",
    "cohere": "cohere",
    "mistralai": "mistral",
}
# best-effort model-id capture (advisory)
MODEL_ID = re.compile(
    r"""["'`]((?:gpt-[\w.\-]+|o[1-4](?:-\w+)?|claude-[\w.\-]+|gemini-[\w.\-]+|"""
    r"""llama[\w.\-:]+|mistral-[\w.\-]+|text-embedding-[\w.\-]+))["'`]""",
    re.IGNORECASE,
)

# --------------------------------------------------------------------------- #
# frameworks: module/token -> (framework label)
# --------------------------------------------------------------------------- #
FRAMEWORKS: dict[str, str] = {
    "langgraph": "langgraph",
    "langchain": "langchain",
    "langchain_core": "langchain",
    "agents": "openai_agents_sdk",  # `from agents import Agent` (OpenAI Agents SDK)
    "openai.agents": "openai_agents_sdk",
    "google.adk": "google_adk",
    "adk": "google_adk",
    "crewai": "crewai",
    "autogen": "autogen",
    "autogen_agentchat": "autogen",
    "semantic_kernel": "semantic_kernel",
    "mcp": "mcp",
    "modelcontextprotocol": "mcp",
}

# --------------------------------------------------------------------------- #
# capability signatures: regex -> normalized capability name
# Detection != authorization. These say what the code *could* do.
# --------------------------------------------------------------------------- #
CAPABILITY_SIGNATURES: list[tuple[re.Pattern, str, str]] = [
    # (pattern, capability, tool_kind)
    (
        re.compile(r"\b(smtplib|sendgrid|ses\.send_email|graph.*sendMail|resend|postmark)\b", re.I),
        "email.send",
        "email",
    ),
    (re.compile(r"\b(send_email|send_mail|email\.send|mail\.send)\b", re.I), "email.send", "email"),
    (re.compile(r"\b(draft_email|create_draft|email\.draft)\b", re.I), "email.draft", "email"),
    (
        re.compile(r"\b(subprocess|os\.system|os\.popen|pty\.spawn|commands\.getoutput)\b"),
        "shell.execute",
        "shell",
    ),
    (re.compile(r"\bchild_process\b|\bexecSync\b|\bspawnSync\b"), "shell.execute", "shell"),
    (re.compile(r"\bRuntime\.getRuntime\(\)\.exec\b|\bProcessBuilder\b"), "shell.execute", "shell"),
    (re.compile(r"\bos/exec\b|\bexec\.Command\b"), "shell.execute", "shell"),
    (
        re.compile(
            r"\b(open\([^)]*['\"][wa]|open\([^)]*mode=['\"][wa]|\.write\(|writeFile|os\.makedirs|Path\([^)]*\)\.write)",
            re.I,
        ),
        "filesystem.write",
        "filesystem",
    ),
    (
        re.compile(r"\b(open\([^)]*['\"]r|read_text|readFile|\.read\(\))", re.I),
        "filesystem.read",
        "filesystem",
    ),
    (
        re.compile(
            r"\b(psycopg2|sqlalchemy|pymysql|pymongo|sqlite3|asyncpg|mysql\.connector|knex|sequelize|gorm)\b",
            re.I,
        ),
        "database.query",
        "database",
    ),
    (
        re.compile(
            r"\b(INSERT\s+INTO|UPDATE\s+\w+\s+SET|DELETE\s+FROM|\.save\(|\.update\(|\.insert\()",
            re.I,
        ),
        "database.modify",
        "database",
    ),
    (
        re.compile(
            r"\b(stripe|braintree|paypal|razorpay|payment\.(create|initiate)|charges\.create)\b",
            re.I,
        ),
        "payment.initiate",
        "payment",
    ),
    (
        re.compile(r"\b(playwright|puppeteer|selenium|webdriver|browser\.new_page)\b", re.I),
        "web.browser.control",
        "browser",
    ),
    (
        re.compile(
            r"\b(requests\.(get|post|put|delete)|httpx|aiohttp|urllib\.request|fetch\(|axios|got\()",
            re.I,
        ),
        "web.browse",
        "http",
    ),
    (
        re.compile(r"\b(salesforce|simple_salesforce|/services/data|crm\.)\b", re.I),
        "crm.customer.read",
        "crm",
    ),
    (
        re.compile(r"\b(boto3|google\.cloud|azure\.|kubernetes\.client)\b", re.I),
        "cloud.api",
        "cloud",
    ),
    (re.compile(r"\b(kafka|pika|celery|rabbitmq|sqs|pubsub)\b", re.I), "queue.publish", "queue"),
]

# --------------------------------------------------------------------------- #
# process / shell / privileged signatures
# --------------------------------------------------------------------------- #
PROCESS_SIGNATURES: list[tuple[re.Pattern, str, bool]] = [
    (re.compile(r"\bsubprocess\b"), "subprocess", False),
    (re.compile(r"\bos\.system\b"), "os.system", False),
    (re.compile(r"\bos\.popen\b"), "os.popen", False),
    (re.compile(r"\bchild_process\b"), "child_process", False),
    (re.compile(r"\bexecSync\b|\bspawn\b"), "node_exec", False),
    (re.compile(r"\bRuntime\.getRuntime\(\)\.exec\b|\bProcessBuilder\b"), "java_exec", False),
    (re.compile(r"\bexec\.Command\b"), "go_exec", False),
    (
        re.compile(r"/var/run/docker\.sock|docker\.sock|DockerClient|docker\.from_env"),
        "docker_socket",
        True,
    ),
    (re.compile(r"\bsudo\b|\bsetuid\b|\bos\.setuid\b|--privileged\b"), "privileged", True),
]

# --------------------------------------------------------------------------- #
# secret reference names (env-var style). Values are NEVER captured.
# --------------------------------------------------------------------------- #
SECRET_NAME = re.compile(
    r"\b([A-Z][A-Z0-9_]{2,}(?:_(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CRED|CREDENTIALS|"
    r"CLIENT_SECRET|ACCESS_KEY|ACCESS_KEY_ID|SECRET_ACCESS_KEY|API_KEY|AUTH|DSN|URL)))\b"
)
ENV_LOOKUP = re.compile(
    r"""(?:os\.environ(?:\.get)?\(|getenv\(|process\.env\.|System\.getenv\(|os\.Getenv\()\s*["'`]?"""
    r"""([A-Z][A-Z0-9_]{2,})"""
)
# hardcoded high-entropy secret shapes (value masked on report)
HARDCODED_SECRET = [
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----")),
    ("github_token", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{20,}\b")),
    (
        "generic_assignment",
        re.compile(
            r"""(?i)\b(?:api[_-]?key|secret|token|password)\b\s*[:=]\s*["'`][A-Za-z0-9/\+=_\-]{12,}["'`]"""
        ),
    ),
]

# --------------------------------------------------------------------------- #
# network: URL + host extraction, and destination classification
# --------------------------------------------------------------------------- #
URL = re.compile(r"\bhttps?://([A-Za-z0-9.\-]+)(?::(\d+))?(?:/[^\s\"'`)]*)?")
HOSTNAME = re.compile(r"\b([a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?(?:\.[a-z0-9\-]+)+)\b", re.I)
NET_CLASSIFY: list[tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"(api\.openai\.com|anthropic\.com|generativelanguage\.googleapis|bedrock|"
            r"ollama|huggingface\.co|cohere\.ai|mistral\.ai|azure.*openai)",
            re.I,
        ),
        "MODEL_PROVIDER",
    ),
    (
        re.compile(
            r"(login\.microsoftonline|accounts\.google\.com|okta\.com|auth0\.com|oauth)", re.I
        ),
        "IDENTITY_PROVIDER",
    ),
    (
        re.compile(
            r"(salesforce\.com|hubspot|zendesk|graph\.microsoft\.com|slack\.com|stripe\.com)", re.I
        ),
        "TOOL_API",
    ),
    (re.compile(r"(postgres|mysql|mongodb|redis|:5432|:3306|:27017|:6379)", re.I), "DATABASE"),
]

# --------------------------------------------------------------------------- #
# data classification hints (keyword -> DataClass name)
# --------------------------------------------------------------------------- #
DATA_HINTS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(
            r"\b(ssn|social_security|passport|date_of_birth|dob|phone_number|home_address|email_address)\b",
            re.I,
        ),
        "PII",
    ),
    (re.compile(r"\b(customer|client)(_|\.)?(record|data|profile|id)\b", re.I), "CUSTOMER_DATA"),
    (
        re.compile(
            r"\b(invoice|payment|credit_card|iban|account_number|salary|revenue|ledger)\b", re.I
        ),
        "FINANCIAL",
    ),
    (re.compile(r"\b(password|api_key|secret|token|credential)\b", re.I), "AUTHENTICATION"),
    (re.compile(r"\b(diagnosis|patient|medical|health_record|phi)\b", re.I), "HEALTH"),
    (re.compile(r"\b(confidential|restricted|internal_only)\b", re.I), "CONFIDENTIAL"),
]

# capability -> risk weight (deterministic risk inputs)
HIGH_RISK_CAPS = {
    "email.send": "can send email",
    "database.modify": "can modify a database",
    "payment.initiate": "can initiate payments",
    "shell.execute": "can execute shell commands",
    "web.browser.control": "can drive a browser",
    "filesystem.write": "can write to the filesystem",
    "cloud.api": "can call cloud control-plane APIs",
}
CRITICAL_CAPS = {"payment.initiate", "shell.execute"}
