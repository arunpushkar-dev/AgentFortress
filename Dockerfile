# =============================================================================
# AgentFortress :: CONTROL-PLANE image
# =============================================================================
# This image runs the fortress control plane (config, loop, guardrail engine,
# API). It is SEPARATE from the sandbox image (Phase 5): untrusted agent code
# NEVER runs here - it only ever runs in a disposable sandbox container.
FROM python:3.11-slim

# No .pyc, unbuffered logs (so container logs stream live).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install deps first for layer caching (pinned in requirements.txt - ASI04).
COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# Copy the harness and its settings.
COPY . .

# Install the package so the `agentfortress` CLI entry point is available.
RUN pip install -e .

# Default: show CLI help. Compose overrides this for the API service.
ENTRYPOINT ["agentfortress"]
CMD ["--help"]
