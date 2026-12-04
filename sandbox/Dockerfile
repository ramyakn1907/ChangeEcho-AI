# Isolated Test Execution Sandbox
FROM python:3.12-slim

LABEL org.opencontainers.image.title="changeecho-sandbox"
LABEL org.opencontainers.image.description="Isolated Docker-based test runner for ChangeEcho AI"

# Create non-root user for isolated execution
RUN groupadd --gid 10001 runner \
    && useradd --uid 10001 --gid runner --shell /bin/bash --create-home runner

WORKDIR /workspace

RUN pip install --no-cache-dir pytest==8.3.4

COPY runner.py /usr/local/bin/sandbox-runner.py

USER runner

ENTRYPOINT ["python", "/usr/local/bin/sandbox-runner.py"]
