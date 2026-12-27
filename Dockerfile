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

# Install deps first for layer caching, from the hash-locked file for a
# reproducible, integrity-verified build (ASI04). requirements.lock is generated
# from requirements.txt with `uv pip compile --universal --generate-hashes`.
COPY requirements.lock ./
RUN pip install --upgrade pip && pip install --require-hashes -r requirements.lock

# Copy the harness and its settings.
COPY . .

# Install the package (deps already satisfied from the lock above).
RUN pip install -e . --no-deps

# Default: show CLI help. Compose overrides this for the API service.
ENTRYPOINT ["agentfortress"]
CMD ["--help"]
